from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.deps import current_user
from app.models import Organization, User
from app.schemas import LoginIn, PasswordResetConfirm, PasswordResetRequest, ProfileUpdate, RegisterIn, UserOut
from app.security import create_session_token, hash_password, hash_token, new_plain_token, reset_expiry, verify_password, verify_token
from app.services import log_audit, send_mock_email

router = APIRouter(prefix="/api/auth", tags=["auth"])


def set_session_cookie(response: Response, user_id: int) -> None:
    response.set_cookie(
        settings.session_cookie,
        create_session_token(user_id),
        max_age=settings.session_max_age_seconds,
        httponly=True,
        secure=settings.secure_cookies,
        samesite="lax",
        path="/",
    )


@router.post("/login", response_model=UserOut)
def login(payload: LoginIn, response: Response, request: Request, db: Session = Depends(get_db)) -> User:
    user = db.query(User).filter(User.email == payload.email.lower()).first()
    if not user or not user.is_active or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    set_session_cookie(response, user.id)
    log_audit(db, actor=user, action="auth.login", entity_type="user", entity_id=user.id, request=request)
    db.commit()
    return user


@router.post("/logout")
def logout(response: Response, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    log_audit(db, actor=user, action="auth.logout", entity_type="user", entity_id=user.id)
    db.commit()
    response.delete_cookie(settings.session_cookie, path="/")
    return {"ok": True}


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(current_user)) -> User:
    return user


@router.post("/register", response_model=UserOut, status_code=201)
def register(payload: RegisterIn, response: Response, request: Request, db: Session = Depends(get_db)) -> User:
    domain = payload.organization_domain.lower().strip()
    email = payload.email.lower()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=409, detail="Email is already registered")
    if db.query(Organization).filter(Organization.domain == domain).first():
        raise HTTPException(status_code=409, detail="Organization already exists; ask an admin for an invite")
    org = Organization(
        name=payload.organization_name.strip(),
        domain=domain,
        billing_contact_email=email,
        external_ref=f"ORG-{new_plain_token()[:10]}",
    )
    db.add(org)
    db.flush()
    user = User(
        organization_id=org.id,
        email=email,
        full_name=payload.full_name.strip(),
        hashed_password=hash_password(payload.password),
        role="customer_user",
    )
    db.add(user)
    db.flush()
    log_audit(db, actor=user, action="auth.register", entity_type="organization", entity_id=org.id, request=request)
    db.commit()
    set_session_cookie(response, user.id)
    return user


@router.patch("/profile", response_model=UserOut)
def update_profile(payload: ProfileUpdate, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)) -> User:
    user.full_name = payload.full_name.strip()
    if payload.password:
        user.hashed_password = hash_password(payload.password)
    db.add(user)
    log_audit(db, actor=user, action="user.profile_update", entity_type="user", entity_id=user.id, request=request)
    db.commit()
    db.refresh(user)
    return user


@router.post("/password-reset/request")
def request_reset(payload: PasswordResetRequest, db: Session = Depends(get_db)) -> dict:
    user = db.query(User).filter(User.email == payload.email.lower()).first()
    if user and user.is_active:
        token = new_plain_token("reset_")
        user.password_reset_token_hash = hash_token(token)
        user.password_reset_expires_at = reset_expiry()
        db.add(user)
        send_mock_email(
            user.email,
            "Customer Support Desk password reset",
            f"Use this local development reset token: {token}",
        )
        db.commit()
    return {"message": "If that account exists, a reset token was written to the local email outbox."}


@router.post("/password-reset/confirm")
def confirm_reset(payload: PasswordResetConfirm, db: Session = Depends(get_db)) -> dict:
    candidates = db.query(User).filter(User.password_reset_token_hash.isnot(None)).all()
    now = datetime.now(timezone.utc)
    for user in candidates:
        expires_at = user.password_reset_expires_at
        if expires_at and expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at and expires_at >= now and verify_token(payload.token, user.password_reset_token_hash or ""):
            user.hashed_password = hash_password(payload.password)
            user.password_reset_token_hash = None
            user.password_reset_expires_at = None
            db.add(user)
            log_audit(db, actor=user, action="auth.password_reset", entity_type="user", entity_id=user.id)
            db.commit()
            return {"ok": True}
    raise HTTPException(status_code=400, detail="Invalid or expired reset token")
