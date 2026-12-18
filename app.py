import os
import json
import sqlite3
from datetime import datetime, timezone
from functools import wraps

from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
from werkzeug.security import generate_password_hash, check_password_hash

try:
    import boto3
    from botocore.exceptions import BotoCoreError, ClientError
except ImportError:
    boto3 = None
    BotoCoreError = ClientError = Exception

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DB_PATH = os.environ.get("CARECONNECT_DB", os.path.join(BASE_DIR, "careconnect.db"))

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("FLASK_SECRET_KEY", "change-this-development-secret")
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = os.environ.get("COOKIE_SECURE", "0") == "1"

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with get_db() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL, email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL, phone TEXT DEFAULT '',
            created_at TEXT NOT NULL
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS triage_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL, symptoms TEXT NOT NULL,
            urgency TEXT NOT NULL, guidance TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id)
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL, message TEXT NOT NULL,
            location TEXT DEFAULT '', status TEXT NOT NULL DEFAULT 'OPEN',
            created_at TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id)
        )""")

def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("user_id"):
            flash("Please log in to continue.", "warning")
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper

def classify_symptoms(symptoms):
    """A simple safety-first demo rules engine, not a medical diagnostic model."""
    s = symptoms.lower()
    emergency_terms = [
        "chest pain", "can't breathe", "cannot breathe", "difficulty breathing",
        "shortness of breath", "unconscious", "not responding", "severe bleeding",
        "stroke", "face drooping", "sudden weakness", "seizure", "suicidal"
    ]
    urgent_terms = [
        "high fever", "persistent vomiting", "dehydration", "severe pain",
        "worsening pain", "fainting", "blood in stool", "allergic reaction"
    ]
    if any(term in s for term in emergency_terms):
        return ("EMERGENCY", "Possible emergency warning signs were entered. Call India's emergency number 112 now or go to the nearest emergency department. Do not wait for this website.")
    if any(term in s for term in urgent_terms):
        return ("URGENT", "Seek prompt medical assessment today. If symptoms worsen or you feel unsafe, call 112 or visit an emergency department.")
    return ("ROUTINE", "This tool cannot diagnose you. Arrange advice from a qualified healthcare professional, especially if symptoms persist, worsen, or concern you.")

def aws_clients():
    if not boto3:
        return None, None
    region = os.environ.get("AWS_REGION", "ap-south-1")
    try:
        sns = boto3.client("sns", region_name=region) if os.environ.get("SNS_TOPIC_ARN") else None
        dynamodb = boto3.resource("dynamodb", region_name=region) if os.environ.get("DYNAMODB_TABLE") else None
        return sns, dynamodb
    except Exception:
        app.logger.exception("AWS client initialization failed")
        return None, None

def aws_store_alert(alert):
    """Optional DynamoDB mirror. Local SQLite remains the development source of truth."""
    sns, dynamodb = aws_clients()
    table_name = os.environ.get("DYNAMODB_TABLE")
    if dynamodb and table_name:
        try:
            table = dynamodb.Table(table_name)
            table.put_item(Item={
                "alert_id": str(alert["id"]),
                "user_id": str(alert["user_id"]),
                "message": alert["message"],
                "location": alert["location"],
                "status": alert["status"],
                "created_at": alert["created_at"]
            })
        except Exception:
            app.logger.exception("Could not write alert to DynamoDB")

def aws_send_sns(alert):
    sns, _ = aws_clients()
    topic_arn = os.environ.get("SNS_TOPIC_ARN")
    if sns and topic_arn:
        try:
            sns.publish(
                TopicArn=topic_arn,
                Subject="CareConnect emergency alert",
                Message=json.dumps({
                    "alert_id": alert["id"],
                    "patient_id": alert["user_id"],
                    "message": alert["message"],
                    "location": alert["location"],
                    "created_at": alert["created_at"]
                })
            )
            return True
        except Exception:
            app.logger.exception("SNS publish failed")
    return False

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        phone = request.form.get("phone", "").strip()
        password = request.form.get("password", "")
        if not name or not email or len(password) < 8:
            flash("Enter your name, a valid email, and a password of at least 8 characters.", "danger")
            return render_template("register.html")
        try:
            with get_db() as db:
                cur = db.execute(
                    "INSERT INTO users(name,email,password_hash,phone,created_at) VALUES(?,?,?,?,?)",
                    (name, email, generate_password_hash(password), phone, now_iso())
                )
                session["user_id"] = cur.lastrowid
                session["name"] = name
            flash("Your account has been created.", "success")
            return redirect(url_for("dashboard"))
        except sqlite3.IntegrityError:
            flash("That email is already registered.", "danger")
    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        with get_db() as db:
            user = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["name"] = user["name"]
            flash("Welcome back.", "success")
            return redirect(url_for("dashboard"))
        flash("Incorrect email or password.", "danger")
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("index"))

@app.route("/dashboard")
@login_required
def dashboard():
    uid = session["user_id"]
    with get_db() as db:
        records = db.execute("SELECT * FROM triage_records WHERE user_id=? ORDER BY id DESC LIMIT 5", (uid,)).fetchall()
        alerts = db.execute("SELECT * FROM alerts WHERE user_id=? ORDER BY id DESC LIMIT 5", (uid,)).fetchall()
    return render_template("dashboard.html", records=records, alerts=alerts)

@app.route("/triage", methods=["GET", "POST"])
@login_required
def triage():
    result = None
    if request.method == "POST":
        symptoms = request.form.get("symptoms", "").strip()
        if not symptoms:
            flash("Please describe the symptoms.", "danger")
        else:
            urgency, guidance = classify_symptoms(symptoms)
            with get_db() as db:
                db.execute(
                    "INSERT INTO triage_records(user_id,symptoms,urgency,guidance,created_at) VALUES(?,?,?,?,?)",
                    (session["user_id"], symptoms, urgency, guidance, now_iso())
                )
            result = {"urgency": urgency, "guidance": guidance}
    return render_template("triage.html", result=result)

@app.route("/records")
@login_required
def records():
    with get_db() as db:
        rows = db.execute("SELECT * FROM triage_records WHERE user_id=? ORDER BY id DESC", (session["user_id"],)).fetchall()
    return render_template("records.html", records=rows)

@app.route("/sos", methods=["GET", "POST"])
@login_required
def sos():
    created = False
    if request.method == "POST":
        message = request.form.get("message", "I need emergency assistance.").strip()[:1000]
        location = request.form.get("location", "").strip()[:300]
        if not message:
            message = "I need emergency assistance."
        with get_db() as db:
            cur = db.execute(
                "INSERT INTO alerts(user_id,message,location,status,created_at) VALUES(?,?,?,?,?)",
                (session["user_id"], message, location, "OPEN", now_iso())
            )
            alert_id = cur.lastrowid
            row = db.execute("SELECT * FROM alerts WHERE id=?", (alert_id,)).fetchone()
            alert = dict(row)
        aws_store_alert(alert)
        sent = aws_send_sns(alert)
        created = True
        flash("SOS request recorded." + (" Notification sent to the configured SNS topic." if sent else " AWS SNS is not configured or notification could not be sent."), "success")
    return render_template("sos.html", created=created)

@app.route("/alerts")
@login_required
def alerts():
    with get_db() as db:
        rows = db.execute("SELECT * FROM alerts WHERE user_id=? ORDER BY id DESC", (session["user_id"],)).fetchall()
    return render_template("alerts.html", alerts=rows)

@app.route("/alerts/<int:alert_id>/close", methods=["POST"])
@login_required
def close_alert(alert_id):
    with get_db() as db:
        db.execute("UPDATE alerts SET status='CLOSED' WHERE id=? AND user_id=?", (alert_id, session["user_id"]))
    flash("Alert marked as closed.", "success")
    return redirect(url_for("alerts"))

@app.route("/health")
def health():
    return jsonify({"status": "ok", "service": "CareConnect AI Triage"})

@app.errorhandler(404)
def not_found(_):
    return render_template("error.html", code=404, message="The page you requested could not be found."), 404

@app.errorhandler(500)
def server_error(_):
    return render_template("error.html", code=500, message="Something went wrong. Please try again."), 500

init_db()

if __name__ == "__main__":
    # For local development only. Use a production WSGI server behind HTTPS in deployment.
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)
