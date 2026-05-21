from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import api_key_auth
from app.models import ApiKey, Organization, Ticket, User
from app.schemas import IntegrationStatusUpdate, IntegrationTicketCreate
from app.security import hash_password, new_plain_token
from app.services import create_ticket, dispatch_webhooks, log_audit, send_mock_email, transition_ticket

router = APIRouter(prefix="/api/integrations", tags=["integrations"])


@router.post("/tickets", status_code=201)
def create_ticket_from_api(
    payload: IntegrationTicketCreate,
    request: Request,
    db: Session = Depends(get_db),
    key: ApiKey = Depends(api_key_auth),
) -> dict:
    org = db.query(Organization).filter(Organization.external_ref == payload.organization_external_ref).first()
    if not org or not org.is_active:
        raise HTTPException(status_code=404, detail="Organization not found")
    requester = db.query(User).filter(User.email == payload.requester_email.lower()).first()
    if not requester:
        temp_password = new_plain_token("Temp1!")
        requester = User(
            organization_id=org.id,
            email=payload.requester_email.lower(),
            full_name=payload.requester_name.strip(),
            role="customer_user",
            hashed_password=hash_password(temp_password),
        )
        db.add(requester)
        db.flush()
        send_mock_email(requester.email, "Customer Support Desk integration account", f"Temporary local password: {temp_password}")
    if requester.organization_id != org.id:
        raise HTTPException(status_code=400, detail="Requester belongs to a different organization")
    ticket = create_ticket(
        db,
        organization_id=org.id,
        requester_id=requester.id,
        category_id=payload.category_id,
        subject=payload.subject.strip(),
        description=payload.description.strip(),
        priority=payload.priority,
    )
    log_audit(
        db,
        actor=key.created_by,
        action="integration.ticket_create",
        entity_type="ticket",
        entity_id=ticket.id,
        details={"api_key_id": key.id},
        request=request,
    )
    dispatch_webhooks(db, "ticket.created", {"id": ticket.id, "status": ticket.status, "subject": ticket.subject})
    db.commit()
    return {"id": ticket.id, "status": ticket.status, "subject": ticket.subject}


@router.patch("/tickets/{ticket_id}/status")
def update_ticket_status_from_api(
    ticket_id: int,
    payload: IntegrationStatusUpdate,
    request: Request,
    db: Session = Depends(get_db),
    key: ApiKey = Depends(api_key_auth),
) -> dict:
    ticket = db.get(Ticket, ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found")
    transition_ticket(ticket, payload.status, key.created_by)
    log_audit(
        db,
        actor=key.created_by,
        action="integration.ticket_status_update",
        entity_type="ticket",
        entity_id=ticket.id,
        details={"api_key_id": key.id, "status": payload.status},
        request=request,
    )
    dispatch_webhooks(db, "ticket.updated", {"id": ticket.id, "status": ticket.status, "subject": ticket.subject})
    db.commit()
    return {"id": ticket.id, "status": ticket.status}
