"""Numbers for the reports page.

Routing accuracy comes from agent corrections. A ticket nobody has looked at has not been
checked by a person, so it cannot count as correct. Only "reviewed" tickets are counted:
those with an agent reply, a status other than "new", or any correction.

  routing accuracy = reviewed tickets with no queue correction / reviewed tickets
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime
from statistics import mean, median

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import CATEGORIES, LANGUAGES, URGENCIES, Correction, Ticket
from .sla import as_utc, sla_info


def pct(part: int, whole: int) -> float | None:
    return None if whole == 0 else 100 * part / whole


def build_report(db: Session, sla_hours: dict, now: datetime) -> dict:
    tickets = db.scalars(select(Ticket)).all()
    corrections = db.scalars(select(Correction)).all()

    corrected: dict[str, set[int]] = defaultdict(set)   # field -> ticket ids corrected on that field
    for c in corrections:
        corrected[c.field].add(c.ticket_id)
    any_correction = {c.ticket_id for c in corrections}

    reviewed = [t for t in tickets if t.first_response_at or t.status != "new" or t.id in any_correction]
    accuracy = {
        "reviewed": len(reviewed),
        "queue": pct(len([t for t in reviewed if t.id not in corrected["queue"]]), len(reviewed)),
        "fields": {
            field: pct(len([t for t in reviewed if t.id not in corrected[field]]), len(reviewed))
            for field in ("language", "category", "urgency")
        },
        "queue_corrections": len(corrected["queue"]),
    }

    by_language = Counter(t.language or "unclassified" for t in tickets)
    by_category = Counter(t.category or "unclassified" for t in tickets)
    matrix = Counter((t.language or "unclassified", t.category or "unclassified") for t in tickets)

    responded = [t for t in tickets if t.first_response_at]
    durations = [(as_utc(t.first_response_at) - as_utc(t.created_at)).total_seconds() for t in responded]
    by_urgency: dict[str, list[float]] = defaultdict(list)
    for t, seconds in zip(responded, durations):
        by_urgency[t.urgency or "unclassified"].append(seconds)

    sla_counts = Counter(sla_info(t, sla_hours, now).state for t in tickets)
    answered = sla_counts["met"] + sla_counts["met_late"]

    return {
        "total": len(tickets),
        "open": len([t for t in tickets if t.status not in ("resolved", "closed")]),
        "by_status": Counter(t.status for t in tickets),
        "by_language": by_language,
        "by_category": by_category,
        "matrix": matrix,
        "language_order": [*LANGUAGES, "unclassified"],
        "category_order": [*CATEGORIES, "unclassified"],
        "accuracy": accuracy,
        "responses": {
            "count": len(responded),
            "average": mean(durations) if durations else None,
            "median": median(durations) if durations else None,
            "by_urgency": {u: (len(by_urgency[u]), mean(by_urgency[u]))
                           for u in [*URGENCIES, "unclassified"] if by_urgency[u]},
        },
        "sla": {
            "on_time_share": pct(sla_counts["met"], answered),
            "answered": answered,
            "overdue_now": sla_counts["breached"],
            "due_soon": sla_counts["due_soon"],
            "targets": sla_hours,
        },
    }
