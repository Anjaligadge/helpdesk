"""Things the route modules share: database session, who is signed in, CSRF, rendering."""
from __future__ import annotations

import hmac
import re
from typing import Iterator

from fastapi import Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from ..models import Ticket, User

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


class LoginRequired(Exception):
    """Raised for a page that needs a signed-in user. main.py turns it into a redirect to /login."""


def get_db(request: Request) -> Iterator[Session]:
    with request.app.state.session_factory() as db:
        yield db


def client_ip(request: Request) -> str:
    # Behind a reverse proxy this is the proxy's address, so the limit would be shared by everyone.
    return request.client.host if request.client else "unknown"


def render(request: Request, name: str, context: dict | None = None, status_code: int = 200,
           headers: dict | None = None) -> HTMLResponse:
    return request.app.state.templates.TemplateResponse(
        request, name, context or {}, status_code=status_code, headers=headers)


def current_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    """The signed-in user, looked up in the database on every request so a disabled account stops working at once."""
    uid = request.session.get("uid")
    user = db.get(User, uid) if uid else None
    if user is None or not user.active:
        request.session.clear()
        return None
    return user


async def agent_guard(request: Request, user: User | None = Depends(current_user)) -> User:
    """For every agent page: must be signed in, and every change must carry the CSRF token."""
    if user is None:
        raise LoginRequired()
    if request.method not in SAFE_METHODS:
        form = await request.form()
        sent, expected = str(form.get("csrf_token", "")), request.session.get("csrf", "")
        if not expected or not hmac.compare_digest(sent, expected):
            raise HTTPException(403, "This form has expired or is not valid. Reload the page and try again.")
    request.state.user = user
    return user


def admin_guard(user: User = Depends(agent_guard)) -> User:
    if user.role != "admin":
        raise HTTPException(403, "Only admins can open this page.")
    return user


def find_ticket(db: Session, number: str) -> Ticket:
    match = re.fullmatch(r"HD-(\d{6})", number)
    ticket = db.get(Ticket, int(match.group(1))) if match else None
    if ticket is None:
        raise HTTPException(404, "We could not find that ticket.")
    return ticket
