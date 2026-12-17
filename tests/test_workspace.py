"""Agent workspace through the web app: status, notes, replies, drafts, queue filter, SLA badge."""
import re

import httpx

from app.config import LlmSettings

from helpers import HACKED, age_ticket, db_ticket, make_app, queue_id, signed_in, submit

HINDI = {"subject": "भुगतान", "message": "मेरे सब्सक्रिप्शन का पैसा दो बार कट गया है।"}


def history(client, number):
    return client.get(f"/tickets/{number}").text


# ---- status ----

def test_status_change_is_saved_and_logged(client, valid):
    _, n = submit(client, valid)
    client.post(f"/tickets/{n}/status", data={"status": "open"})
    page = history(client, n)
    assert "status changed" in page and "new -&gt; open" in page
    session, t = db_ticket(client, n)
    assert t.status == "open" and t.resolved_at is None
    session.close()


def test_resolving_sets_resolved_at_and_reopening_clears_it(client, valid):
    _, n = submit(client, valid)
    client.post(f"/tickets/{n}/status", data={"status": "resolved"})
    session, t = db_ticket(client, n)
    assert t.resolved_at is not None
    session.close()
    client.post(f"/tickets/{n}/status", data={"status": "open"})
    session, t = db_ticket(client, n)
    assert t.resolved_at is None
    session.close()


def test_same_status_is_not_logged_twice(client, valid):
    _, n = submit(client, valid)
    client.post(f"/tickets/{n}/status", data={"status": "new"})
    assert "status changed" not in history(client, n)


def test_invalid_status_is_rejected(client, valid):
    _, n = submit(client, valid)
    response = client.post(f"/tickets/{n}/status", data={"status": "banana"})
    assert response.status_code == 422 and "Choose a status from the list" in response.text


# ---- notes ----

def test_internal_note_is_shown_as_internal(client, valid):
    _, n = submit(client, valid)
    client.post(f"/tickets/{n}/notes", data={"body": "Customer is a VIP, call first."})
    page = history(client, n)
    assert "Customer is a VIP, call first." in page and "Internal note" in page and "note added" in page


def test_empty_or_huge_note_is_rejected(client, valid):
    _, n = submit(client, valid)
    for body in ("   ", "x" * 5001):
        response = client.post(f"/tickets/{n}/notes", data={"body": body})
        assert response.status_code == 422 and "Write a note of 1 to 5000 characters" in response.text


# ---- replies ----

def test_first_reply_stops_the_sla_timer_and_sets_status(client, valid):
    _, n = submit(client, valid)
    response = client.post(f"/tickets/{n}/reply", data={"body": "We are on it.", "status_after": "pending"}, follow_redirects=True)
    assert "We are on it." in response.text and "Support reply" in response.text
    assert "Replied in time" in response.text and "reply sent" in response.text
    session, t = db_ticket(client, n)
    assert t.first_response_at is not None and t.status == "pending"
    session.close()


def test_second_reply_keeps_the_first_response_time(client, valid):
    _, n = submit(client, valid)
    client.post(f"/tickets/{n}/reply", data={"body": "First", "status_after": "open"})
    session, t = db_ticket(client, n)
    first = t.first_response_at
    session.close()
    client.post(f"/tickets/{n}/reply", data={"body": "Second", "status_after": "resolved"})
    session, t = db_ticket(client, n)
    assert t.first_response_at == first and t.status == "resolved" and t.resolved_at is not None
    session.close()


def test_invalid_reply_is_rejected_and_nothing_is_saved(client, valid):
    _, n = submit(client, valid)
    response = client.post(f"/tickets/{n}/reply", data={"body": "  ", "status_after": "pending"})
    assert response.status_code == 422 and "Write a reply of 1 to 5000 characters" in response.text
    response = client.post(f"/tickets/{n}/reply", data={"body": "Hi", "status_after": "new"})
    assert response.status_code == 422 and "Choose a status from the list" in response.text
    session, t = db_ticket(client, n)
    assert t.first_response_at is None
    session.close()


def test_reply_after_late_response_is_reported_as_late(client, valid):
    _, n = submit(client, valid, subject="Hacked", message=HACKED)   # urgent: 1 hour
    age_ticket(client, n, hours=3)
    assert "overdue" in history(client, n)
    response = client.post(f"/tickets/{n}/reply", data={"body": "Sorry for the wait.", "status_after": "open"}, follow_redirects=True)
    assert "Replied late" in response.text


# ---- drafts ----

def test_template_draft_is_in_the_customers_script(client, valid):
    _, n = submit(client, valid, **HINDI)
    page = client.post(f"/tickets/{n}/draft").text
    assert "नमस्ते Anjali" in page and n in page
    assert "template" in page and "Edit it before sending" in page


def test_draft_is_not_sent_until_the_agent_sends_it(client, valid):
    _, n = submit(client, valid, **HINDI)
    client.post(f"/tickets/{n}/draft")
    session, t = db_ticket(client, n)
    assert t.first_response_at is None and len(t.messages) == 1
    session.close()


def test_model_draft_is_marked_and_logged(tmp_path, valid):
    app = make_app(tmp_path, "m.db", llm=LlmSettings(enabled=True, base_url="http://model.test/v1"))
    app.state.llm_transport = httpx.MockTransport(lambda r: httpx.Response(200, json={"choices": [{"message": {"content": "Hello Anjali, ticket HD-000001 received. Support Team"}}]}))
    client = signed_in(app)
    valid["message"] = "My refund has not arrived yet, please check this."
    _, n = submit(client, valid)
    page = client.post(f"/tickets/{n}/draft").text
    assert "Draft written by the language model" in page and "Hello Anjali, ticket HD-000001 received." in page
    sent = client.post(f"/tickets/{n}/reply", data={"body": "Edited text", "status_after": "pending", "draft_source": "model"}, follow_redirects=True)
    assert "draft from the language model" in sent.text


def test_model_failure_shows_a_template_and_the_reason(tmp_path, valid):
    app = make_app(tmp_path, "f.db", llm=LlmSettings(enabled=True, base_url="http://model.test/v1"))
    app.state.llm_transport = httpx.MockTransport(lambda r: httpx.Response(503))
    client = signed_in(app)
    _, n = submit(client, valid)
    page = client.post(f"/tickets/{n}/draft").text
    assert "returned an error (503)" in page and "template was used instead" in page and "Hello Anjali" in page


# ---- queue views ----

def test_resolved_tickets_are_hidden_unless_asked_for(client, valid):
    _, n = submit(client, valid)
    qid = queue_id(client, "Accounts")
    client.post(f"/tickets/{n}/status", data={"status": "resolved"})
    assert n not in client.get(f"/queues/{qid}").text
    assert n in client.get(f"/queues/{qid}?show=all").text


def test_queue_shows_sla_and_overdue_count(client, valid):
    _, n = submit(client, valid, subject="Hacked", message=HACKED)
    age_ticket(client, n, hours=2)
    assert "overdue" in client.get(f"/queues/{queue_id(client, 'Security')}").text
    assert "1 overdue" in client.get("/queues").text
