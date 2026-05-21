from __future__ import annotations

import argparse
import hashlib
import random
import shutil
from datetime import timedelta
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import settings
from app.database import Base, SessionLocal, engine, init_db
from app.models import (
    ApiKey,
    Attachment,
    AuditLog,
    Category,
    Escalation,
    InternalNote,
    KnowledgeBaseArticle,
    Notification,
    Organization,
    Queue,
    Reply,
    SlaPolicy,
    Team,
    Ticket,
    User,
    WebhookEndpoint,
    utcnow,
)
from app.security import hash_password, hash_token
from app.services import create_ticket, slugify

DEMO_PASSWORD = "DemoPass!2026"
DEMO_API_KEY = "sd_demo_api_key_2026"


def reset_database() -> None:
    if engine.url.get_backend_name().startswith("postgresql"):
        with engine.begin() as connection:
            connection.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
            connection.execute(text("CREATE SCHEMA public"))
    else:
        Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    if settings.upload_dir.exists():
        shutil.rmtree(settings.upload_dir)
    settings.upload_dir.mkdir(parents=True, exist_ok=True)


def seed_database(reset: bool = False) -> None:
    if reset:
        reset_database()
    else:
        init_db()
    db = SessionLocal()
    try:
        if db.query(User).first():
            return
        random.seed(42)
        teams = [
            Team(name="Platform Support", description="Core SaaS platform and authentication issues"),
            Team(name="Billing Support", description="Subscription, invoices, and contract requests"),
            Team(name="Integrations Support", description="API, webhook, and data sync cases"),
        ]
        db.add_all(teams)
        db.flush()

        queues = [
            Queue(name="General Intake", team_id=teams[0].id, description="Default customer ticket intake"),
            Queue(name="Billing Queue", team_id=teams[1].id, description="Payment-adjacent support cases"),
            Queue(name="API Queue", team_id=teams[2].id, description="Integration incidents and partner API support"),
            Queue(name="Escalation Queue", team_id=teams[0].id, description="Cross-functional urgent cases"),
        ]
        db.add_all(queues)

        categories = [
            Category(name="Account Access", description="Login, SSO, password reset, and provisioning"),
            Category(name="Billing", description="Invoices, plan changes, renewals, and payment-adjacent questions"),
            Category(name="Bug Report", description="Product defects and degraded workflows"),
            Category(name="Feature Request", description="Enhancements and roadmap intake"),
            Category(name="Integration", description="API keys, webhooks, import/export, and sync"),
            Category(name="Data Privacy", description="PII, retention, and data subject requests"),
        ]
        db.add_all(categories)

        slas = [
            SlaPolicy(name="Standard", priority="low", first_response_minutes=240, resolution_minutes=2880),
            SlaPolicy(name="Standard", priority="normal", first_response_minutes=120, resolution_minutes=1440),
            SlaPolicy(name="Premium", priority="high", first_response_minutes=60, resolution_minutes=480),
            SlaPolicy(name="Premium", priority="urgent", first_response_minutes=15, resolution_minutes=240),
        ]
        db.add_all(slas)
        db.flush()

        orgs: list[Organization] = []
        for i in range(10):
            orgs.append(
                Organization(
                    name=f"Acme Client {i + 1}",
                    domain=f"client{i + 1}.example",
                    plan=random.choice(["business", "enterprise", "startup"]),
                    billing_contact_email=f"billing{i + 1}@client{i + 1}.example",
                    external_ref=f"ORG-DEMO-{i + 1:03d}",
                )
            )
        db.add_all(orgs)
        db.flush()

        support_users: list[User] = [
            User(
                email="admin@supportdesk.local",
                full_name="Avery Admin",
                role="support_admin",
                hashed_password=hash_password(DEMO_PASSWORD),
            )
        ]
        for index, team in enumerate(teams):
            support_users.append(
                User(
                    email=f"lead{index + 1}@supportdesk.local",
                    full_name=f"Lead {team.name.split()[0]}",
                    role="team_lead",
                    team_id=team.id,
                    hashed_password=hash_password(DEMO_PASSWORD),
                )
            )
        for i in range(8):
            team = teams[i % len(teams)]
            support_users.append(
                User(
                    email=("agent@supportdesk.local" if i == 0 else f"agent{i + 1}@supportdesk.local"),
                    full_name=f"Support Agent {i + 1}",
                    role="support_agent",
                    team_id=team.id,
                    hashed_password=hash_password(DEMO_PASSWORD),
                )
            )
        db.add_all(support_users)

        customer_users: list[User] = []
        for org_index, org in enumerate(orgs):
            for contact_index in range(3):
                email = "customer@client1.example" if org_index == 0 and contact_index == 0 else f"contact{contact_index + 1}@client{org_index + 1}.example"
                customer_users.append(
                    User(
                        organization_id=org.id,
                        email=email,
                        full_name=f"Client {org_index + 1} Contact {contact_index + 1}",
                        role="customer_user",
                        hashed_password=hash_password(DEMO_PASSWORD),
                    )
                )
        db.add_all(customer_users)
        db.flush()

        ticket_statuses = ["new", "open", "pending_customer", "pending_internal", "escalated", "resolved", "closed"]
        priorities = ["low", "normal", "high", "urgent"]
        tickets: list[Ticket] = []
        for i in range(70):
            org = orgs[i % len(orgs)]
            requester = customer_users[(i * 3) % len(customer_users)]
            if requester.organization_id != org.id:
                requester = next(user for user in customer_users if user.organization_id == org.id)
            category = categories[i % len(categories)]
            priority = priorities[i % len(priorities)]
            ticket = create_ticket(
                db,
                organization_id=org.id,
                requester_id=requester.id,
                category_id=category.id,
                subject=f"{category.name} case {i + 1}: customer workflow needs review",
                description=(
                    "Customer reported an issue that includes mock PII such as a contact name, "
                    "account identifier, and operational context for support triage."
                ),
                priority=priority,
            )
            queue = queues[i % len(queues)]
            ticket.queue_id = queue.id
            ticket.team_id = queue.team_id
            ticket.assigned_agent_id = support_users[4 + (i % 8)].id if i % 3 != 0 else None
            ticket.status = ticket_statuses[i % len(ticket_statuses)]
            created = utcnow() - timedelta(days=i % 28, hours=i % 8)
            ticket.created_at = created
            ticket.updated_at = created + timedelta(hours=i % 6)
            ticket.first_response_due_at = created + timedelta(minutes=ticket.sla_policy.first_response_minutes)
            ticket.resolution_due_at = created + timedelta(minutes=ticket.sla_policy.resolution_minutes)
            if ticket.status in {"pending_customer", "pending_internal", "escalated", "resolved", "closed"}:
                ticket.first_response_at = ticket.created_at + timedelta(minutes=min(ticket.sla_policy.first_response_minutes, 90))
            if ticket.status in {"resolved", "closed"}:
                ticket.resolved_at = ticket.created_at + timedelta(hours=6 + (i % 12))
            if ticket.status == "closed":
                ticket.closed_at = ticket.resolved_at + timedelta(days=1)
            if i % 11 == 0 and ticket.status not in {"resolved", "closed"}:
                ticket.resolution_due_at = utcnow() - timedelta(hours=2 + i % 4)
            tickets.append(ticket)
        db.flush()

        for ticket in tickets:
            db.add(
                Reply(
                    ticket_id=ticket.id,
                    author_id=ticket.requester_id,
                    body="Customer-visible message with mock account context and steps already tried.",
                    created_at=ticket.created_at + timedelta(minutes=10),
                )
            )
            if ticket.first_response_at:
                author_id = ticket.assigned_agent_id or support_users[4].id
                db.add(
                    Reply(
                        ticket_id=ticket.id,
                        author_id=author_id,
                        body="Thanks for the details. We are reviewing the case and will keep this thread updated.",
                        created_at=ticket.first_response_at,
                    )
                )
            if ticket.id % 2 == 0 or ticket.id == tickets[0].id:
                db.add(
                    InternalNote(
                        ticket_id=ticket.id,
                        author_id=support_users[4 + (ticket.id % 8)].id,
                        body="Internal-only triage note: contains operational context and customer risk indicators.",
                        created_at=ticket.created_at + timedelta(minutes=25),
                    )
                )

        settings.upload_dir.mkdir(parents=True, exist_ok=True)
        for i, ticket in enumerate(tickets[:25]):
            category = "support_evidence" if i % 5 == 0 else "customer_attachment"
            filename = f"ticket-{ticket.id}-attachment-{i + 1}.txt"
            stored = f"{ticket.id}/seed-{i + 1}-{filename}"
            path = settings.upload_dir / stored
            path.parent.mkdir(parents=True, exist_ok=True)
            content = f"Mock support attachment for ticket {ticket.id}. Category: {category}.\n"
            path.write_text(content, encoding="utf-8")
            db.add(
                Attachment(
                    ticket_id=ticket.id,
                    uploader_id=ticket.requester_id if category == "customer_attachment" else support_users[4].id,
                    category=category,
                    original_filename=filename,
                    stored_filename=stored,
                    content_type="text/plain",
                    size_bytes=len(content.encode("utf-8")),
                    sha256=hashlib.sha256(content.encode("utf-8")).hexdigest(),
                )
            )

        escalated_tickets = [ticket for ticket in tickets if ticket.status == "escalated"]
        for i in range(20):
            ticket = escalated_tickets[i % len(escalated_tickets)] if escalated_tickets else tickets[i]
            status = ["requested", "accepted", "in_review", "resolved", "rejected"][i % 5]
            owner = support_users[1 + (i % 3)]
            db.add(
                Escalation(
                    ticket_id=ticket.id,
                    requested_by_id=ticket.assigned_agent_id or support_users[4].id,
                    owner_id=owner.id,
                    reason="Internal escalation reason with customer impact and SLA exception details.",
                    status=status,
                    resolution="Resolved by coordinated follow-up." if status == "resolved" else None,
                    created_at=ticket.updated_at,
                    updated_at=ticket.updated_at + timedelta(hours=2),
                    resolved_at=ticket.updated_at + timedelta(hours=4) if status in {"resolved", "rejected"} else None,
                )
            )

        kb_statuses = ["draft", "in_review", "published", "archived"]
        for i in range(20):
            title = f"Support playbook article {i + 1}"
            status = kb_statuses[i % len(kb_statuses)]
            db.add(
                KnowledgeBaseArticle(
                    title=title,
                    slug=f"{slugify(title)}-{i + 1}",
                    summary="Practical guidance for customers and support teams.",
                    body=(
                        "This article explains a realistic support workflow, troubleshooting steps, "
                        "and escalation criteria. Draft and staff-only content is protected from customers."
                    ),
                    status=status,
                    visibility="staff_only" if i % 6 == 0 else "public",
                    author_id=support_users[4 + (i % 8)].id,
                    reviewer_id=support_users[1 + (i % 3)].id if status == "published" else None,
                    published_at=utcnow() - timedelta(days=i) if status == "published" else None,
                )
            )

        admin = support_users[0]
        db.add(ApiKey(name="Demo integration key", key_hash=hash_token(DEMO_API_KEY), created_by_id=admin.id))
        db.add(
            WebhookEndpoint(
                name="Local webhook outbox",
                url="local://webhook-outbox",
                secret="whsec_demo_local",
                events=["ticket.created", "ticket.updated"],
                created_by_id=admin.id,
            )
        )
        for user in support_users[:5] + customer_users[:5]:
            db.add(Notification(user_id=user.id, title="Seeded demo notification", body="A workflow event is ready for review.", link="/tickets"))
        for i, ticket in enumerate(tickets[:30]):
            db.add(
                AuditLog(
                    actor_id=support_users[i % len(support_users)].id,
                    action="seed.ticket_access",
                    entity_type="ticket",
                    entity_id=str(ticket.id),
                    details={"seeded": True},
                )
            )
        db.commit()
    finally:
        db.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Initialize and seed the Customer Support Desk database.")
    parser.add_argument("--reset", action="store_true", help="Drop and recreate all tables before seeding.")
    args = parser.parse_args()
    seed_database(reset=args.reset)
    print("Seed complete.")
    print("Demo password:", DEMO_PASSWORD)
    print("Demo API key:", DEMO_API_KEY)


if __name__ == "__main__":
    main()
