from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone

from app.database import SessionLocal, init_db
from app.models import AuditLog, Notification, Ticket, User


def scan_sla_breaches() -> int:
    init_db()
    db = SessionLocal()
    try:
        now = datetime.now(timezone.utc)
        overdue = db.query(Ticket).filter(Ticket.resolution_due_at < now, Ticket.status.notin_(["resolved", "closed"])).all()
        count = 0
        for ticket in overdue:
            lead_ids = [user.id for user in db.query(User).filter(User.team_id == ticket.team_id, User.role == "team_lead", User.is_active.is_(True)).all()]
            for lead_id in lead_ids:
                db.add(
                    Notification(
                        user_id=lead_id,
                        title="SLA exception detected",
                        body=f"Ticket #{ticket.id} is overdue: {ticket.subject}",
                        link=f"/tickets/{ticket.id}",
                    )
                )
            db.add(
                AuditLog(
                    actor_id=None,
                    action="job.sla_scan",
                    entity_type="ticket",
                    entity_id=str(ticket.id),
                    details={"resolution_due_at": ticket.resolution_due_at.isoformat()},
                )
            )
            count += 1
        db.commit()
        return count
    finally:
        db.close()


def close_stale_resolved(days: int = 7) -> int:
    init_db()
    db = SessionLocal()
    try:
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        tickets = db.query(Ticket).filter(Ticket.status == "resolved", Ticket.resolved_at <= cutoff).all()
        for ticket in tickets:
            ticket.status = "closed"
            ticket.closed_at = datetime.now(timezone.utc)
            db.add(
                AuditLog(
                    actor_id=None,
                    action="job.close_stale_resolved",
                    entity_type="ticket",
                    entity_id=str(ticket.id),
                    details={"days": days},
                )
            )
        db.commit()
        return len(tickets)
    finally:
        db.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run local background-style support desk jobs.")
    parser.add_argument("job", choices=["sla-scan", "close-stale-resolved"])
    parser.add_argument("--days", type=int, default=7)
    args = parser.parse_args()
    if args.job == "sla-scan":
        print(f"SLA scan processed {scan_sla_breaches()} overdue tickets.")
    else:
        print(f"Closed {close_stale_resolved(args.days)} stale resolved tickets.")


if __name__ == "__main__":
    main()
