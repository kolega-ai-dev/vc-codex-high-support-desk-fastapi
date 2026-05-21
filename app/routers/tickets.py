from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import FileResponse, Response
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.deps import can_download_attachment, current_user, ensure_ticket_access, is_staff
from app.models import Attachment, Escalation, InternalNote, Queue, Reply, Ticket, User, utcnow
from app.schemas import (
    AttachmentOut,
    EscalationCreate,
    EscalationOut,
    InternalNoteCreate,
    InternalNoteOut,
    ReplyCreate,
    ReplyOut,
    TicketCreate,
    TicketOut,
    TicketUpdate,
)
from app.services import (
    create_ticket,
    csv_response,
    dispatch_webhooks,
    filter_ticket_scope,
    log_audit,
    notify_ticket_participants,
    persist_upload,
    transition_ticket,
)

router = APIRouter(prefix="/api/tickets", tags=["tickets"])


def serialize_ticket(ticket: Ticket, user: User) -> dict:
    payload = TicketOut.model_validate(ticket).model_dump(mode="json")
    if not is_staff(user):
        payload["internal_notes"] = []
        payload["attachments"] = [item for item in payload["attachments"] if item["category"] == "customer_attachment"]
        for escalation in payload["escalations"]:
            escalation["reason"] = "Escalated for support review"
            escalation["resolution"] = escalation["resolution"] if escalation["status"] == "resolved" else None
    return payload


