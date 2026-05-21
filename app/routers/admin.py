from __future__ import annotations

import csv
from datetime import datetime, timezone
from io import StringIO

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import current_user, require_roles
from app.models import (
    ApiKey,
    AuditLog,
    Category,
    Escalation,
    Organization,
    Queue,
    SlaPolicy,
    Team,
    Ticket,
    User,
    WebhookEndpoint,
)
from app.schemas import (
    ApiKeyCreate,
    ApiKeyCreated,
    ApiKeyOut,
    AuditOut,
    CategoryOut,
    OrganizationOut,
    QueueOut,
    SlaPolicyOut,
    TeamOut,
    UserCreateAdmin,
    UserOut,
    UserUpdateAdmin,
    WebhookCreate,
    WebhookOut,
)
from app.security import hash_password, new_plain_token
from app.services import create_api_key, csv_response, log_audit, send_mock_email

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_roles("support_admin"))])


@router.get("/users", response_model=list[UserOut])
def list_users(db: Session = Depends(get_db)) -> list[User]:
    return db.query(User).order_by(User.role, User.email).all()


@router.post("/users", response_model=UserOut, status_code=201)
def create_user(payload: UserCreateAdmin, request: Request, db: Session = Depends(get_db), actor: User = Depends(current_user)) -> User:
    if db.query(User).filter(User.email == payload.email.lower()).first():
        raise HTTPException(status_code=409, detail="Email already exists")
    if payload.role == "customer_user" and not payload.organization_id:
        raise HTTPException(status_code=400, detail="Customer users require an organization")
    if payload.role in {"support_agent", "team_lead"} and not payload.team_id:
        raise HTTPException(status_code=400, detail="Support staff require a team")
    user = User(
        email=payload.email.lower(),
        full_name=payload.full_name.strip(),
        role=payload.role,
        organization_id=payload.organization_id,
        team_id=payload.team_id,
        hashed_password=hash_password(payload.password),
    )
    db.add(user)
    db.flush()
    log_audit(db, actor=actor, action="user.create", entity_type="user", entity_id=user.id, request=request)
    send_mock_email(user.email, "Customer Support Desk account", "A local demo account was created for you.")
    db.commit()
    db.refresh(user)
    return user


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(user_id: int, payload: UserUpdateAdmin, request: Request, db: Session = Depends(get_db), actor: User = Depends(current_user)) -> User:
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    changes: dict = {}
    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
        changes["full_name"] = "updated"
    if payload.role is not None and payload.role != user.role:
        changes["role"] = {"from": user.role, "to": payload.role}
        user.role = payload.role
    if payload.is_active is not None:
        user.is_active = payload.is_active
        changes["is_active"] = payload.is_active
    if payload.organization_id is not None:
        user.organization_id = payload.organization_id
        changes["organization_id"] = payload.organization_id
    if payload.team_id is not None:
        user.team_id = payload.team_id
        changes["team_id"] = payload.team_id
    log_audit(db, actor=actor, action="user.update", entity_type="user", entity_id=user.id, details=changes, request=request)
    if "role" in changes:
        log_audit(db, actor=actor, action="user.role_change", entity_type="user", entity_id=user.id, details=changes["role"], request=request)
    db.commit()
    db.refresh(user)
    return user


@router.get("/organizations", response_model=list[OrganizationOut])
def list_organizations(db: Session = Depends(get_db)) -> list[Organization]:
    return db.query(Organization).order_by(Organization.name).all()


@router.get("/teams", response_model=list[TeamOut])
def list_teams(db: Session = Depends(get_db)) -> list[Team]:
    return db.query(Team).order_by(Team.name).all()


