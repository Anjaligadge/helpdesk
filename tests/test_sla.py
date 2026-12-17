"""SLA timer logic. Uses plain objects, so no database is needed."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app.config import DEFAULT_SLA_HOURS
from app.sla import format_duration, sla_info, sla_label

NOW = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)


def ticket(urgency="high", age_hours=0.0, replied_after_hours=None, status="new"):
    created = NOW - timedelta(hours=age_hours)
    replied = None if replied_after_hours is None else created + timedelta(hours=replied_after_hours)
    return SimpleNamespace(urgency=urgency, created_at=created, first_response_at=replied, status=status)


def state(**kwargs):
    return sla_info(ticket(**kwargs), DEFAULT_SLA_HOURS, NOW).state


def test_targets_by_urgency():
    for urgency, hours in DEFAULT_SLA_HOURS.items():
        info = sla_info(ticket(urgency=urgency), DEFAULT_SLA_HOURS, NOW)
        assert info.due_at == NOW + timedelta(hours=hours)


def test_ok_due_soon_and_breached():
    assert state(urgency="high", age_hours=1) == "ok"          # 3h of 4h left
    assert state(urgency="high", age_hours=3.5) == "due_soon"  # 30m left, under a quarter
    assert state(urgency="high", age_hours=4.5) == "breached"


def test_exactly_at_the_due_time_is_not_yet_breached():
    assert state(urgency="high", age_hours=4) == "due_soon"


def test_reply_in_time_and_late():
    assert state(urgency="high", age_hours=10, replied_after_hours=3) == "met"
    assert state(urgency="high", age_hours=10, replied_after_hours=5) == "met_late"
    assert state(urgency="high", age_hours=10, replied_after_hours=4) == "met"   # on the deadline counts as in time


def test_timer_stops_once_replied_or_closed():
    assert sla_info(ticket(age_hours=10, replied_after_hours=1), DEFAULT_SLA_HOURS, NOW).seconds_left is None
    assert state(age_hours=10, status="resolved") == "stopped"
    assert state(age_hours=10, status="closed") == "stopped"


def test_unclassified_ticket_uses_the_medium_target():
    info = sla_info(ticket(urgency=None), DEFAULT_SLA_HOURS, NOW)
    assert info.due_at == NOW + timedelta(hours=DEFAULT_SLA_HOURS["medium"])


def test_naive_datetimes_from_sqlite_are_treated_as_utc():
    t = SimpleNamespace(urgency="low", created_at=(NOW - timedelta(hours=1)).replace(tzinfo=None),
                        first_response_at=None, status="new")
    assert sla_info(t, DEFAULT_SLA_HOURS, NOW).state == "ok"


def test_custom_targets_are_used():
    assert sla_info(ticket(urgency="low", age_hours=2), {**DEFAULT_SLA_HOURS, "low": 1}, NOW).state == "breached"


def test_format_duration():
    assert format_duration(30) == "under 1m"
    assert format_duration(45 * 60) == "45m"
    assert format_duration(2 * 3600 + 5 * 60) == "2h 05m"
    assert format_duration(3 * 86400 + 4 * 3600) == "3d 4h"
    assert format_duration(-90 * 60) == "1h 30m"


def test_labels():
    assert sla_label(sla_info(ticket(urgency="high", age_hours=1), DEFAULT_SLA_HOURS, NOW)) == "3h 00m left"
    assert sla_label(sla_info(ticket(urgency="high", age_hours=5), DEFAULT_SLA_HOURS, NOW)) == "1h 00m overdue"
    assert sla_label(sla_info(ticket(age_hours=9, replied_after_hours=1), DEFAULT_SLA_HOURS, NOW)) == "Replied in time"
