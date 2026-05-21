from __future__ import annotations

from fastapi import Cookie, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import ApiKey, STAFF_ROLES, Attachment, Ticket, User, utcnow
from app.security import hash_token, read_session_token


def is_staff(user: User) -> bool:
    return user.role in STAFF_ROLES


def is_lead_or_admin(user: User) -> bool:
    return user.role in {"team_lead", "support_admin"}


def current_user(
    request: Request,
    db: Session = Depends(get_db),
    session_cookie: str | None = Cookie(default=None, alias=settings.session_cookie),
) -> User:
    token = session_cookie
    if not token:
        auth = request.headers.get("Authorization", "")
        if auth.lower().startswith("bearer "):
            token = auth.split(" ", 1)[1]
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    payload = read_session_token(token)
    if not payload:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired session")
    user = db.get(User, int(payload["uid"]))
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account is disabled")
    return user


def require_roles(*roles: str):
    def dependency(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")
        return user

    return dependency


def api_key_auth(request: Request, db: Session = Depends(get_db)) -> ApiKey:
    supplied = request.headers.get("X-API-Key", "")
    if not supplied:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="API key required")
    key = db.query(ApiKey).filter(ApiKey.key_hash == hash_token(supplied), ApiKey.is_active.is_(True)).first()
    if not key:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key")
    key.last_used_at = utcnow()
    db.add(key)
    db.commit()
    return key


def can_access_ticket(user: User, ticket: Ticket) -> bool:
    if user.role == "support_admin":
        return True
    if user.role == "customer_user":
        return user.organization_id == ticket.organization_id
    if user.role == "support_agent":
        return user.team_id is not None and (
            ticket.team_id == user.team_id or ticket.assigned_agent_id == user.id
        )
    if user.role == "team_lead":
        return user.team_id is not None and ticket.team_id == user.team_id
    return False


def ensure_ticket_access(user: User, ticket: Ticket) -> None:
    if not can_access_ticket(user, ticket):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Ticket is outside your permitted scope")


def can_download_attachment(user: User, attachment: Attachment) -> bool:
    if not can_access_ticket(user, attachment.ticket):
        return False
    if user.role == "customer_user" and attachment.category != "customer_attachment":
        return False
    return True
