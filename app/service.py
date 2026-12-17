"""Ticket creation and agent corrections. Used by the web form, the JSON import and the ticket page."""
from __future__ import annotations

import logging
import re
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from .classify import Classifier, Result
from .models import (
    CATEGORIES, LANGUAGES, STATUSES, URGENCIES, AuditLog, Correction, Message, Queue, Ticket, utcnow,
)
from .routing import choose_queue

log = logging.getLogger("helpdesk")

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
# Control characters (NUL, bell, escape ...) have no place in a support message. Newline and tab are kept.
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def clean_text(text: str) -> str:
    """Remove control characters and surrounding blanks from anything a person typed."""
    return _CONTROL_CHARS.sub("", text).strip()


def validate_ticket_fields(name: str, email: str, subject: str, message: str) -> dict[str, str]:
    errors: dict[str, str] = {}
    if not name:
        errors["name"] = "Please enter your name."
    elif len(name) > 100:
        errors["name"] = "Name must be 100 characters or fewer."
    if not EMAIL_RE.match(email) or len(email) > 254:
        errors["email"] = "Please enter a valid email address."
    if not subject:
        errors["subject"] = "Please enter a subject."
    elif len(subject) > 150:
        errors["subject"] = "Subject must be 150 characters or fewer."
    if len(message) < 10:
        errors["message"] = "Please describe the problem in at least 10 characters."
    elif len(message) > 5000:
        errors["message"] = "Message must be 5000 characters or fewer."
    return errors


def create_ticket(
    db: Session, classifier: Classifier, threshold: float, *, name: str, email: str,
    subject: str, message: str, source: str,
) -> Ticket:
    """Classify, route and save one ticket. Fields must already be validated."""
    result = classifier.classify(f"{subject}\n{message}")
    queue, reason = choose_queue(db, result, threshold)

    ticket = Ticket(
        customer_name=name, customer_email=email, subject=subject, source=source,
        language=result.language, script=result.script, category=result.category, urgency=result.urgency,
        language_conf=result.language_conf, category_conf=result.category_conf, urgency_conf=result.urgency_conf,
        queue_id=queue.id,
    )
    ticket.messages.append(Message(kind="customer", body=message))
    db.add(ticket)
    db.flush()
    db.add(AuditLog(ticket_id=ticket.id, action="created", detail=f"{source}; routed to {queue.name} by {reason}"))
    db.commit()
    log.info("ticket %s created in %s (%s, %s, %s, conf %.2f)", ticket.number, queue.name,
             result.language, result.category, result.urgency, result.min_conf)
    return ticket


def validate_correction(db: Session, language: str, category: str, urgency: str, queue_id: int) -> dict[str, str]:
    errors: dict[str, str] = {}
    if language not in LANGUAGES:
        errors["language"] = "Choose a language from the list."
    if category not in CATEGORIES:
        errors["category"] = "Choose a category from the list."
    if urgency not in URGENCIES:
        errors["urgency"] = "Choose an urgency from the list."
    if db.get(Queue, queue_id) is None:
        errors["queue"] = "Choose a queue from the list."
    return errors


