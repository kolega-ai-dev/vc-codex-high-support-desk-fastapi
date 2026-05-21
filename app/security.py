from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from passlib.hash import pbkdf2_sha256

from app.config import settings


def hash_password(password: str) -> str:
    return pbkdf2_sha256.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    return pbkdf2_sha256.verify(password, hashed)


def session_serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(settings.secret_key, salt="support-desk-session")


def create_session_token(user_id: int) -> str:
    payload = {"uid": user_id, "nonce": secrets.token_urlsafe(12)}
    return session_serializer().dumps(payload)


def read_session_token(token: str) -> dict[str, Any] | None:
    try:
        return session_serializer().loads(token, max_age=settings.session_max_age_seconds)
    except (BadSignature, SignatureExpired):
        return None


def new_plain_token(prefix: str = "") -> str:
    raw = secrets.token_urlsafe(32)
    return f"{prefix}{raw}"


def hash_token(token: str) -> str:
    digest = hmac.new(settings.secret_key.encode(), token.encode(), hashlib.sha256).hexdigest()
    return digest


def verify_token(token: str, token_hash: str) -> bool:
    return hmac.compare_digest(hash_token(token), token_hash)


def reset_expiry(hours: int = 2) -> datetime:
    return datetime.now(timezone.utc) + timedelta(hours=hours)
