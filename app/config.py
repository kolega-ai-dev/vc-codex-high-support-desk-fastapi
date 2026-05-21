from __future__ import annotations

import os
from pathlib import Path


class Settings:
    app_name = "Customer Support Desk"
    database_url = os.getenv(
        "DATABASE_URL",
        "postgresql+psycopg://supportdesk:supportdesk@localhost:5432/supportdesk",
    )
    secret_key = os.getenv("SECRET_KEY", "dev-only-change-me-support-desk")
    session_cookie = os.getenv("SESSION_COOKIE", "support_session")
    session_max_age_seconds = int(os.getenv("SESSION_MAX_AGE_SECONDS", "28800"))
    upload_dir = Path(os.getenv("UPLOAD_DIR", "uploads")).resolve()
    max_upload_bytes = int(os.getenv("MAX_UPLOAD_BYTES", str(10 * 1024 * 1024)))
    cors_origins = [
        origin.strip()
        for origin in os.getenv(
            "CORS_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173",
        ).split(",")
        if origin.strip()
    ]
    secure_cookies = os.getenv("SECURE_COOKIES", "false").lower() == "true"
    webhook_outbox = Path(os.getenv("WEBHOOK_OUTBOX", "local_webhook_outbox.log")).resolve()
    email_outbox = Path(os.getenv("EMAIL_OUTBOX", "local_email_outbox.log")).resolve()


settings = Settings()
