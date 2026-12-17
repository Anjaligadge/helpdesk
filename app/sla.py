"""SLA timers: how long a ticket may wait for its first reply.

The clock starts when the ticket is created and runs on wall-clock hours (no business-hours
calendar). It stops when an agent sends the first reply. The target comes from the ticket's
urgency, so correcting the urgency changes the due time. Tickets with no urgency use the
"medium" target.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

DUE_SOON_SHARE = 0.25   # "due soon" once a quarter of the allowed time is left


def as_utc(value: datetime) -> datetime:
    """SQLite gives back naive datetimes; everything we store is UTC."""
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


@dataclass(frozen=True)
class SlaInfo:
    state: str                 # ok | due_soon | breached | met | met_late | stopped
    due_at: datetime
    seconds_left: float | None # negative once overdue; None when the timer has stopped


def sla_info(ticket, hours_by_urgency: dict, now: datetime) -> SlaInfo:
    allowed = timedelta(hours=hours_by_urgency[ticket.urgency or "medium"])
    created = as_utc(ticket.created_at)
    due = created + allowed

    if ticket.first_response_at is not None:
        state = "met" if as_utc(ticket.first_response_at) <= due else "met_late"
        return SlaInfo(state, due, None)
    if ticket.status in ("resolved", "closed"):
        return SlaInfo("stopped", due, None)   # closed without a reply: no timer to show

    left = (due - as_utc(now)).total_seconds()
    if left < 0:
        state = "breached"
    elif left <= allowed.total_seconds() * DUE_SOON_SHARE:
        state = "due_soon"
    else:
        state = "ok"
    return SlaInfo(state, due, left)


def format_duration(seconds: float) -> str:
    """'2h 05m', '45m', '3d 4h', 'under 1m'. Always positive; the caller adds 'left' or 'overdue'."""
    if abs(seconds) < 60:
        return "under 1m"
    minutes = int(abs(seconds) // 60)
    days, minutes = divmod(minutes, 1440)
    hours, minutes = divmod(minutes, 60)
    if days:
        return f"{days}d {hours}h"
    if hours:
        return f"{hours}h {minutes:02d}m"
    return f"{minutes}m"


def sla_label(info: SlaInfo) -> str:
    """Short text for tables."""
    if info.state == "met":
        return "Replied in time"
    if info.state == "met_late":
        return "Replied late"
    if info.state == "stopped":
        return "No reply"
    text = format_duration(info.seconds_left)
    return f"{text} overdue" if info.seconds_left < 0 else f"{text} left"
