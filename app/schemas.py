from __future__ import annotations

import re
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models import ATTACHMENT_CATEGORIES, ESCALATION_STATUSES, KB_STATUSES, PRIORITIES, ROLES, TICKET_STATUSES


EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def clean_email(value: str) -> str:
    email = value.strip().lower()
    if not EMAIL_RE.match(email):
        raise ValueError("Invalid email address")
    return email


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str
    role: str
    is_active: bool
    organization_id: int | None = None
    team_id: int | None = None


class LoginIn(BaseModel):
    email: str
    password: str = Field(min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def valid_email(cls, value: str) -> str:
        return clean_email(value)


class RegisterIn(BaseModel):
    organization_name: str = Field(min_length=2, max_length=160)
    organization_domain: str = Field(min_length=3, max_length=160)
    full_name: str = Field(min_length=2, max_length=160)
    email: str
    password: str = Field(min_length=10, max_length=128)

    @field_validator("email")
    @classmethod
    def valid_register_email(cls, value: str) -> str:
        return clean_email(value)


class ProfileUpdate(BaseModel):
    full_name: str = Field(min_length=2, max_length=160)
    password: str | None = Field(default=None, min_length=10, max_length=128)


class PasswordResetRequest(BaseModel):
    email: str

    @field_validator("email")
    @classmethod
    def valid_reset_email(cls, value: str) -> str:
        return clean_email(value)


class PasswordResetConfirm(BaseModel):
    token: str = Field(min_length=16, max_length=160)
    password: str = Field(min_length=10, max_length=128)


class IdName(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str


class OrganizationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    domain: str
    plan: str
    billing_contact_email: str
    external_ref: str
    is_active: bool


class CategoryOut(IdName):
    description: str = ""
    is_active: bool = True


class TeamOut(IdName):
    description: str = ""
    is_active: bool = True


class QueueOut(IdName):
    team_id: int
    description: str = ""
    is_active: bool = True


class SlaPolicyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    priority: str
    first_response_minutes: int
    resolution_minutes: int
    is_active: bool


class TicketCreate(BaseModel):
    subject: str = Field(min_length=5, max_length=200)
    description: str = Field(min_length=10, max_length=5000)
    category_id: int
    priority: str = "normal"
    organization_id: int | None = None
    requester_id: int | None = None

    @field_validator("priority")
    @classmethod
    def priority_allowed(cls, value: str) -> str:
        if value not in PRIORITIES:
            raise ValueError("Invalid priority")
        return value


class TicketUpdate(BaseModel):
    subject: str | None = Field(default=None, min_length=5, max_length=200)
    description: str | None = Field(default=None, min_length=10, max_length=5000)
    category_id: int | None = None
    priority: str | None = None
    status: str | None = None
    assigned_agent_id: int | None = None
    queue_id: int | None = None

    @field_validator("priority")
    @classmethod
    def update_priority_allowed(cls, value: str | None) -> str | None:
        if value is not None and value not in PRIORITIES:
            raise ValueError("Invalid priority")
        return value

    @field_validator("status")
    @classmethod
    def status_allowed(cls, value: str | None) -> str | None:
        if value is not None and value not in TICKET_STATUSES:
            raise ValueError("Invalid status")
        return value


class ReplyCreate(BaseModel):
    body: str = Field(min_length=1, max_length=5000)


class InternalNoteCreate(BaseModel):
    body: str = Field(min_length=1, max_length=5000)


class ReplyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    body: str
    created_at: datetime
    author: UserOut


class InternalNoteOut(ReplyOut):
    pass


class AttachmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    ticket_id: int
    category: str
    original_filename: str
    content_type: str
    size_bytes: int
    created_at: datetime
    uploader: UserOut

    @field_validator("category")
    @classmethod
    def category_allowed(cls, value: str) -> str:
        if value not in ATTACHMENT_CATEGORIES:
            raise ValueError("Invalid category")
        return value


class EscalationCreate(BaseModel):
    reason: str = Field(min_length=10, max_length=4000)
    owner_id: int | None = None


class EscalationUpdate(BaseModel):
    status: str | None = None
    owner_id: int | None = None
    resolution: str | None = Field(default=None, max_length=4000)
    assigned_agent_id: int | None = None
    priority: str | None = None

    @field_validator("status")
    @classmethod
    def escalation_status_allowed(cls, value: str | None) -> str | None:
        if value is not None and value not in ESCALATION_STATUSES:
            raise ValueError("Invalid escalation status")
        return value


class EscalationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    ticket_id: int
    reason: str
    status: str
    resolution: str | None
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None
    requested_by: UserOut
    owner: UserOut | None


class TicketOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    organization_id: int
    requester_id: int
    category_id: int
    queue_id: int
    team_id: int
    assigned_agent_id: int | None
    subject: str
    description: str
    priority: str
    status: str
    first_response_due_at: datetime
    resolution_due_at: datetime
    first_response_at: datetime | None
    resolved_at: datetime | None
    closed_at: datetime | None
    created_at: datetime
    updated_at: datetime
    organization: OrganizationOut
    requester: UserOut
    assigned_agent: UserOut | None
    category: CategoryOut
    queue: QueueOut
    team: TeamOut
    replies: list[ReplyOut] = []
    attachments: list[AttachmentOut] = []
    escalations: list[EscalationOut] = []
    internal_notes: list[InternalNoteOut] = []


class TicketListOut(BaseModel):
    tickets: list[TicketOut]


class ArticleCreate(BaseModel):
    title: str = Field(min_length=5, max_length=200)
    summary: str = Field(min_length=10, max_length=500)
    body: str = Field(min_length=20, max_length=20000)
    visibility: str = Field(default="public", pattern="^(public|staff_only)$")


class ArticleUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=5, max_length=200)
    summary: str | None = Field(default=None, min_length=10, max_length=500)
    body: str | None = Field(default=None, min_length=20, max_length=20000)
    visibility: str | None = Field(default=None, pattern="^(public|staff_only)$")
    status: str | None = None

    @field_validator("status")
    @classmethod
    def kb_status_allowed(cls, value: str | None) -> str | None:
        if value is not None and value not in KB_STATUSES:
            raise ValueError("Invalid article status")
        return value


class ArticleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    slug: str
    summary: str
    body: str
    status: str
    visibility: str
    author_id: int
    reviewer_id: int | None
    published_at: datetime | None
    created_at: datetime
    updated_at: datetime


class UserCreateAdmin(BaseModel):
    email: str
    full_name: str = Field(min_length=2, max_length=160)
    role: str
    password: str = Field(min_length=10, max_length=128)
    organization_id: int | None = None
    team_id: int | None = None

    @field_validator("role")
    @classmethod
    def role_allowed(cls, value: str) -> str:
        if value not in ROLES:
            raise ValueError("Invalid role")
        return value

    @field_validator("email")
    @classmethod
    def valid_admin_email(cls, value: str) -> str:
        return clean_email(value)


class UserUpdateAdmin(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=160)
    role: str | None = None
    is_active: bool | None = None
    organization_id: int | None = None
    team_id: int | None = None

    @field_validator("role")
    @classmethod
    def update_role_allowed(cls, value: str | None) -> str | None:
        if value is not None and value not in ROLES:
            raise ValueError("Invalid role")
        return value


class ApiKeyCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)


class ApiKeyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    is_active: bool
    last_used_at: datetime | None
    created_at: datetime


class ApiKeyCreated(ApiKeyOut):
    key: str


class WebhookCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    url: str = Field(min_length=8, max_length=500)
    events: list[str] = Field(default_factory=lambda: ["ticket.created", "ticket.updated"])


class WebhookOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    url: str
    events: list[str]
    is_active: bool
    created_at: datetime


class IntegrationTicketCreate(BaseModel):
    organization_external_ref: str
    requester_email: str
    requester_name: str = Field(min_length=2, max_length=160)
    subject: str = Field(min_length=5, max_length=200)
    description: str = Field(min_length=10, max_length=5000)
    category_id: int
    priority: str = "normal"

    @field_validator("requester_email")
    @classmethod
    def valid_requester_email(cls, value: str) -> str:
        return clean_email(value)

    @field_validator("priority")
    @classmethod
    def valid_integration_priority(cls, value: str) -> str:
        if value not in PRIORITIES:
            raise ValueError("Invalid priority")
        return value


class IntegrationStatusUpdate(BaseModel):
    status: str

    @field_validator("status")
    @classmethod
    def integration_status_allowed(cls, value: str) -> str:
        if value not in TICKET_STATUSES:
            raise ValueError("Invalid status")
        return value


class AuditOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    actor_id: int | None
    action: str
    entity_type: str
    entity_id: str
    details: dict
    ip_address: str | None
    created_at: datetime


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    body: str
    link: str
    is_read: bool
    created_at: datetime