@router.post("/teams", response_model=TeamOut, status_code=201)
def create_team(payload: dict, request: Request, db: Session = Depends(get_db), actor: User = Depends(current_user)) -> Team:
    team = Team(name=str(payload.get("name", "")).strip(), description=str(payload.get("description", "")).strip())
    if not team.name:
        raise HTTPException(status_code=400, detail="Team name is required")
    db.add(team)
    db.flush()
    log_audit(db, actor=actor, action="settings.team_create", entity_type="team", entity_id=team.id, request=request)
    db.commit()
    return team


@router.get("/queues", response_model=list[QueueOut])
def list_queues(db: Session = Depends(get_db)) -> list[Queue]:
    return db.query(Queue).order_by(Queue.name).all()


@router.post("/queues", response_model=QueueOut, status_code=201)
def create_queue(payload: dict, request: Request, db: Session = Depends(get_db), actor: User = Depends(current_user)) -> Queue:
    queue = Queue(
        name=str(payload.get("name", "")).strip(),
        description=str(payload.get("description", "")).strip(),
        team_id=int(payload.get("team_id") or 0),
    )
    if not queue.name or not db.get(Team, queue.team_id):
        raise HTTPException(status_code=400, detail="Valid queue name and team are required")
    db.add(queue)
    db.flush()
    log_audit(db, actor=actor, action="settings.queue_create", entity_type="queue", entity_id=queue.id, request=request)
    db.commit()
    return queue


@router.get("/categories", response_model=list[CategoryOut])
def list_categories(db: Session = Depends(get_db)) -> list[Category]:
    return db.query(Category).order_by(Category.name).all()


@router.post("/categories", response_model=CategoryOut, status_code=201)
def create_category(payload: dict, request: Request, db: Session = Depends(get_db), actor: User = Depends(current_user)) -> Category:
    category = Category(name=str(payload.get("name", "")).strip(), description=str(payload.get("description", "")).strip())
    if not category.name:
        raise HTTPException(status_code=400, detail="Category name is required")
    db.add(category)
    db.flush()
    log_audit(db, actor=actor, action="settings.category_create", entity_type="category", entity_id=category.id, request=request)
    db.commit()
    return category


@router.get("/slas", response_model=list[SlaPolicyOut])
def list_slas(db: Session = Depends(get_db)) -> list[SlaPolicy]:
    return db.query(SlaPolicy).order_by(SlaPolicy.priority).all()


@router.post("/slas", response_model=SlaPolicyOut, status_code=201)
def create_sla(payload: dict, request: Request, db: Session = Depends(get_db), actor: User = Depends(current_user)) -> SlaPolicy:
    sla = SlaPolicy(
        name=str(payload.get("name", "Standard")).strip(),
        priority=str(payload.get("priority", "normal")).strip(),
        first_response_minutes=int(payload.get("first_response_minutes") or 60),
        resolution_minutes=int(payload.get("resolution_minutes") or 480),
    )
    db.add(sla)
    db.flush()
    log_audit(db, actor=actor, action="settings.sla_create", entity_type="sla_policy", entity_id=sla.id, request=request)
    db.commit()
    return sla


@router.post("/imports/customers")
async def import_customers(request: Request, file: UploadFile = File(...), db: Session = Depends(get_db), actor: User = Depends(current_user)) -> dict:
    raw = (await file.read()).decode("utf-8-sig")
    reader = csv.DictReader(StringIO(raw))
    required = {"organization_name", "domain", "contact_email", "contact_name"}
    if not required.issubset(reader.fieldnames or []):
        raise HTTPException(status_code=400, detail="CSV must include organization_name, domain, contact_email, contact_name")
    created_orgs = 0
    created_users = 0
    for row in reader:
        domain = row["domain"].strip().lower()
        org = db.query(Organization).filter(Organization.domain == domain).first()
        if not org:
            org = Organization(
                name=row["organization_name"].strip(),
                domain=domain,
                plan=row.get("plan", "business") or "business",
                billing_contact_email=row["contact_email"].strip().lower(),
                external_ref=row.get("external_ref") or f"ORG-{new_plain_token()[:10]}",
            )
            db.add(org)
            db.flush()
            created_orgs += 1
        email = row["contact_email"].strip().lower()
        if not db.query(User).filter(User.email == email).first():
            password = new_plain_token("Temp1!")
            user = User(
                organization_id=org.id,
                email=email,
                full_name=row["contact_name"].strip(),
                role="customer_user",
                hashed_password=hash_password(password),
            )
            db.add(user)
            created_users += 1
            send_mock_email(email, "Customer Support Desk import invite", f"Temporary local password: {password}")
    log_audit(
        db,
        actor=actor,
        action="customer.import",
        entity_type="organization",
        entity_id="csv",
        details={"created_orgs": created_orgs, "created_users": created_users},
        request=request,
    )
    db.commit()
    return {"created_orgs": created_orgs, "created_users": created_users}


