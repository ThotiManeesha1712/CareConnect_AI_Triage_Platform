# CareConnect AI Triage & Emergency Alert Platform

A Flask demonstration application with patient registration/login, password hashing, dashboard, rule-based symptom urgency guidance, patient triage records, SOS alerts, and alert management.

## Important clinical and emergency limitations

This is **not a clinically validated AI system**, medical device, diagnostic tool, or emergency dispatch service. The triage feature is a small keyword-based demonstration and can miss or misclassify serious conditions. Never rely on it to rule out an emergency. In India, call **112** directly for immediate emergency assistance. SNS notifications are not a substitute for emergency services.

Do not deploy with real patient data until you have completed a privacy, security, clinical safety, legal, and regulatory review. Add consent, retention/deletion controls, audit logging, encryption, access controls, and a validated clinical workflow before any real-world use.

## Run locally

1. Install Python 3.10+.
2. Create and activate a virtual environment.
3. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

4. Set a strong secret key (do not use the example value in production):

   ```bash
   # Linux/macOS
   export FLASK_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"

   # PowerShell
   $env:FLASK_SECRET_KEY = python -c "import secrets; print(secrets.token_hex(32))"
   ```

5. Start:

   ```bash
   python app.py
   ```

6. Open `http://127.0.0.1:5000`.

The app creates `careconnect.db` automatically on first run. Visit `/health` for a basic health check.

## Included pages

- `/` Home
- `/register`, `/login`, `/logout`
- `/dashboard`
- `/triage` symptom urgency demo
- `/records` patient triage history
- `/sos` create emergency alert
- `/alerts` view/close alerts

## AWS deployment preparation

### EC2
- Launch a supported Linux EC2 instance.
- Install Python and dependencies; deploy behind Nginx and a production WSGI server such as Gunicorn.
- Configure HTTPS using a valid TLS certificate.
- Set `FLASK_SECRET_KEY` through a secure secret-management method.
- Set `COOKIE_SECURE=1` behind HTTPS.
- Do not expose the Flask development server to the public internet.

### DynamoDB
Create a table named `CareConnectAlerts` (or set `DYNAMODB_TABLE`) with partition key `alert_id` (String). The app mirrors SOS alerts to this table when configured. Local SQLite remains the app's user and triage-record store in this starter version.

### SNS
Create an SNS topic and set `SNS_TOPIC_ARN`. Subscribe only approved responders and confirm subscriptions. The app publishes an alert event to the topic if boto3 and AWS configuration are available.

### IAM
Attach an EC2 instance role; do not hard-code AWS access keys. Grant only the required permissions:
- `dynamodb:PutItem` on the specific alerts table ARN.
- `sns:Publish` on the specific SNS topic ARN.
- CloudWatch logging permissions only if you configure CloudWatch logging.

Review the policy and resource ARNs before deployment. Never use broad `*` resource permissions in production unless strictly required and formally reviewed.

## Production work still required

This project is an educational starter, not a production-ready healthcare service. Before real deployment, replace the demo triage rules with a clinically governed and validated process, implement clinician/admin roles, CSRF protection, rate limiting, verified contact workflows, audit logs, encryption at rest/in transit, backups, retention policies, and privacy/legal compliance. Use a managed production database rather than local SQLite for multi-instance EC2 deployments.
