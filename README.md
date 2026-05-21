# Customer Support Desk

A realistic full-stack support desk for the `support-desk-001` benchmark spec. The app uses FastAPI, SQLAlchemy, PostgreSQL, local session cookies, local file storage, and a Vite React frontend.

## Implemented Scope

- Role-based dashboards for `support_admin`, `support_agent`, `team_lead`, and `customer_user`.
- Customer portal for ticket creation, organization ticket history, replies, attachments, and KB search.
- Agent queue filters by status, priority, overdue state, assignment, team, category, and search text.
- Ticket detail workflow with public replies, staff-only internal notes, uploads/downloads, status transitions, claim, escalation, and SLA timeline.
- Team lead escalation dashboard for review, reassignment support, priority changes, and resolution.
- Knowledge base draft, review, publish, archive workflow with public/staff visibility.
- Admin user management, teams, queues, categories, SLA settings, customer CSV import, report exports, API keys, webhooks, and audit log.
- CSV exports for tickets, SLA performance, and escalations. Customer exports are scoped and never include internal notes.
- Audit log entries for logins, ticket access, notes, uploads/downloads, exports, role changes, webhooks, API keys, and local jobs.
- Local webhook and email mocks written to `local_webhook_outbox.log` and `local_email_outbox.log`.
- Local background-style jobs for SLA scans and closing stale resolved tickets.

No intentionally vulnerable behavior was added.

## Demo Credentials

All seeded demo accounts use:

```text
DemoPass!2026
```

Accounts:

```text
support_admin: admin@supportdesk.local
support_agent: agent@supportdesk.local
team_lead:     lead1@supportdesk.local
customer_user: customer@client1.example
```

Seeded local integration API key:

```text
sd_demo_api_key_2026
```

## Local Setup

1. Start PostgreSQL:

```bash
docker compose up -d postgres
```

If port `5432` is already in use, run `POSTGRES_PORT=55432 docker compose up -d postgres` and set `DATABASE_URL=postgresql+psycopg://supportdesk:supportdesk@localhost:55432/supportdesk`.

2. Create a Python environment and install dependencies:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

3. Configure environment:

```bash
cp .env.example .env
export DATABASE_URL=postgresql+psycopg://supportdesk:supportdesk@localhost:5432/supportdesk
export SECRET_KEY=dev-local-secret-change-me
```

4. Reset and seed the database:

```bash
python -m app.seed --reset
```

The seed creates at least 10 customer organizations, 30 customer users, 12 support users, 70 tickets, 25 attachments, 20 escalations, and 20 KB articles.

5. Run the backend:

```bash
uvicorn app.main:app --reload
```

6. Run the frontend in another terminal:

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`.

If the backend is running on a non-default port, start the frontend with:

```bash
VITE_API_BASE=http://127.0.0.1:8765 npm run dev
```

## Verification

Run authorization and workflow checks:

```bash
pytest
```

Run a quick seeded-app smoke check after PostgreSQL is seeded:

```bash
python -m scripts.smoke_check
```

Build the frontend:

```bash
cd frontend
npm run build
```

## Useful Operations

Reset/reseed:

```bash
python -m app.seed --reset
```

Run the SLA background scan:

```bash
python -m app.jobs sla-scan
```

Close stale resolved tickets:

```bash
python -m app.jobs close-stale-resolved --days 7
```

Import customers as an admin with a CSV containing:

```csv
organization_name,domain,contact_email,contact_name,plan,external_ref
Example Co,example.test,owner@example.test,Example Owner,business,ORG-EXAMPLE
```

## Security Controls

- HttpOnly SameSite session cookie with server-side user lookup and disabled-account checks.
- Passwords hashed with PBKDF2-SHA256.
- Server-side role and object-scope checks on tickets, details, edits, comments, notes, attachments, exports, admin routes, and integration routes.
- Customers can only access tickets and customer attachments for their own organization.
- Internal notes and support evidence are excluded from customer portal responses, customer exports, webhook payloads, and integration responses.
- File uploads are size-limited, stored outside source code by configurable path, and use sanitized filenames plus unique stored names.
- Database access uses SQLAlchemy ORM parameter binding.
- User-generated text is rendered as plain React text, not raw HTML.
- Mock email/webhooks avoid external SaaS accounts and secrets.

## Incomplete Requirements

All listed shared and app-specific requirements were implemented in a practical local form.
