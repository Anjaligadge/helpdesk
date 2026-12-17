"""Report numbers."""
import re
from datetime import datetime, timedelta, timezone

from app.config import DEFAULT_SLA_HOURS
from app.reports import build_report

from helpers import HACKED, age_ticket, db_ticket, queue_id, submit


def report(client):
    session = client.app.state.session_factory()
    try:
        return build_report(session, DEFAULT_SLA_HOURS, datetime.now(timezone.utc))
    finally:
        session.close()


def test_empty_report_page_has_a_helpful_message(client):
    page = client.get("/reports")
    assert page.status_code == 200 and "No tickets yet" in page.text


def test_volume_by_language_and_category(client, valid):
    submit(client, valid)                                                           # English, account
    submit(client, valid, subject="Hacked", message=HACKED)                         # English, security
    submit(client, valid, subject="भुगतान", message="मेरे सब्सक्रिप्शन का पैसा दो बार कट गया है।")  # Hindi, billing
    r = report(client)
    assert r["total"] == 3 and r["by_language"]["en"] == 2 and r["by_language"]["hi"] == 1
    assert r["by_category"]["security_incident"] == 1
    assert r["matrix"][("hi", "billing")] == 1
    page = client.get("/reports").text
    assert "Volume by language and category" in page and "Hindi" in page


def test_routing_accuracy_counts_only_handled_tickets(client, valid):
    _, a = submit(client, valid)
    _, b = submit(client, valid, subject="Hacked", message=HACKED)
    _, c = submit(client, valid)                       # never touched
    client.post(f"/tickets/{a}/reply", data={"body": "Hi", "status_after": "open"})
    client.post(f"/tickets/{b}/correct", data={"language": "en", "category": "security_incident", "urgency": "urgent",
                                              "queue_id": queue_id(client, "General")})
    r = report(client)["accuracy"]
    assert r["reviewed"] == 2                          # a (replied) and b (corrected), not c
    assert r["queue"] == 50.0 and r["queue_corrections"] == 1
    assert r["fields"]["category"] == 100.0
    assert "50.0%" in client.get("/reports").text


def test_field_corrections_lower_that_fields_accuracy(client, valid):
    _, a = submit(client, valid)
    _, b = submit(client, valid)
    qid = queue_id(client, "Accounts")
    client.post(f"/tickets/{a}/correct", data={"language": "en", "category": "billing", "urgency": "low", "queue_id": qid})
    client.post(f"/tickets/{b}/status", data={"status": "open"})
    r = report(client)["accuracy"]
    assert r["reviewed"] == 2 and r["fields"]["category"] == 50.0


def test_no_handled_tickets_means_no_accuracy_number(client, valid):
    submit(client, valid)
    r = report(client)["accuracy"]
    assert r["reviewed"] == 0 and r["queue"] is None
    assert "No handled tickets yet" in client.get("/reports").text


def test_response_times_and_sla_share(client, valid):
    _, fast = submit(client, valid, subject="Hacked", message=HACKED)   # urgent, 1h target
    _, slow = submit(client, valid, subject="Hacked", message=HACKED)
    _, waiting = submit(client, valid, subject="Hacked", message=HACKED)
    for number, created_hours_ago, replied_after in [(fast, 5, 0.5), (slow, 5, 3)]:
        age_ticket(client, number, created_hours_ago)
        session, t = db_ticket(client, number)
        t.first_response_at = t.created_at + timedelta(hours=replied_after)
        session.commit()
        session.close()
    age_ticket(client, waiting, 2)
    r = report(client)
    assert r["responses"]["count"] == 2
    assert round(r["responses"]["average"] / 3600, 2) == 1.75
    assert r["sla"]["on_time_share"] == 50.0 and r["sla"]["overdue_now"] == 1
    page = client.get("/reports").text
    assert "1h 45m" in page and "Overdue right now" in page


def test_no_replies_message(client, valid):
    submit(client, valid)
    assert "No replies sent yet" in client.get("/reports").text
