"""End-to-end behaviour through the web app."""
import re

from sqlalchemy import select

from app.models import Ticket

HACKED = "My account was hacked, I can see logins from another city. Please help immediately!"


def submit(client, valid, **changes):
    response = client.post("/tickets", data={**valid, **changes}, follow_redirects=True)
    return response, re.search(r"HD-\d{6}", response.text).group(0)


def queue_of(client, number):
    page = client.get(f"/tickets/{number}").text
    return re.search(r"<dt>Queue</dt><dd>([^<]+)</dd>", page).group(1).strip()


def test_default_queues_are_seeded(client):
    page = client.get("/queues")
    assert page.status_code == 200
    for name in ("Triage", "Billing", "Technical", "Security", "Accounts", "General"):
        assert name in page.text


def test_ticket_gets_number_and_is_routed(client, valid):
    response, number = submit(client, valid)
    assert response.status_code == 200 and number == "HD-000001"
    assert queue_of(client, number) == "Accounts"


def test_ticket_numbers_increase(client, valid):
    submit(client, valid)
    assert submit(client, valid)[1] == "HD-000002"


def test_hacked_account_is_urgent_and_goes_to_security(client, valid):
    _, number = submit(client, valid, subject="Hacked", message=HACKED)
    page = client.get(f"/tickets/{number}").text
    assert queue_of(client, number) == "Security"
    assert "<dt>Urgency</dt><dd>Urgent" in page


def test_ransomware_in_bangla_goes_to_security(client, valid):
    _, number = submit(client, valid, subject="সমস্যা", message="আমাদের সব ফাইল এনক্রিপ্ট হয়ে গেছে, র‍্যানসম নোট এসেছে।")
    assert queue_of(client, number) == "Security"


def test_unclear_ticket_goes_to_triage(client, valid):
    _, number = submit(client, valid, subject="hello", message="asdf qwer zxcv uiop hjkl")
    assert queue_of(client, number) == "Triage"


def test_invalid_form_is_rejected_with_message(client, valid):
    for field, value in [("name", ""), ("email", "not-an-email"), ("subject", ""), ("message", "short")]:
        response = client.post("/tickets", data={**valid, field: value})
        assert response.status_code == 422
        assert "Please fix the highlighted fields" in response.text
    session = client.app.state.session_factory()
    assert session.scalars(select(Ticket)).first() is None   # nothing was saved
    session.close()


def test_unknown_pages_return_404(client):
    assert client.get("/submitted/HD-000999").status_code == 404
    assert client.get("/tickets/not-a-number").status_code == 404
    assert client.get("/queues/999").status_code == 404


def test_reroute_is_saved_in_history_and_as_a_correction(client, valid):
    _, number = submit(client, valid, subject="Hacked", message=HACKED)
    security_id, general_id = None, None
    queues = client.get("/queues").text
    for qid, name in re.findall(r'href="/queues/(\d+)">\s*<span class="count">\d+</span>\s*<strong>(\w+)</strong>', queues):
        if name == "Security":
            security_id = qid
        if name == "General":
            general_id = qid
    response = client.post(f"/tickets/{number}/correct", follow_redirects=True,
                           data={"language": "en", "category": "security_incident", "urgency": "urgent", "queue_id": general_id})
    assert response.status_code == 200
    assert queue_of(client, number) == "General"
    assert "rerouted" in response.text and "Security -&gt; General by agent" in response.text
    # the ticket is now in the General queue list
    assert number in client.get(f"/queues/{general_id}").text
    assert number not in client.get(f"/queues/{security_id}").text


def test_correcting_category_reruns_the_routing_rules(client, valid):
    _, number = submit(client, valid)  # routed to Accounts
    response = client.post(f"/tickets/{number}/correct", follow_redirects=True,
                           data={"language": "en", "category": "billing", "urgency": "low", "queue_id": _queue_id(client, "Accounts")})
    assert queue_of(client, number) == "Billing"
    assert "category: account -&gt; billing" in response.text


def _queue_id(client, name):
    queues = client.get("/queues").text
    return dict((n, i) for i, n in re.findall(r'href="/queues/(\d+)">\s*<span class="count">\d+</span>\s*<strong>(\w+)</strong>', queues))[name]


def test_invalid_correction_is_rejected(client, valid):
    _, number = submit(client, valid)
    response = client.post(f"/tickets/{number}/correct",
                           data={"language": "fr", "category": "billing", "urgency": "low", "queue_id": 1})
    assert response.status_code == 422
    assert "Choose a language from the list" in response.text


def test_json_import_saves_good_items_and_reports_bad_ones(client, valid, monkeypatch):
    monkeypatch.setenv("HELPDESK_IMPORT_TOKEN", "test-token")
    payload = [valid, {**valid, "email": "bad"}, {**valid, "subject": "Hacked", "message": HACKED}]
    body = client.post("/api/import", json=payload, headers={"Authorization": "Bearer test-token"}).json()
    assert [c["number"] for c in body["created"]] == ["HD-000001", "HD-000002"]
    assert body["rejected"][0]["index"] == 1 and "email" in body["rejected"][0]["errors"]
    session = client.app.state.session_factory()
    assert len(session.scalars(select(Ticket)).all()) == 2
    session.close()


def test_json_import_rejects_wrong_shape(client, monkeypatch):
    monkeypatch.setenv("HELPDESK_IMPORT_TOKEN", "test-token")
    response = client.post("/api/import", json=[{"name": "x"}], headers={"Authorization": "Bearer test-token"})
    assert response.status_code == 422 and "not in the expected shape" in response.json()["detail"]


def test_admin_can_add_edit_and_delete_a_rule(client, valid):
    general = _queue_id(client, "General")
    added = client.post("/admin/rules", follow_redirects=True,
                        data={"name": "Hindi to General", "priority": 1, "language": "hi", "queue_id": general})
    assert "Hindi to General" in added.text
    _, number = submit(client, valid, subject="भुगतान", message="मेरे सब्सक्रिप्शन का पैसा दो बार कट गया है।")
    assert queue_of(client, number) == "General"

    rule_id = re.search(r'action="/admin/rules/(\d+)"', added.text).group(1)
    client.post(f"/admin/rules/{rule_id}", data={"name": "x", "priority": 1, "queue_id": general})  # enabled missing = off
    page = client.get("/admin/rules").text
    assert 'value="x"' in page

    assert client.post(f"/admin/rules/{rule_id}/delete", follow_redirects=True).status_code == 200


def test_invalid_rule_is_rejected(client):
    response = client.post("/admin/rules", data={"name": "", "priority": 0, "category": "nope", "queue_id": 999})
    assert response.status_code == 422
    assert "The rule was not saved" in response.text


def test_health_is_public_and_shows_no_ticket_details(anon):
    assert anon.get("/health").json() == {"status": "ok", "model_trained_on": 600}
