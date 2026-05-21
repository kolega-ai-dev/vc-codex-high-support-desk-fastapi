from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import current_user
from app.models import Category, Escalation, Notification, Queue, SlaPolicy, Team, Ticket, User
from app.schemas import CategoryOut, NotificationOut, QueueOut, SlaPolicyOut, TeamOut
from app.services import filter_ticket_scope

router = APIRouter(prefix="/api", tags=["core"])


@router.get("/metadata")
def metadata(db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    return {
        "user": {
            "id": user.id,
            "role": user.role,
            "organization_id": user.organization_id,
            "team_id": user.team_id,
        },
        "categories": [CategoryOut.model_validate(row) for row in db.query(Category).filter(Category.is_active.is_(True)).all()],
        "teams": [TeamOut.model_validate(row) for row in db.query(Team).filter(Team.is_active.is_(True)).all()],
        "queues": [QueueOut.model_validate(row) for row in db.query(Queue).filter(Queue.is_active.is_(True)).all()],
        "slas": [SlaPolicyOut.model_validate(row) for row in db.query(SlaPolicy).filter(SlaPolicy.is_active.is_(True)).all()],
        "priorities": ["low", "normal", "high", "urgent"],
        "ticket_statuses": ["new", "open", "pending_customer", "pending_internal", "escalated", "resolved", "closed"],
    }


@router.get("/dashboard")
def dashboard(db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    base = filter_ticket_scope(db.query(Ticket), user)
    now = datetime.now(timezone.utc)
    counts = {status: 0 for status in ["new", "open", "pending_customer", "pending_internal", "escalated", "resolved", "closed"]}
    for status, count in base.with_entities(Ticket.status, func.count(Ticket.id)).group_by(Ticket.status).all():
        counts[status] = count
    overdue = base.filter(Ticket.resolution_due_at < now, Ticket.status.notin_(["resolved", "closed"])).count()
    mine = 0
    if user.role in {"support_agent", "team_lead"}:
        mine = base.filter(Ticket.assigned_agent_id == user.id).count()
    escalations = (
        db.query(Escalation)
        .join(Ticket)
        .filter(Ticket.team_id == user.team_id if user.role in {"support_agent", "team_lead"} else True)
        .filter(Escalation.status.in_(["requested", "accepted", "in_review"]))
        .count()
        if user.role != "customer_user"
        else 0
    )
    return {
        "role": user.role,
        "ticket_counts": counts,
        "overdue": overdue,
        "assigned_to_me": mine,
        "active_escalations": escalations,
        "unread_notifications": db.query(Notification).filter(Notification.user_id == user.id, Notification.is_read.is_(False)).count(),
    }


@router.get("/notifications", response_model=list[NotificationOut])
def notifications(db: Session = Depends(get_db), user: User = Depends(current_user)) -> list[Notification]:
    return (
        db.query(Notification)
        .filter(Notification.user_id == user.id)
        .order_by(Notification.created_at.desc())
        .limit(50)
        .all()
    )


@router.patch("/notifications/{notification_id}/read", response_model=NotificationOut)
def mark_notification_read(notification_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)) -> Notification:
    notification = db.get(Notification, notification_id)
    if not notification or notification.user_id != user.id:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Notification not found")
    notification.is_read = True
    db.add(notification)
    db.commit()
    db.refresh(notification)
    return notification
