from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import current_user, ensure_ticket_access
from app.models import Escalation, Ticket, User
from app.schemas import EscalationOut, EscalationUpdate
from app.services import log_audit, notify_ticket_participants, transition_escalation

router = APIRouter(prefix="/api/escalations", tags=["escalations"])


@router.get("", response_model=list[EscalationOut])
def list_escalations(status_filter: str | None = None, db: Session = Depends(get_db), user: User = Depends(current_user)) -> list[Escalation]:
    if user.role == "customer_user":
        raise HTTPException(status_code=403, detail="Escalation queue is staff-only")
    query = db.query(Escalation).join(Ticket)
    if user.role in {"support_agent", "team_lead"}:
        query = query.filter(Ticket.team_id == user.team_id)
    if status_filter:
        query = query.filter(Escalation.status == status_filter)
    return query.order_by(Escalation.updated_at.desc()).limit(200).all()


@router.patch("/{escalation_id}", response_model=EscalationOut)
def update_escalation(
    escalation_id: int,
    payload: EscalationUpdate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> Escalation:
    if user.role not in {"team_lead", "support_admin"}:
        raise HTTPException(status_code=403, detail="Only team leads and admins can review escalations")
    escalation = db.get(Escalation, escalation_id)
    if not escalation:
        raise HTTPException(status_code=404, detail="Escalation not found")
    ensure_ticket_access(user, escalation.ticket)
    changes: dict = {}
    if payload.status:
        transition_escalation(escalation, payload.status)
        changes["status"] = payload.status
    if payload.owner_id is not None:
        owner = db.get(User, payload.owner_id)
        if not owner or owner.role not in {"team_lead", "support_admin"}:
            raise HTTPException(status_code=400, detail="Invalid escalation owner")
        if user.role == "team_lead" and owner.team_id != user.team_id:
            raise HTTPException(status_code=403, detail="Cannot assign escalation outside managed team")
        escalation.owner_id = owner.id
        changes["owner_id"] = owner.id
    if payload.resolution is not None:
        escalation.resolution = payload.resolution.strip()
        changes["resolution"] = "updated"
    if payload.assigned_agent_id is not None:
        assignee = db.get(User, payload.assigned_agent_id)
        if not assignee or assignee.role not in {"support_agent", "team_lead"}:
            raise HTTPException(status_code=400, detail="Invalid ticket assignee")
        if user.role == "team_lead" and assignee.team_id != user.team_id:
            raise HTTPException(status_code=403, detail="Cannot assign ticket outside managed team")
        escalation.ticket.assigned_agent_id = assignee.id
        changes["assigned_agent_id"] = assignee.id
    if payload.priority:
        escalation.ticket.priority = payload.priority
        changes["priority"] = payload.priority
    log_audit(db, actor=user, action="escalation.update", entity_type="escalation", entity_id=escalation.id, details=changes, request=request)
    notify_ticket_participants(db, escalation.ticket, "Escalation updated", escalation.ticket.subject)
    db.commit()
    db.refresh(escalation)
    return escalation