def apply_correction(
    db: Session, threshold: float, ticket: Ticket, *, language: str, category: str,
    urgency: str, queue_id: int, user_id: int | None = None, at: datetime | None = None,
) -> list[str]:
    """Save an agent's corrections and return a plain-English list of what changed.

    Each changed field becomes a ``Correction`` row (this feeds the routing accuracy report) and an
    audit entry. If the agent changed language, category or urgency but left the queue alone, the
    routing rules are run again so the ticket follows the corrected values.
    """
    changed: list[str] = []
    when = at or utcnow()   # ``at`` is only for loading demo data with past dates
    new_values = {"language": language, "category": category, "urgency": urgency}
    for field, new in new_values.items():
        old = getattr(ticket, field)
        if old != new:
            db.add(Correction(ticket_id=ticket.id, field=field, old_value=old, new_value=new, user_id=user_id, created_at=when))
            db.add(AuditLog(ticket_id=ticket.id, user_id=user_id, action="corrected",
                            detail=f"{field}: {old} -> {new}", created_at=when))
            setattr(ticket, field, new)
            # A human has now confirmed this value.
            setattr(ticket, f"{field}_conf", 1.0)
            changed.append(f"{field} {old or 'none'} to {new}")

    old_queue = db.get(Queue, ticket.queue_id)
    if queue_id != ticket.queue_id:
        new_queue = db.get(Queue, queue_id)
        db.add(Correction(ticket_id=ticket.id, field="queue", old_value=old_queue.name, new_value=new_queue.name,
                          user_id=user_id, created_at=when))
        db.add(AuditLog(ticket_id=ticket.id, user_id=user_id, action="rerouted",
                        detail=f"{old_queue.name} -> {new_queue.name} by agent", created_at=when))
        ticket.queue_id = queue_id
        changed.append(f"queue {old_queue.name} to {new_queue.name}")
    elif changed:
        verified = Result(ticket.language, ticket.script, 1.0, ticket.category, 1.0, ticket.urgency, 1.0)
        new_queue, reason = choose_queue(db, verified, threshold)
        if new_queue.id != ticket.queue_id:
            db.add(AuditLog(ticket_id=ticket.id, user_id=user_id, action="rerouted",
                            detail=f"{old_queue.name} -> {new_queue.name} by {reason} after correction", created_at=when))
            ticket.queue_id = new_queue.id
            changed.append(f"queue {old_queue.name} to {new_queue.name} (by rules)")
    db.commit()
    return changed


# ----- agent workspace: status, notes, replies ---------------------------------------------------

REPLY_STATUSES = ("open", "pending", "resolved", "closed")   # what a ticket can become when a reply is sent


def validate_text(body: str, label: str) -> str | None:
    if not 1 <= len(body) <= 5000:
        return f"Write a {label} of 1 to 5000 characters."
    return None


def change_status(db: Session, ticket: Ticket, new_status: str, user_id: int | None = None,
                  at: datetime | None = None) -> bool:
    """Set the status, keep resolved_at in step, and log it. Returns False if nothing changed.

    ``at`` is only for loading demo data with past dates; normal use leaves it out (now).
    """
    if new_status not in STATUSES:
        raise ValueError(f"unknown status {new_status!r}")
    old = ticket.status
    if old == new_status:
        return False
    when = at or utcnow()
    ticket.status = new_status
    if new_status in ("resolved", "closed"):
        ticket.resolved_at = ticket.resolved_at or when
    else:
        ticket.resolved_at = None   # reopened
    db.add(AuditLog(ticket_id=ticket.id, user_id=user_id, action="status_changed",
                    detail=f"{old} -> {new_status}", created_at=when))
    return True


def add_note(db: Session, ticket: Ticket, body: str, user_id: int | None = None,
             at: datetime | None = None) -> None:
    """Internal note: stored in the thread but never part of anything sent to the customer."""
    when = at or utcnow()
    db.add(Message(ticket_id=ticket.id, kind="note", author_id=user_id, body=body, created_at=when))
    db.add(AuditLog(ticket_id=ticket.id, user_id=user_id, action="note_added", detail="", created_at=when))
    db.commit()


def send_reply(
    db: Session, ticket: Ticket, body: str, status_after: str, draft_source: str = "none",
    user_id: int | None = None, at: datetime | None = None,
) -> None:
    """Save an agent reply in the thread. The first reply stops the SLA timer.

    Real email delivery is out of scope: sending means the reply is recorded in the thread.
    """
    now = at or utcnow()
    db.add(Message(ticket_id=ticket.id, kind="agent", author_id=user_id, body=body, created_at=now))
    if ticket.first_response_at is None:
        ticket.first_response_at = now
    detail = {"model": "draft from the language model", "template": "draft from a template"}.get(draft_source, "written by the agent")
    db.add(AuditLog(ticket_id=ticket.id, user_id=user_id, action="reply_sent", detail=detail, created_at=now))
    change_status(db, ticket, status_after, user_id, at=now)
    db.commit()
    log.info("reply sent on %s (%s), status now %s", ticket.number, draft_source, ticket.status)