def scoped_report_query(db: Session, actor: User):
    query = db.query(Ticket)
    if actor.role == "team_lead":
        query = query.filter(Ticket.team_id == actor.team_id)
    return query


@router.get("/exports/{report_name}.csv")
def export_report(report_name: str, request: Request, db: Session = Depends(get_db), actor: User = Depends(current_user)) -> Response:
    if report_name == "tickets":
        tickets = scoped_report_query(db, actor).order_by(Ticket.created_at.desc()).all()
        rows = [
            {
                "id": t.id,
                "organization": t.organization.name,
                "requester": t.requester.email,
                "subject": t.subject,
                "priority": t.priority,
                "status": t.status,
                "team": t.team.name,
                "queue": t.queue.name,
                "created_at": t.created_at.isoformat(),
                "resolved_at": t.resolved_at.isoformat() if t.resolved_at else "",
            }
            for t in tickets
        ]
        fields = ["id", "organization", "requester", "subject", "priority", "status", "team", "queue", "created_at", "resolved_at"]
    elif report_name == "sla":
        tickets = scoped_report_query(db, actor).order_by(Ticket.created_at.desc()).all()
        rows = [
            {
                "id": t.id,
                "priority": t.priority,
                "status": t.status,
                "first_response_due_at": t.first_response_due_at.isoformat(),
                "first_response_at": t.first_response_at.isoformat() if t.first_response_at else "",
                "resolution_due_at": t.resolution_due_at.isoformat(),
                "resolved_at": t.resolved_at.isoformat() if t.resolved_at else "",
                "first_response_met": bool(t.first_response_at and t.first_response_at <= t.first_response_due_at),
                "resolution_met": bool(t.resolved_at and t.resolved_at <= t.resolution_due_at),
            }
            for t in tickets
        ]
        fields = ["id", "priority", "status", "first_response_due_at", "first_response_at", "resolution_due_at", "resolved_at", "first_response_met", "resolution_met"]
    elif report_name == "escalations":
        query = db.query(Escalation).join(Ticket)
        if actor.role == "team_lead":
            query = query.filter(Ticket.team_id == actor.team_id)
        rows = [
            {
                "id": e.id,
                "ticket_id": e.ticket_id,
                "status": e.status,
                "owner": e.owner.email if e.owner else "",
                "created_at": e.created_at.isoformat(),
                "resolved_at": e.resolved_at.isoformat() if e.resolved_at else "",
            }
            for e in query.order_by(Escalation.created_at.desc()).all()
        ]
        fields = ["id", "ticket_id", "status", "owner", "created_at", "resolved_at"]
    else:
        raise HTTPException(status_code=404, detail="Unknown report")
    log_audit(db, actor=actor, action="report.export", entity_type="report", entity_id=report_name, details={"count": len(rows)}, request=request)
    db.commit()
    return Response(csv_response(rows, fields), media_type="text/csv", headers={"Content-Disposition": f"attachment; filename={report_name}.csv"})


