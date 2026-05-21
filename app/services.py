from __future__ import annotations

import csv
import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from io import StringIO
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException, Request, UploadFile, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.config import settings
from app.models import (
    ATTACHMENT_CATEGORIES,
    ApiKey,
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
    Ticket,
    User,
    WebhookEndpoint,
    utcnow,
)
from app.security import hash_token, new_plain_token


VALID_TRANSITIONS = {
    "new": {"open", "pending_customer", "pending_internal", "escalated", "closed"},
    "open": {"pending_customer", "pending_internal", "escalated", "resolved"},
    "pending_customer": {"open", "escalated", "resolved", "closed"},
    "pending_internal": {"open", "escalated", "resolved"},
    "escalated": {"pending_internal", "resolved"},
    "resolved": {"closed", "open"},
    "closed": {"open"},
}

ESCALATION_TRANSITIONS = {
    "requested": {"accepted", "in_review", "rejected"},
    "accepted": {"in_review", "resolved", "rejected"},
    "in_review": {"resolved", "rejected"},
    "resolved": set(),
    "rejected": set(),
}

KB_TRANSITIONS = {
    "draft": {"in_review", "archived"},
    "in_review": {"published", "draft", "archived"},
    "published": {"archived", "draft"},
    "archived": {"draft"},
}


def log_audit(
    db: Session,
    *,
    actor: User | None,
    action: str,
    entity_type: str,
    entity_id: int | str,
    details: dict | None = None,
    request: Request | None = None,
) -> None:
    ip = request.client.host if request and request.client else None
    db.add(
        AuditLog(
            actor_id=actor.id if actor else None,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id),
            details=details or {},
            ip_address=ip,
        )
    )


def add_notification(db: Session, user_id: int, title: str, body: str, link: str = "") -> None:
    db.add(Notification(user_id=user_id, title=title, body=body, link=link))


def notify_ticket_participants(db: Session, ticket: Ticket, title: str, body: str) -> None:
    recipients: set[int] = {ticket.requester_id}
    if ticket.assigned_agent_id:
        recipients.add(ticket.assigned_agent_id)
    lead_ids = [
        user.id
        for user in db.query(User).filter(User.team_id == ticket.team_id, User.role == "team_lead", User.is_active.is_(True)).all()
    ]
    recipients.update(lead_ids)
    for user_id in recipients:
        add_notification(db, user_id, title, body, f"/tickets/{ticket.id}")


def dispatch_webhooks(db: Session, event: str, payload: dict) -> None:
    hooks = db.query(WebhookEndpoint).filter(WebhookEndpoint.is_active.is_(True)).all()
    deliveries = []
    for hook in hooks:
        if event in (hook.events or []):
            deliveries.append(
                {
                    "at": utcnow().isoformat(),
                    "event": event,
                    "target": hook.url,
                    "payload": payload,
                }
            )
    if deliveries:
        settings.webhook_outbox.parent.mkdir(parents=True, exist_ok=True)
        with settings.webhook_outbox.open("a", encoding="utf-8") as handle:
            for delivery in deliveries:
                handle.write(json.dumps(delivery, default=str) + "\n")


def send_mock_email(to_email: str, subject: str, body: str) -> None:
    settings.email_outbox.parent.mkdir(parents=True, exist_ok=True)
    with settings.email_outbox.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"at": utcnow().isoformat(), "to": to_email, "subject": subject, "body": body}) + "\n")


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or uuid4().hex


def unique_slug(db: Session, title: str, current_id: int | None = None) -> str:
    base = slugify(title)
    candidate = base
    counter = 2
    while True:
        query = db.query(KnowledgeBaseArticle).filter(KnowledgeBaseArticle.slug == candidate)
        if current_id:
            query = query.filter(KnowledgeBaseArticle.id != current_id)
        if not query.first():
            return candidate
        candidate = f"{base}-{counter}"
        counter += 1


def pick_sla(db: Session, priority: str) -> SlaPolicy:
    sla = (
        db.query(SlaPolicy)
        .filter(SlaPolicy.priority == priority, SlaPolicy.is_active.is_(True))
        .order_by(SlaPolicy.id.asc())
        .first()
    )
    if not sla:
        raise HTTPException(status_code=400, detail=f"No active SLA policy for priority {priority}")
    return sla


def default_queue_for_category(db: Session, category_id: int) -> Queue:
    queue = db.query(Queue).filter(Queue.is_active.is_(True)).order_by(Queue.id.asc()).first()
    if not queue:
        raise HTTPException(status_code=400, detail="No active support queue configured")
    category = db.get(Category, category_id)
    if not category or not category.is_active:
        raise HTTPException(status_code=400, detail="Invalid category")
    return queue


