"""Pages for signed-in agents (and admins): queues, tickets, reports."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..drafts import make_draft
from ..models import STATUSES, AuditLog, Queue, Ticket, User
from ..reports import build_report
from ..service import (
    REPLY_STATUSES, add_note, clean_text, apply_correction, change_status, send_reply,
    validate_correction, validate_text,
)
from ..sla import sla_info
from .deps import agent_guard, find_ticket, get_db, render

router = APIRouter(dependencies=[Depends(agent_guard)])

URGENCY_RANK = {"urgent": 0, "high": 1, "medium": 2, "low": 3, None: 4}
CLOSED = ("resolved", "closed")


def _now() -> datetime:
    return datetime.now(timezone.utc)


@router.get("/queues", response_class=HTMLResponse)
def queue_list(request: Request, db: Session = Depends(get_db)):
    sla_hours = request.app.state.settings.sla_hours
    counts = dict(db.execute(
        select(Ticket.queue_id, func.count()).where(Ticket.status.not_in(CLOSED)).group_by(Ticket.queue_id)
    ).all())
    overdue: dict[int, int] = {}
    for t in db.scalars(select(Ticket).where(Ticket.status.not_in(CLOSED))):
        if sla_info(t, sla_hours, _now()).state == "breached":
            overdue[t.queue_id] = overdue.get(t.queue_id, 0) + 1
    queues = db.scalars(select(Queue).order_by(Queue.id)).all()
    return render(request, "queues.html", {"queues": queues, "counts": counts, "overdue": overdue})


@router.get("/queues/{queue_id}", response_class=HTMLResponse)
def queue_detail(request: Request, queue_id: int, show: str = "active", db: Session = Depends(get_db)):
    queue = db.get(Queue, queue_id)
    if queue is None:
        raise HTTPException(404, "We could not find that queue.")
    query = select(Ticket).where(Ticket.queue_id == queue_id)
    if show != "all":
        show = "active"
        query = query.where(Ticket.status.not_in(CLOSED))
    tickets = db.scalars(query).all()
    tickets.sort(key=lambda t: (URGENCY_RANK[t.urgency], t.created_at))
    return render(request, "queue.html", {"queue": queue, "tickets": tickets, "show": show})


def ticket_page(request, db, ticket, errors=None, status_code=200, draft=None, reply_text="", note_text=""):
    history = db.scalars(select(AuditLog).where(AuditLog.ticket_id == ticket.id).order_by(AuditLog.id)).all()
    queues = db.scalars(select(Queue).order_by(Queue.id)).all()
    return render(request, "ticket.html", {
        "ticket": ticket, "history": history, "queues": queues, "errors": errors or {}, "draft": draft,
        "reply_text": reply_text, "note_text": note_text,
        "llm_enabled": request.app.state.settings.llm.enabled,
    }, status_code=status_code)


@router.get("/tickets/{number}", response_class=HTMLResponse)
def ticket_detail(request: Request, number: str, db: Session = Depends(get_db)):
    return ticket_page(request, db, find_ticket(db, number))


@router.post("/tickets/{number}/correct", response_class=HTMLResponse)
def correct_ticket(
    request: Request, number: str, language: str = Form(...), category: str = Form(...),
    urgency: str = Form(...), queue_id: int = Form(...),
    user: User = Depends(agent_guard), db: Session = Depends(get_db),
):
    ticket = find_ticket(db, number)
    errors = validate_correction(db, language, category, urgency, queue_id)
    if errors:
        return ticket_page(request, db, ticket, errors, 422)
    apply_correction(db, request.app.state.settings.confidence_threshold, ticket, language=language,
                     category=category, urgency=urgency, queue_id=queue_id, user_id=user.id)
    return RedirectResponse(f"/tickets/{ticket.number}", status_code=303)


@router.post("/tickets/{number}/status", response_class=HTMLResponse)
def set_ticket_status(
    request: Request, number: str, status: str = Form(...),
    user: User = Depends(agent_guard), db: Session = Depends(get_db),
):
    ticket = find_ticket(db, number)
    if status not in STATUSES:
        return ticket_page(request, db, ticket, {"status": "Choose a status from the list."}, 422)
    if change_status(db, ticket, status, user.id):
        db.commit()
    return RedirectResponse(f"/tickets/{ticket.number}", status_code=303)


@router.post("/tickets/{number}/notes", response_class=HTMLResponse)
def add_ticket_note(
    request: Request, number: str, body: str = Form(""),
    user: User = Depends(agent_guard), db: Session = Depends(get_db),
):
    ticket = find_ticket(db, number)
    body = clean_text(body)
    problem = validate_text(body, "note")
    if problem:
        return ticket_page(request, db, ticket, {"note": problem}, 422, note_text=body)
    add_note(db, ticket, body, user.id)
    return RedirectResponse(f"/tickets/{ticket.number}", status_code=303)


@router.post("/tickets/{number}/draft", response_class=HTMLResponse)
def draft_reply(request: Request, number: str, db: Session = Depends(get_db)):
    state = request.app.state
    ticket = find_ticket(db, number)
    customer_messages = [m for m in ticket.messages if m.kind == "customer"]
    latest = customer_messages[-1].body if customer_messages else ticket.subject
    draft = make_draft(ticket, latest, state.settings.llm, state.llm_transport)
    return ticket_page(request, db, ticket, draft=draft, reply_text=draft.text)


@router.post("/tickets/{number}/reply", response_class=HTMLResponse)
def reply_to_ticket(
    request: Request, number: str, body: str = Form(""), status_after: str = Form("pending"),
    draft_source: str = Form("none"), user: User = Depends(agent_guard), db: Session = Depends(get_db),
):
    ticket = find_ticket(db, number)
    body = clean_text(body)
    errors = {}
    problem = validate_text(body, "reply")
    if problem:
        errors["reply"] = problem
    if status_after not in REPLY_STATUSES:
        errors["status_after"] = "Choose a status from the list."
    if errors:
        return ticket_page(request, db, ticket, errors, 422, reply_text=body)
    send_reply(db, ticket, body, status_after, draft_source, user.id)
    return RedirectResponse(f"/tickets/{ticket.number}", status_code=303)


@router.get("/reports", response_class=HTMLResponse)
def reports(request: Request, db: Session = Depends(get_db)):
    return render(request, "reports.html", {"r": build_report(db, request.app.state.settings.sla_hours, _now())})
