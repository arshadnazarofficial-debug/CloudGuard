<<<<<<< HEAD
# CloudGuard — AWS Resource Inventory & Cost Optimization Platform

**Tagline:** Cloud visibility. Smarter spending.

CloudGuard is a lightweight, production-inspired AWS resource inventory and cost optimization platform built with Flask, SQLAlchemy, Boto3, Tailwind CSS, Chart.js, and Lucide Icons.

---

## Features

- **Dual Operating Modes:**
  - **Demo Mode (`CLOUDGUARD_MODE=demo`):** Explore realistic sample AWS infrastructure, simulated billing data, and optimization insights with zero AWS credentials. Clearly labeled as demonstration data.
  - **Live Mode (`CLOUDGUARD_MODE=live`):** Connects server-side via Boto3 using an EC2 IAM Instance Role (or standard AWS environment chain). Never silently replaces failed live API calls with sample data.
- **Resource Inventory (11 AWS Resource Types):**
  EC2 instances, S3 buckets, EBS volumes, EBS snapshots, RDS instances, RDS snapshots, Elastic IP addresses, VPCs, Subnets, Security Groups, and Internet Gateways with search, sorting, multi-axis filtering, and a slide-over inspection drawer.
- **Cost Analytics:**
  Month-to-date spending, previous month comparison, daily spend trends, breakdowns by AWS service and region, forecasted end-of-month run rate, budget utilization, and honest reporting of AWS credit balance availability.
- **Rule-Based Optimization Engine (Non-Destructive):**
  Identifies unattached EBS volumes, unused Elastic IPs, long-stopped EC2 instances with attached billable storage, old unretained EBS snapshots, retained manual RDS snapshots, and underutilized EC2 instances (via CloudWatch 14-day CPU metrics). Calculates savings only when reliably deterministic.
- **Alerts & Reports:**
  Alerts for spending spikes, budget thresholds, idle resources, and sync failures, plus executive summaries and CSV exports.
- **Security:**
  Password hashing (`werkzeug.security`), CSRF protection (`Flask-WTF`), HTTP-only session cookies, protected dashboard routes, role separation (`admin` vs `demo_visitor`), and least-privilege read-only IAM policy.

---

## Quick Start (Local Development)

1. **Create virtual environment and install dependencies:**
   ```bash
   python -m venv .venv
   # Linux/macOS:
   source .venv/bin/activate
   # Windows PowerShell:
   .\.venv\Scripts\Activate.ps1

   pip install -r requirements.txt
   ```

2. **Configure environment variables:**
   ```bash
   cp .env.example .env
   ```
   Edit `.env` to set a strong `SECRET_KEY` and `ADMIN_PASSWORD`.

3. **Run the application:**
   ```bash
   python wsgi.py
   ```
   Open `http://127.0.0.1:5000`.
   - Use **Explore Demo Workspace** on `/login` in Demo Mode, or sign in with your configured `ADMIN_USERNAME` / `ADMIN_PASSWORD`.

4. **Run automated tests:**
   ```bash
   pytest -v
   ```

---

## Docker Deployment

```bash
docker build -t cloudguard:latest .
docker run -d --name cloudguard-app \
  -p 5000:5000 \
  --env-file .env \
  -v cloudguard_data:/app/instance \
  cloudguard:latest
```

Verify container health:
```bash
curl http://127.0.0.1:5000/health
```

---

## DevOps & Production Architecture (`deploy/`)

Infrastructure provisioning, server configuration, and CI/CD deployment are separated cleanly:

- `deploy/iam/cloudguard-readonly-policy.json` — Least-privilege read-only IAM policy for EC2 instance roles.
- `deploy/terraform/` — Provisions the EC2 host (with IMDSv2 enforced), Security Group, and IAM Instance Profile.
- `deploy/ansible/deploy.yml` — Configures Docker, Nginx reverse proxy (`deploy/nginx/cloudguard.conf`), and health verification.
- `deploy/Jenkinsfile` — CI/CD pipeline with `pytest`, Docker build, Trivy image scan, deployment, `/health` verification, and automatic rollback on failure.
=======
# CloudGuard
>>>>>>> 0f39800969ef4fd3317bb47d0222fa01e17b072f
