"""Pages anyone can open: the ticket form, the confirmation page, JSON import and health."""
from __future__ import annotations

import hmac
import logging

from fastapi import APIRouter, Depends, Form, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Ticket
from ..service import clean_text, create_ticket, validate_ticket_fields
from .deps import client_ip, find_ticket, get_db, render

log = logging.getLogger("helpdesk")
router = APIRouter()

MAX_IMPORT_ITEMS = 500


class ImportItem(BaseModel):
    # Generous limits here only stop huge payloads. The real field rules (and their messages) are in
    # service.validate_ticket_fields.
    name: str = Field(max_length=500)
    email: str = Field(max_length=500)
    subject: str = Field(max_length=1000)
    message: str = Field(max_length=20000)


@router.get("/", response_class=HTMLResponse)
def ticket_form(request: Request):
    return render(request, "form.html", {"errors": {}, "values": {}})


@router.post("/tickets", response_class=HTMLResponse)
def submit_ticket(
    request: Request, name: str = Form(""), email: str = Form(""),
    subject: str = Form(""), message: str = Form(""), db: Session = Depends(get_db),
):
    state = request.app.state
    ip = client_ip(request)
    wait = state.ticket_limiter.attempt(ip)
    if wait is not None:
        log.warning("ticket form rate limit hit by %s", ip)
        minutes = max(1, round(wait / 60))
        return render(request, "error.html", {
            "title": "Too many tickets",
            "message": f"Several tickets were sent from your connection in a short time. Please wait about {minutes} minute(s) and try again.",
        }, status_code=429, headers={"Retry-After": str(wait)})

    values = {"name": clean_text(name), "email": clean_text(email), "subject": clean_text(subject), "message": clean_text(message)}
    errors = validate_ticket_fields(**values)
    if errors:
        return render(request, "form.html", {"errors": errors, "values": values}, status_code=422)
    ticket = create_ticket(db, state.classifier, state.settings.confidence_threshold, source="web", **values)
    return RedirectResponse(f"/submitted/{ticket.number}", status_code=303)


@router.get("/submitted/{number}", response_class=HTMLResponse)
def submitted(request: Request, number: str, db: Session = Depends(get_db)):
    return render(request, "submitted.html", {"ticket": find_ticket(db, number)})


@router.post("/api/import")
def import_tickets(
    items: list[ImportItem], request: Request, db: Session = Depends(get_db),
    authorization: str | None = Header(None),
):
    """Email-style JSON import: a list of {name, email, subject, message}.

    Needs ``Authorization: Bearer <token>``, where the token is in the environment variable named by
    ``security.import_token_env``. Bad items are reported and good ones are saved.
    """
    state = request.app.state
    token = state.settings.security.import_token
    if not token:
        raise HTTPException(503, f"Import is switched off. Set the {state.settings.security.import_token_env} "
                                 "environment variable and restart the helpdesk.")
    provided = authorization[7:] if authorization and authorization.lower().startswith("bearer ") else ""
    if not hmac.compare_digest(provided.encode(), token.encode()):
        return JSONResponse({"detail": "Missing or wrong import token."}, status_code=401,
                            headers={"WWW-Authenticate": "Bearer"})
    if len(items) > MAX_IMPORT_ITEMS:
        raise HTTPException(413, f"Import at most {MAX_IMPORT_ITEMS} tickets per request.")

    created, rejected = [], []
    for index, item in enumerate(items):
        values = {"name": clean_text(item.name), "email": clean_text(item.email),
                  "subject": clean_text(item.subject), "message": clean_text(item.message)}
        errors = validate_ticket_fields(**values)
        if errors:
            rejected.append({"index": index, "errors": errors})
            continue
        ticket = create_ticket(db, state.classifier, state.settings.confidence_threshold, source="import", **values)
        created.append({"index": index, "number": ticket.number})
    log.info("import: %d created, %d rejected", len(created), len(rejected))
    return {"created": created, "rejected": rejected}


@router.get("/health")
def health(request: Request, db: Session = Depends(get_db)):
    """Small status for monitoring. Safe to leave public: no ticket details."""
    db.scalar(select(func.count()).select_from(Ticket))   # fails (and returns 500) if the database is unreachable
    return {"status": "ok", "model_trained_on": request.app.state.classifier.trained_on}
