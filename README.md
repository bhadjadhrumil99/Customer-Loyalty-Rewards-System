# BoxBonus — Customer Loyalty Rewards System

A Flask + SQLite web application for a manufacturer that sells boxed physical products. Customers register, claim a unique one-time code found inside a box, earn points, view their ledger, and request rewards. Administrators manage products, code batches, rewards, redemptions, and customer access.

## Features

- Customer registration/login with bcrypt password hashing and role-based routes.
- Admin code generation in batches; plaintext codes are exported as CSV once and only SHA-256 hashes (with a server-side pepper) are stored.
- Atomic one-time code claims using a SQLite `BEGIN IMMEDIATE` transaction and conditional update.
- Per-user/IP claim rate limiting, invalid-attempt account locking, and a claim-attempt audit log.
- Points ledger for every earn, spend, and refund; balance is maintained transactionally.
- Reward requests, admin approval/rejection, and automatic point refund on rejection.
- Admin dashboard with metrics, batch voiding, individual code voiding, products/rewards, customer block/unblock, and recent suspicious attempts.

## Requirements

- Python 3.10+
- pip
- HTML, CSS, JavaScript, Python, Flask, SQLite

## Setup (Windows PowerShell)

```powershell
cd customer_loyalty_rewards
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env`. Generate two independent secrets (run twice):

```powershell
py -c "import secrets; print(secrets.token_urlsafe(48))"
```

Set the first output as `SECRET_KEY` and the second as `CODE_PEPPER`. Replace the admin password placeholder. Never commit `.env`.

Initialize the database and create an administrator:

```powershell
flask --app app init-db
flask --app app create-admin
flask --app app seed-demo
flask --app app run
```

Open `http://127.0.0.1:5000`. The admin account uses the `ADMIN_EMAIL` and `ADMIN_PASSWORD` values in `.env`. Change the password after first use by registering a separate admin process/credential update before production; the demo does not include a password-change screen.

## Typical workflow

1. Admin signs in and adds a product with points awarded per box.
2. Admin generates a named batch and selects a product and quantity.
3. A CSV downloads containing the one-time codes for secure printing/packing. Store and transfer this CSV securely; delete working copies after printing.
4. Customer registers/signs in and enters the code inside a box.
5. The system verifies the hash, atomically claims it, and adds points to the ledger and balance.
6. Customer requests a reward. Points are reserved immediately.
7. Admin approves or rejects. A rejection refunds the points with a compensating ledger entry.

## Tests

Run:

```powershell
python -m unittest discover -s tests -v
```

The automated suite covers one-time claims, duplicate claim protection, role restrictions, redemption point deduction, and voided batch handling. See `TEST_PLAN.md` for the manual test plan and security checks.

## Security notes before production

- Set strong unique `SECRET_KEY` and `CODE_PEPPER`; keep them in a secret manager or protected environment file.
- Set `COOKIE_SECURE=1` behind HTTPS. Keep `TRUST_PROXY=0` unless behind a trusted reverse proxy.
- Add CSRF protection (e.g. Flask-WTF), email verification, password reset, MFA for administrators, and a password-change flow before production.
- Configure HTTPS, backups, monitoring, log retention, and operational access controls.
- SQLite is appropriate for a small single-instance deployment. For high write concurrency or multi-instance deployment, migrate to PostgreSQL.
- Codes are high entropy but should still be printed and packaged securely. A CSV export is plaintext by necessity; access to it is sensitive.
- `X-Forwarded-For` is not trusted unless `TRUST_PROXY=1` is explicitly enabled behind a trusted proxy.
- Rate limiting in this demo is database-backed and scoped to user/IP; production deployments should add edge rate limiting and alerting.
- Admin accounts are created by CLI; do not expose admin registration publicly.

## Project structure

```text
customer_loyalty_rewards/
├── app.py
├── requirements.txt
├── .env.example
├── .gitignore
├── README.md
├── ASSUMPTIONS.md
├── ARCHITECTURE.md
├── AI_LOG.md
├── TEST_PLAN.md
├── templates/
│   ├── base.html
│   ├── index.html
│   ├── register.html
│   ├── login.html
│   ├── dashboard.html
│   └── admin.html
├── static/
│   ├── css/style.css
│   └── js/app.js
└── tests/test_app.py
```

## Git commit history

A suggested commit sequence is documented in `COMMIT_HISTORY.md`. The ZIP itself is not a Git repository; initialize Git locally and make the commits in order.
