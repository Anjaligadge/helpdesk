"""Admin-only pages: routing rules, users and system status."""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..accounts import create_user, set_password, validate_new_user
from ..models import CATEGORIES, LANGUAGES, ROLES, URGENCIES, Correction, Queue, RoutingRule, Ticket, User
from ..security import generate_password
from .deps import admin_guard, get_db, render

log = logging.getLogger("helpdesk")
router = APIRouter(prefix="/admin", dependencies=[Depends(admin_guard)])


# ----- routing rules ------------------------------------------------------------------------------

def rules_page(request, db, errors=None, status_code=200):
    rules = db.scalars(select(RoutingRule).order_by(RoutingRule.priority, RoutingRule.id)).all()
    queues = db.scalars(select(Queue).order_by(Queue.id)).all()
    return render(request, "rules.html", {
        "rules": rules, "queues": queues, "errors": errors or {},
        "threshold": request.app.state.settings.confidence_threshold,
    }, status_code=status_code)


def clean_rule(db, name, priority, category, urgency, language, queue_id):
    errors = {}
    name = name.strip()
    if not name or len(name) > 100:
        errors["name"] = "Enter a rule name of 1 to 100 characters."
    if not 1 <= priority <= 9999:
        errors["priority"] = "Priority must be between 1 and 9999."
    if category and category not in CATEGORIES:
        errors["category"] = "Choose a category from the list."
    if urgency and urgency not in URGENCIES:
        errors["urgency"] = "Choose an urgency from the list."
    if language and language not in LANGUAGES:
        errors["language"] = "Choose a language from the list."
    if db.get(Queue, queue_id) is None:
        errors["queue"] = "Choose a queue from the list."
    return errors, {"name": name, "priority": priority, "match_category": category or None,
                    "match_urgency": urgency or None, "match_language": language or None, "queue_id": queue_id}


@router.get("/rules", response_class=HTMLResponse)
def rules(request: Request, db: Session = Depends(get_db)):
    return rules_page(request, db)


@router.post("/rules", response_class=HTMLResponse)
def add_rule(
    request: Request, name: str = Form(""), priority: int = Form(100), category: str = Form(""),
    urgency: str = Form(""), language: str = Form(""), queue_id: int = Form(...),
    user: User = Depends(admin_guard), db: Session = Depends(get_db),
):
    errors, values = clean_rule(db, name, priority, category, urgency, language, queue_id)
    if errors:
        return rules_page(request, db, errors, 422)
    db.add(RoutingRule(**values))
    db.commit()
    log.info("%s added routing rule %r", user.username, values["name"])
    return RedirectResponse("/admin/rules", status_code=303)


@router.post("/rules/{rule_id}", response_class=HTMLResponse)
def update_rule(
    request: Request, rule_id: int, name: str = Form(""), priority: int = Form(100), category: str = Form(""),
    urgency: str = Form(""), language: str = Form(""), queue_id: int = Form(...), enabled: str = Form(""),
    user: User = Depends(admin_guard), db: Session = Depends(get_db),
):
    rule = db.get(RoutingRule, rule_id)
    if rule is None:
        raise HTTPException(404, "We could not find that rule.")
    errors, values = clean_rule(db, name, priority, category, urgency, language, queue_id)
    if errors:
        return rules_page(request, db, errors, 422)
    for key, value in values.items():
        setattr(rule, key, value)
    rule.enabled = bool(enabled)
    db.commit()
    log.info("%s updated routing rule %s", user.username, rule.id)
    return RedirectResponse("/admin/rules", status_code=303)


@router.post("/rules/{rule_id}/delete")
def delete_rule(rule_id: int, user: User = Depends(admin_guard), db: Session = Depends(get_db)):
    rule = db.get(RoutingRule, rule_id)
    if rule is None:
        raise HTTPException(404, "We could not find that rule.")
    db.delete(rule)
    db.commit()
    log.info("%s deleted routing rule %s", user.username, rule_id)
    return RedirectResponse("/admin/rules", status_code=303)


