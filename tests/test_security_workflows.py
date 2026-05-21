import os

os.environ["DATABASE_URL"] = "sqlite:///./test_supportdesk.db"
os.environ["UPLOAD_DIR"] = "test_uploads"
os.environ["SECRET_KEY"] = "test-secret-key"

from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.main import app
from app.models import Attachment, InternalNote, Ticket, User
from app.seed import DEMO_API_KEY, DEMO_PASSWORD, seed_database


def setup_module():
    seed_database(reset=True)


def login(email: str) -> TestClient:
    client = TestClient(app)
    response = client.post("/api/auth/login", json={"email": email, "password": DEMO_PASSWORD})
    assert response.status_code == 200, response.text
    return client


def test_customer_scope_blocks_other_organizations_and_internal_data():
    db = SessionLocal()
    try:
      customer = db.query(User).filter(User.email == "customer@client1.example").one()
      own_ticket = db.query(Ticket).filter(Ticket.organization_id == customer.organization_id).first()
      other_ticket = db.query(Ticket).filter(Ticket.organization_id != customer.organization_id).first()
      internal_ticket = db.query(Ticket).join(InternalNote).filter(Ticket.organization_id == customer.organization_id).first()
      support_attachment = (
          db.query(Attachment)
          .join(Ticket)
          .filter(Ticket.organization_id == customer.organization_id, Attachment.category == "support_evidence")
          .first()
      )
    finally:
      db.close()

    client = login("customer@client1.example")
    assert client.get(f"/api/tickets/{own_ticket.id}").status_code == 200
    assert client.get(f"/api/tickets/{other_ticket.id}").status_code == 403

    detail = client.get(f"/api/tickets/{internal_ticket.id}").json()
    assert detail["internal_notes"] == []
    assert all(item["category"] == "customer_attachment" for item in detail["attachments"])
    assert client.get(f"/api/tickets/attachments/{support_attachment.id}/download").status_code == 403


def test_agent_and_lead_ticket_escalation_workflow():
    db = SessionLocal()
    try:
      agent = db.query(User).filter(User.email == "agent@supportdesk.local").one()
      ticket = (
          db.query(Ticket)
          .filter(Ticket.team_id == agent.team_id, Ticket.status.in_(["new", "open", "pending_internal"]))
          .first()
      )
    finally:
      db.close()

    agent_client = login("agent@supportdesk.local")
    assert agent_client.post(f"/api/tickets/{ticket.id}/claim").status_code == 200
    assert agent_client.post(f"/api/tickets/{ticket.id}/internal-notes", json={"body": "Internal triage note for test."}).status_code == 201
    assert agent_client.post(f"/api/tickets/{ticket.id}/replies", json={"body": "Public test response."}).status_code == 201
    escalation = agent_client.post(
        f"/api/tickets/{ticket.id}/escalations",
        json={"reason": "SLA risk requires lead review for this test case."},
    )
    assert escalation.status_code == 201, escalation.text

    lead_client = login("lead1@supportdesk.local")
    update = lead_client.patch(
        f"/api/escalations/{escalation.json()['id']}",
        json={"status": "accepted", "resolution": "Lead accepted for review."},
    )
    assert update.status_code == 200, update.text


def test_reports_and_integration_api_key_work():
    admin = login("admin@supportdesk.local")
    report = admin.get("/api/reports/exports/sla.csv")
    assert report.status_code == 200
    assert "first_response_due_at" in report.text

    db = SessionLocal()
    try:
      org = db.query(User).filter(User.email == "customer@client1.example").one().organization
      category_id = db.query(Ticket).first().category_id
    finally:
      db.close()

    integration = TestClient(app)
    created = integration.post(
        "/api/integrations/tickets",
        headers={"X-API-Key": DEMO_API_KEY},
        json={
            "organization_external_ref": org.external_ref,
            "requester_email": "api-contact@client1.example",
            "requester_name": "API Contact",
            "subject": "API-created support case",
            "description": "Created by the local integration endpoint for verification.",
            "category_id": category_id,
            "priority": "normal",
        },
    )
    assert created.status_code == 201, created.text
    assert set(created.json()) == {"id", "status", "subject"}
