from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import current_user
from app.models import Escalation, Ticket, User
from app.services import csv_response, log_audit

router = APIRouter(prefix="/api/reports", tags=["reports"])


def report_scope(db: Session, user: User):
    query = db.query(Ticket)
    if user.role == "team_lead":
        query = query.filter(Ticket.team_id == user.team_id)
    elif user.role == "support_agent":
        query = query.filter(Ticket.team_id == user.team_id)
    elif user.role == "customer_user":
        query = query.filter(Ticket.organization_id == user.organization_id)
    return query


@router.get("/summary")
def summary(db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    query = report_scope(db, user)
    now = datetime.now(timezone.utc)
    total = query.count()
    overdue = query.filter(Ticket.resolution_due_at < now, Ticket.status.notin_(["resolved", "closed"])).count()
    escalated = query.filter(Ticket.status == "escalated").count()
    resolved = query.filter(Ticket.status.in_(["resolved", "closed"])).count()
    return {"total": total, "overdue": overdue, "escalated": escalated, "resolved": resolved}


@router.get("/exports/{report_name}.csv")
def export_report(report_name: str, request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)) -> Response:
    if report_name not in {"tickets", "sla", "escalations"}:
        raise HTTPException(status_code=404, detail="Unknown report")
    if report_name == "escalations" and user.role == "customer_user":
        raise HTTPException(status_code=403, detail="Escalation exports are staff-only")
    if report_name == "tickets":
        tickets = report_scope(db, user).order_by(Ticket.created_at.desc()).all()
        rows = [
            {
                "id": t.id,
                "organization": t.organization.name,
                "requester": t.requester.email,
                "subject": t.subject,
                "priority": t.priority,
                "status": t.status,
                "category": t.category.name,
                "created_at": t.created_at.isoformat(),
            }
            for t in tickets
        ]
        fields = ["id", "organization", "requester", "subject", "priority", "status", "category", "created_at"]
    elif report_name == "sla":
        tickets = report_scope(db, user).order_by(Ticket.created_at.desc()).all()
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
    else:
        query = db.query(Escalation).join(Ticket)
        if user.role in {"team_lead", "support_agent"}:
            query = query.filter(Ticket.team_id == user.team_id)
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
    log_audit(db, actor=user, action="report.export", entity_type="report", entity_id=report_name, details={"count": len(rows)}, request=request)
    db.commit()
    return Response(csv_response(rows, fields), media_type="text/csv", headers={"Content-Disposition": f"attachment; filename={report_name}.csv"})