def create_ticket(
    db: Session,
    *,
    organization_id: int,
    requester_id: int,
    category_id: int,
    subject: str,
    description: str,
    priority: str,
) -> Ticket:
    queue = default_queue_for_category(db, category_id)
    sla = pick_sla(db, priority)
    now = utcnow()
    ticket = Ticket(
        organization_id=organization_id,
        requester_id=requester_id,
        category_id=category_id,
        sla_policy_id=sla.id,
        queue_id=queue.id,
        team_id=queue.team_id,
        subject=subject,
        description=description,
        priority=priority,
        status="new",
        first_response_due_at=now + timedelta(minutes=sla.first_response_minutes),
        resolution_due_at=now + timedelta(minutes=sla.resolution_minutes),
    )
    db.add(ticket)
    db.flush()
    return ticket


def transition_ticket(ticket: Ticket, new_status: str, actor: User) -> None:
    if new_status == ticket.status:
        return
    if new_status not in VALID_TRANSITIONS.get(ticket.status, set()):
        raise HTTPException(status_code=400, detail=f"Cannot move ticket from {ticket.status} to {new_status}")
    if actor.role == "customer_user" and new_status not in {"open", "closed"}:
        raise HTTPException(status_code=403, detail="Customers cannot set this ticket status")
    now = utcnow()
    ticket.status = new_status
    if new_status == "resolved":
        ticket.resolved_at = now
    elif new_status == "closed":
        ticket.closed_at = now


def transition_escalation(escalation: Escalation, new_status: str) -> None:
    if new_status == escalation.status:
        return
    if new_status not in ESCALATION_TRANSITIONS.get(escalation.status, set()):
        raise HTTPException(status_code=400, detail=f"Cannot move escalation from {escalation.status} to {new_status}")
    escalation.status = new_status
    if new_status in {"resolved", "rejected"}:
        escalation.resolved_at = utcnow()


def transition_article(article: KnowledgeBaseArticle, new_status: str, reviewer_id: int | None = None) -> None:
    if new_status == article.status:
        return
    if new_status not in KB_TRANSITIONS.get(article.status, set()):
        raise HTTPException(status_code=400, detail=f"Cannot move article from {article.status} to {new_status}")
    article.status = new_status
    if new_status == "published":
        article.published_at = utcnow()
        article.reviewer_id = reviewer_id


def safe_filename(name: str) -> str:
    base = Path(name).name
    base = re.sub(r"[^A-Za-z0-9._ -]", "_", base).strip()
    return base[:180] or "attachment.bin"


async def persist_upload(db: Session, ticket: Ticket, uploader: User, upload: UploadFile, category: str) -> Attachment:
    if category not in ATTACHMENT_CATEGORIES:
        raise HTTPException(status_code=400, detail="Invalid attachment category")
    if uploader.role == "customer_user" and category != "customer_attachment":
        raise HTTPException(status_code=403, detail="Customers can only upload customer attachments")
    original = safe_filename(upload.filename or "attachment.bin")
    stored = f"{ticket.id}/{uuid4().hex}_{original}"
    destination = settings.upload_dir / stored
    destination.parent.mkdir(parents=True, exist_ok=True)
    size = 0
    digest = hashlib.sha256()
    with destination.open("wb") as handle:
        while True:
            chunk = await upload.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            if size > settings.max_upload_bytes:
                destination.unlink(missing_ok=True)
                raise HTTPException(status_code=413, detail="Attachment exceeds upload limit")
            digest.update(chunk)
            handle.write(chunk)
    attachment = Attachment(
        ticket_id=ticket.id,
        uploader_id=uploader.id,
        category=category,
        original_filename=original,
        stored_filename=stored,
        content_type=upload.content_type or "application/octet-stream",
        size_bytes=size,
        sha256=digest.hexdigest(),
    )
    db.add(attachment)
    db.flush()
    return attachment


def filter_ticket_scope(query, user: User):
    if user.role == "support_admin":
        return query
    if user.role == "customer_user":
        return query.filter(Ticket.organization_id == user.organization_id)
    if user.role in {"support_agent", "team_lead"}:
        return query.filter(Ticket.team_id == user.team_id)
    return query.filter(Ticket.id == -1)


def csv_response(rows: list[dict], fieldnames: list[str]) -> str:
    output = StringIO()
    writer = csv.DictWriter(output, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue()


def create_api_key(db: Session, name: str, creator: User) -> tuple[ApiKey, str]:
    plain = new_plain_token("sd_")
    key = ApiKey(name=name, key_hash=hash_token(plain), created_by_id=creator.id)
    db.add(key)
    db.flush()
    return key, plain


def search_articles_for_user(db: Session, user: User | None, query_text: str | None):
    query = db.query(KnowledgeBaseArticle)
    if user is None or user.role == "customer_user":
        query = query.filter(
            KnowledgeBaseArticle.status == "published",
            KnowledgeBaseArticle.visibility == "public",
        )
    if query_text:
        like = f"%{query_text}%"
        query = query.filter(
            or_(
                KnowledgeBaseArticle.title.ilike(like),
                KnowledgeBaseArticle.summary.ilike(like),
                KnowledgeBaseArticle.body.ilike(like),
            )
        )
    return query.order_by(KnowledgeBaseArticle.updated_at.desc())
