"""Signing in and out, and changing your own password."""
from __future__ import annotations

import logging
import secrets

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from ..accounts import authenticate, set_password
from ..models import User
from ..security import password_problem, verify_password
from .deps import agent_guard, client_ip, get_db, render

log = logging.getLogger("helpdesk")
router = APIRouter()


def safe_next(target: str) -> str:
    """Only allow a path on this site, so a crafted sign-in link cannot send people elsewhere."""
    if target.startswith("/") and not target.startswith(("//", "/\\")) and not target.startswith("/login"):
        return target
    return "/queues"


@router.get("/login", response_class=HTMLResponse)
def login_form(request: Request, next: str = "/queues"):
    if request.session.get("uid"):
        return RedirectResponse(safe_next(next), status_code=303)
    return render(request, "login.html", {"next": safe_next(next), "error": None, "username": ""})


@router.post("/login", response_class=HTMLResponse)
def login(
    request: Request, username: str = Form(""), password: str = Form(""), next: str = Form("/queues"),
    db: Session = Depends(get_db),
):
    by_user, by_ip = request.app.state.login_user_limiter, request.app.state.login_ip_limiter
    ip, name = client_ip(request), username.strip().lower()[:50]

    waits = [w for w in (by_user.retry_after(name), by_ip.retry_after(ip)) if w]
    if waits:
        log.warning("sign-in blocked for %s (user %r): too many failures", ip, name)
        minutes = max(1, round(max(waits) / 60))
        return render(request, "login.html", {
            "next": safe_next(next), "username": name,
            "error": f"Too many failed attempts. Try again in about {minutes} minute(s).",
        }, status_code=429, headers={"Retry-After": str(max(waits))})

    user = authenticate(db, name, password)
    if user is None:
        by_user.hit(name)
        by_ip.hit(ip)
        log.warning("failed sign-in for %r from %s", name, ip)
        return render(request, "login.html", {
            "next": safe_next(next), "username": name, "error": "Wrong username or password.",
        }, status_code=401)

    by_user.reset(name)
    request.session.clear()          # a fresh session on every sign-in
    request.session.update(uid=user.id, role=user.role, name=user.display_name, csrf=secrets.token_urlsafe(32))
    log.info("%s signed in (%s)", user.username, user.role)
    return RedirectResponse(safe_next(next), status_code=303)


@router.post("/logout")
def logout(request: Request, user: User = Depends(agent_guard)):
    log.info("%s signed out", user.username)
    request.session.clear()
    return RedirectResponse("/login", status_code=303)


@router.get("/account", response_class=HTMLResponse)
def account(request: Request, user: User = Depends(agent_guard)):
    return render(request, "account.html", {"account": user, "errors": {}, "done": False})


@router.post("/account/password", response_class=HTMLResponse)
def change_password(
    request: Request, current: str = Form(""), new: str = Form(""), again: str = Form(""),
    user: User = Depends(agent_guard), db: Session = Depends(get_db),
):
    errors = {}
    if not verify_password(current, user.password_hash):
        errors["current"] = "That is not your current password."
    problem = password_problem(new)
    if problem:
        errors["new"] = problem
    elif new != again:
        errors["again"] = "The two new passwords do not match."
    if errors:
        return render(request, "account.html", {"account": user, "errors": errors, "done": False}, status_code=422)
    set_password(db, user, new)
    log.info("%s changed their password", user.username)
    return render(request, "account.html", {"account": user, "errors": {}, "done": True})