# ----- users --------------------------------------------------------------------------------------

def users_page(request, db, errors=None, status_code=200, values=None, notice=None):
    users = db.scalars(select(User).order_by(User.username)).all()
    return render(request, "users.html", {
        "users": users, "errors": errors or {}, "values": values or {}, "notice": notice,
    }, status_code=status_code)


@router.get("/users", response_class=HTMLResponse)
def users(request: Request, db: Session = Depends(get_db)):
    return users_page(request, db)


@router.post("/users", response_class=HTMLResponse)
def add_user(
    request: Request, username: str = Form(""), display_name: str = Form(""), role: str = Form("agent"),
    password: str = Form(""), admin: User = Depends(admin_guard), db: Session = Depends(get_db),
):
    values = {"username": username.strip().lower(), "display_name": display_name.strip(), "role": role}
    errors = validate_new_user(db, password=password, **values)
    if errors:
        return users_page(request, db, errors, 422, values)
    create_user(db, password=password, **values)
    log.info("%s created user %s (%s)", admin.username, values["username"], role)
    return RedirectResponse("/admin/users", status_code=303)


@router.post("/users/{user_id}", response_class=HTMLResponse)
def update_user(
    request: Request, user_id: int, display_name: str = Form(""), role: str = Form(...), active: str = Form(""),
    admin: User = Depends(admin_guard), db: Session = Depends(get_db),
):
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(404, "We could not find that user.")
    errors = {}
    if not 1 <= len(display_name.strip()) <= 100:
        errors["display_name"] = "Enter a name of 1 to 100 characters."
    if role not in ROLES:
        errors["role"] = "Choose agent or admin."
    wants_active = bool(active)
    if target.id == admin.id and (not wants_active or role != "admin"):
        # This also guarantees there is always at least one active admin: the one making the change.
        errors["user"] = "You cannot switch off or demote your own account. Ask another admin."
    if errors:
        return users_page(request, db, errors, 422)
    target.display_name, target.role, target.active = display_name.strip(), role, wants_active
    db.commit()
    log.info("%s updated user %s (role %s, active %s)", admin.username, target.username, role, wants_active)
    return RedirectResponse("/admin/users", status_code=303)


@router.post("/users/{user_id}/reset-password", response_class=HTMLResponse)
def reset_password(
    request: Request, user_id: int, admin: User = Depends(admin_guard), db: Session = Depends(get_db),
):
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(404, "We could not find that user.")
    new_password = generate_password()
    set_password(db, target, new_password)
    log.info("%s reset the password of %s", admin.username, target.username)
    return users_page(request, db, notice={"username": target.username, "password": new_password})


# ----- status -------------------------------------------------------------------------------------

@router.get("/status", response_class=HTMLResponse)
def status(request: Request, db: Session = Depends(get_db)):
    state = request.app.state
    settings = state.settings
    facts = {
        "tickets": db.scalar(select(func.count()).select_from(Ticket)),
        "users": db.scalar(select(func.count()).select_from(User).where(User.active)),
        "corrections": db.scalar(select(func.count()).select_from(Correction)),
        "rules": db.scalar(select(func.count()).select_from(RoutingRule).where(RoutingRule.enabled)),
        "model_trained_on": state.classifier.trained_on,
        "threshold": settings.confidence_threshold,
        "llm_enabled": settings.llm.enabled,
        "llm_endpoint": settings.llm.base_url if settings.llm.enabled else None,
        "llm_model": settings.llm.model if settings.llm.enabled else None,
        "import_enabled": bool(settings.security.import_token),
        "sla_hours": settings.sla_hours,
        "ticket_limit": f"{settings.security.ticket_limit} per {settings.security.ticket_window_seconds // 60} min",
        "timezone": settings.timezone,
    }
    return render(request, "status.html", {"facts": facts})