@router.get("")
def list_tickets(
    status_filter: str | None = None,
    priority: str | None = None,
    category_id: int | None = None,
    team_id: int | None = None,
    assigned_agent_id: int | None = None,
    overdue: bool = False,
    search: str | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> dict:
    query = filter_ticket_scope(db.query(Ticket), user)
    if status_filter:
        query = query.filter(Ticket.status == status_filter)
    if priority:
        query = query.filter(Ticket.priority == priority)
    if category_id:
        query = query.filter(Ticket.category_id == category_id)
    if team_id and user.role == "support_admin":
        query = query.filter(Ticket.team_id == team_id)
    if assigned_agent_id:
        query = query.filter(Ticket.assigned_agent_id == assigned_agent_id)
    if overdue:
        query = query.filter(Ticket.resolution_due_at < datetime.now(timezone.utc), Ticket.status.notin_(["resolved", "closed"]))
    if search:
        like = f"%{search}%"
        query = query.filter(or_(Ticket.subject.ilike(like), Ticket.description.ilike(like)))
    tickets = query.order_by(Ticket.updated_at.desc()).limit(200).all()
    return {"tickets": [serialize_ticket(ticket, user) for ticket in tickets]}


@router.get("/export.csv")
def export_scoped_tickets(db: Session = Depends(get_db), user: User = Depends(current_user)) -> Response:
    tickets = filter_ticket_scope(db.query(Ticket), user).order_by(Ticket.created_at.desc()).all()
    rows = [
        {
            "id": ticket.id,
            "organization": ticket.organization.name,
            "requester": ticket.requester.email,
            "subject": ticket.subject,
            "priority": ticket.priority,
            "status": ticket.status,
            "category": ticket.category.name,
            "created_at": ticket.created_at.isoformat(),
            "resolution_due_at": ticket.resolution_due_at.isoformat(),
        }
        for ticket in tickets
    ]
    data = csv_response(
        rows,
        ["id", "organization", "requester", "subject", "priority", "status", "category", "created_at", "resolution_due_at"],
    )
    log_audit(db, actor=user, action="ticket.export", entity_type="ticket", entity_id="scoped", details={"count": len(rows)})
    db.commit()
    return Response(data, media_type="text/csv", headers={"Content-Disposition": "attachment; filename=tickets.csv"})


@router.post("", status_code=201)
def create_ticket_route(payload: TicketCreate, request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    if user.role == "customer_user":
        organization_id = user.organization_id
        requester_id = user.id
    elif user.role == "support_admin":
        organization_id = payload.organization_id
        requester_id = payload.requester_id
    else:
        raise HTTPException(status_code=403, detail="Only customers and support admins can create tickets for customers")
    if not organization_id or not requester_id:
        raise HTTPException(status_code=400, detail="Organization and requester are required")
    ticket = create_ticket(
        db,
        organization_id=organization_id,
        requester_id=requester_id,
        category_id=payload.category_id,
        subject=payload.subject.strip(),
        description=payload.description.strip(),
        priority=payload.priority,
    )
    log_audit(db, actor=user, action="ticket.create", entity_type="ticket", entity_id=ticket.id, request=request)
    notify_ticket_participants(db, ticket, "New support ticket", ticket.subject)
    dispatch_webhooks(db, "ticket.created", {"id": ticket.id, "status": ticket.status, "subject": ticket.subject})
    db.commit()
    db.refresh(ticket)
    return serialize_ticket(ticket, user)


@router.get("/{ticket_id}")
def get_ticket(ticket_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    ticket = db.get(Ticket, ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found")
    ensure_ticket_access(user, ticket)
    log_audit(db, actor=user, action="ticket.view", entity_type="ticket", entity_id=ticket.id, request=request)
    db.commit()
    return serialize_ticket(ticket, user)


@router.patch("/{ticket_id}")
def update_ticket(ticket_id: int, payload: TicketUpdate, request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    ticket = db.get(Ticket, ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found")
    ensure_ticket_access(user, ticket)
    changes: dict = {}
    if user.role == "customer_user":
        if payload.status:
            transition_ticket(ticket, payload.status, user)
            changes["status"] = payload.status
        forbidden = [payload.priority, payload.assigned_agent_id, payload.queue_id, payload.category_id]
        if any(value is not None for value in forbidden):
            raise HTTPException(status_code=403, detail="Customers cannot change routing or priority")
    else:
        if payload.subject is not None:
            ticket.subject = payload.subject.strip()
            changes["subject"] = ticket.subject
        if payload.description is not None:
            ticket.description = payload.description.strip()
            changes["description"] = "updated"
        if payload.category_id is not None:
            ticket.category_id = payload.category_id
            changes["category_id"] = payload.category_id
        if payload.priority is not None:
            ticket.priority = payload.priority
            changes["priority"] = payload.priority
        if payload.queue_id is not None:
            if user.role not in {"support_admin", "team_lead"}:
                raise HTTPException(status_code=403, detail="Only leads and admins can reassign queues")
            queue = db.get(Queue, payload.queue_id)
            if not queue:
                raise HTTPException(status_code=400, detail="Invalid queue")
            if user.role == "team_lead" and queue.team_id != user.team_id:
                raise HTTPException(status_code=403, detail="Cannot reassign outside managed team")
            ticket.queue_id = queue.id
            ticket.team_id = queue.team_id
            changes["queue_id"] = queue.id
        if payload.assigned_agent_id is not None:
            if user.role not in {"support_admin", "team_lead"}:
                raise HTTPException(status_code=403, detail="Use claim to assign yourself")
            assignee = db.get(User, payload.assigned_agent_id)
            if not assignee or assignee.role not in {"support_agent", "team_lead"} or not assignee.is_active:
                raise HTTPException(status_code=400, detail="Invalid assignee")
            if user.role == "team_lead" and assignee.team_id != user.team_id:
                raise HTTPException(status_code=403, detail="Cannot assign outside managed team")
            ticket.assigned_agent_id = assignee.id
            changes["assigned_agent_id"] = assignee.id
        if payload.status:
            transition_ticket(ticket, payload.status, user)
            changes["status"] = payload.status
    log_audit(db, actor=user, action="ticket.update", entity_type="ticket", entity_id=ticket.id, details=changes, request=request)
    notify_ticket_participants(db, ticket, "Ticket updated", f"{ticket.subject} is now {ticket.status}")
    dispatch_webhooks(db, "ticket.updated", {"id": ticket.id, "status": ticket.status, "subject": ticket.subject})
    db.commit()
    db.refresh(ticket)
    return serialize_ticket(ticket, user)


@router.post("/{ticket_id}/claim")
def claim_ticket(ticket_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    if user.role not in {"support_agent", "team_lead"}:
        raise HTTPException(status_code=403, detail="Only support staff can claim tickets")
    ticket = db.get(Ticket, ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found")
    ensure_ticket_access(user, ticket)
    ticket.assigned_agent_id = user.id
    if ticket.status == "new":
        transition_ticket(ticket, "open", user)
    log_audit(db, actor=user, action="ticket.claim", entity_type="ticket", entity_id=ticket.id, request=request)
    db.commit()
    db.refresh(ticket)
    return serialize_ticket(ticket, user)


@router.post("/{ticket_id}/replies", response_model=ReplyOut, status_code=201)
def add_reply(ticket_id: int, payload: ReplyCreate, request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)) -> Reply:
    ticket = db.get(Ticket, ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found")
    ensure_ticket_access(user, ticket)
    reply = Reply(ticket_id=ticket.id, author_id=user.id, body=payload.body.strip())
    db.add(reply)
    if is_staff(user):
        if ticket.first_response_at is None:
            ticket.first_response_at = utcnow()
        if ticket.status in {"new", "open", "pending_internal"}:
            transition_ticket(ticket, "pending_customer", user)
    elif ticket.status in {"pending_customer", "resolved", "closed"}:
        transition_ticket(ticket, "open", user)
    log_audit(db, actor=user, action="ticket.reply", entity_type="ticket", entity_id=ticket.id, request=request)
    notify_ticket_participants(db, ticket, "New ticket reply", ticket.subject)
    dispatch_webhooks(db, "ticket.updated", {"id": ticket.id, "status": ticket.status, "subject": ticket.subject})
    db.commit()
    db.refresh(reply)
    return reply


@router.post("/{ticket_id}/internal-notes", response_model=InternalNoteOut, status_code=201)
def add_internal_note(ticket_id: int, payload: InternalNoteCreate, request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)) -> InternalNote:
    if not is_staff(user):
        raise HTTPException(status_code=403, detail="Internal notes are staff-only")
    ticket = db.get(Ticket, ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found")
    ensure_ticket_access(user, ticket)
    note = InternalNote(ticket_id=ticket.id, author_id=user.id, body=payload.body.strip())
    db.add(note)
    log_audit(db, actor=user, action="ticket.internal_note", entity_type="ticket", entity_id=ticket.id, request=request)
    db.commit()
    db.refresh(note)
    return note


@router.post("/{ticket_id}/attachments", response_model=AttachmentOut, status_code=201)
async def upload_attachment(
    ticket_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
    category: str = Form("customer_attachment"),
    file: UploadFile = File(...),
) -> Attachment:
    ticket = db.get(Ticket, ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found")
    ensure_ticket_access(user, ticket)
    attachment = await persist_upload(db, ticket, user, file, category)
    log_audit(
        db,
        actor=user,
        action="attachment.upload",
        entity_type="attachment",
        entity_id=attachment.id,
        details={"ticket_id": ticket.id, "category": category},
        request=request,
    )
    db.commit()
    db.refresh(attachment)
    return attachment


@router.get("/attachments/{attachment_id}/download")
def download_attachment(attachment_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)) -> FileResponse:
    attachment = db.get(Attachment, attachment_id)
    if not attachment:
        raise HTTPException(status_code=404, detail="Attachment not found")
    if not can_download_attachment(user, attachment):
        raise HTTPException(status_code=403, detail="Attachment is outside your permitted scope")
    path = settings.upload_dir / attachment.stored_filename
    if not path.exists() or not path.is_file():
        raise HTTPException(status_code=404, detail="Stored file is missing")
    log_audit(
        db,
        actor=user,
        action="attachment.download",
        entity_type="attachment",
        entity_id=attachment.id,
        details={"ticket_id": attachment.ticket_id},
        request=request,
    )
    db.commit()
    return FileResponse(path, filename=attachment.original_filename, media_type=attachment.content_type)


@router.post("/{ticket_id}/escalations", response_model=EscalationOut, status_code=201)
def request_escalation(ticket_id: int, payload: EscalationCreate, request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)) -> Escalation:
    if not is_staff(user):
        raise HTTPException(status_code=403, detail="Only support staff can escalate tickets")
    ticket = db.get(Ticket, ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found")
    ensure_ticket_access(user, ticket)
    escalation = Escalation(
        ticket_id=ticket.id,
        requested_by_id=user.id,
        owner_id=payload.owner_id,
        reason=payload.reason.strip(),
        status="requested",
    )
    db.add(escalation)
    if ticket.status != "escalated":
        transition_ticket(ticket, "escalated", user)
    log_audit(db, actor=user, action="ticket.escalate", entity_type="ticket", entity_id=ticket.id, request=request)
    notify_ticket_participants(db, ticket, "Ticket escalated", ticket.subject)
    db.commit()
    db.refresh(escalation)
    return escalation


@router.delete("/{ticket_id}")
def delete_ticket(ticket_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    if user.role != "support_admin":
        raise HTTPException(status_code=403, detail="Only support admins can delete tickets")
    ticket = db.get(Ticket, ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found")
    attachment_paths = [settings.upload_dir / attachment.stored_filename for attachment in ticket.attachments]
    log_audit(db, actor=user, action="ticket.delete", entity_type="ticket", entity_id=ticket.id, request=request)
    db.delete(ticket)
    db.commit()
    for path in attachment_paths:
        Path(path).unlink(missing_ok=True)
    return {"ok": True}