@router.get("/audit", response_model=list[AuditOut])
def audit_log(action: str | None = None, entity_type: str | None = None, db: Session = Depends(get_db)) -> list[AuditLog]:
    query = db.query(AuditLog)
    if action:
        query = query.filter(AuditLog.action == action)
    if entity_type:
        query = query.filter(AuditLog.entity_type == entity_type)
    return query.order_by(AuditLog.created_at.desc()).limit(300).all()


@router.get("/api-keys", response_model=list[ApiKeyOut])
def list_api_keys(db: Session = Depends(get_db)) -> list[ApiKey]:
    return db.query(ApiKey).order_by(ApiKey.created_at.desc()).all()


@router.post("/api-keys", response_model=ApiKeyCreated, status_code=201)
def new_api_key(payload: ApiKeyCreate, request: Request, db: Session = Depends(get_db), actor: User = Depends(current_user)) -> dict:
    key, plain = create_api_key(db, payload.name, actor)
    log_audit(db, actor=actor, action="integration.api_key_create", entity_type="api_key", entity_id=key.id, request=request)
    db.commit()
    db.refresh(key)
    data = ApiKeyOut.model_validate(key).model_dump(mode="json")
    data["key"] = plain
    return data


@router.patch("/api-keys/{key_id}/revoke", response_model=ApiKeyOut)
def revoke_api_key(key_id: int, request: Request, db: Session = Depends(get_db), actor: User = Depends(current_user)) -> ApiKey:
    key = db.get(ApiKey, key_id)
    if not key:
        raise HTTPException(status_code=404, detail="API key not found")
    key.is_active = False
    log_audit(db, actor=actor, action="integration.api_key_revoke", entity_type="api_key", entity_id=key.id, request=request)
    db.commit()
    db.refresh(key)
    return key


@router.get("/webhooks", response_model=list[WebhookOut])
def list_webhooks(db: Session = Depends(get_db)) -> list[WebhookEndpoint]:
    return db.query(WebhookEndpoint).order_by(WebhookEndpoint.created_at.desc()).all()


@router.post("/webhooks", response_model=WebhookOut, status_code=201)
def create_webhook(payload: WebhookCreate, request: Request, db: Session = Depends(get_db), actor: User = Depends(current_user)) -> WebhookEndpoint:
    hook = WebhookEndpoint(name=payload.name.strip(), url=payload.url, secret=new_plain_token("whsec_"), events=payload.events, created_by_id=actor.id)
    db.add(hook)
    db.flush()
    log_audit(db, actor=actor, action="integration.webhook_create", entity_type="webhook", entity_id=hook.id, request=request)
    db.commit()
    db.refresh(hook)
    return hook


@router.patch("/webhooks/{hook_id}", response_model=WebhookOut)
def toggle_webhook(hook_id: int, payload: dict, request: Request, db: Session = Depends(get_db), actor: User = Depends(current_user)) -> WebhookEndpoint:
    hook = db.get(WebhookEndpoint, hook_id)
    if not hook:
        raise HTTPException(status_code=404, detail="Webhook not found")
    if "is_active" in payload:
        hook.is_active = bool(payload["is_active"])
    if "events" in payload:
        hook.events = list(payload["events"])
    log_audit(db, actor=actor, action="integration.webhook_update", entity_type="webhook", entity_id=hook.id, request=request)
    db.commit()
    db.refresh(hook)
    return hook


@router.get("/report-summary")
def report_summary(db: Session = Depends(get_db)) -> dict:
    now = datetime.now(timezone.utc)
    return {
        "tickets": db.query(func.count(Ticket.id)).scalar(),
        "overdue": db.query(func.count(Ticket.id)).filter(Ticket.resolution_due_at < now, Ticket.status.notin_(["resolved", "closed"])).scalar(),
        "escalations": db.query(func.count(Escalation.id)).scalar(),
        "active_users": db.query(func.count(User.id)).filter(User.is_active.is_(True)).scalar(),
    }
