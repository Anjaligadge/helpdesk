"""Jinja setup: filters, helpers and the values every page can use."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import Request
from fastapi.templating import Jinja2Templates

from ..config import Settings
from ..models import CATEGORIES, LANGUAGES, ROLES, STATUSES, URGENCIES
from ..service import REPLY_STATUSES
from ..sla import format_duration, sla_info, sla_label

TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates"

LABELS = {
    "en": "English", "hi": "Hindi", "bn": "Bangla",
    "billing": "Billing", "technical": "Technical", "security_incident": "Security incident",
    "account": "Account", "other": "Other",
    "low": "Low", "medium": "Medium", "high": "High", "urgent": "Urgent",
    "new": "New", "open": "Open", "pending": "Pending", "resolved": "Resolved", "closed": "Closed",
    "latin": "Latin", "devanagari": "Devanagari", "bengali": "Bengali",
    "unclassified": "Not classified", "agent": "Agent", "admin": "Admin",
}


def page_context(request: Request) -> dict:
    """Added to every page. The nav bar uses the signed session; real permission checks use the database."""
    session = request.scope.get("session") or {}   # empty if an error happened before sessions loaded
    user = {"name": session.get("name"), "role": session.get("role")} if session.get("uid") else None
    return {"user": user, "csrf_token": session.get("csrf", "")}


def build_templates(settings: Settings) -> Jinja2Templates:
    templates = Jinja2Templates(directory=TEMPLATE_DIR, context_processors=[page_context])
    tz = ZoneInfo(settings.timezone)

    def local_time(value: datetime | None) -> str:
        if value is None:
            return ""
        if value.tzinfo is None:  # SQLite returns naive datetimes; we store UTC
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(tz).strftime("%d %b %Y %H:%M")

    def sla_of(ticket) -> dict:
        info = sla_info(ticket, settings.sla_hours, datetime.now(timezone.utc))
        return {"state": info.state, "label": sla_label(info), "due": local_time(info.due_at)}

    env = templates.env
    env.filters["local_time"] = local_time
    env.filters["label"] = lambda v: LABELS.get(v, v) if v else "Not classified"
    env.filters["duration"] = lambda seconds: "-" if seconds is None else format_duration(seconds)
    env.globals.update(
        CATEGORIES=CATEGORIES, LANGUAGES=LANGUAGES, URGENCIES=URGENCIES, STATUSES=STATUSES, ROLES=ROLES,
        REPLY_STATUSES=REPLY_STATUSES, LABELS=LABELS, sla_of=sla_of,
    )
    return templates
