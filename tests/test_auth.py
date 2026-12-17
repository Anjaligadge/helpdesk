"""Sign-in, roles, CSRF, rate limits, import token, hardening, and error pages, through the web app."""
import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import SecuritySettings
from app.models import Correction, Ticket, User

from helpers import HACKED, PASSWORDS, Browser, make_app, signed_in, submit

AGENT_PAGES = ["/queues", "/queues/1", "/reports", "/tickets/HD-000001", "/account"]
ADMIN_PAGES = ["/admin/rules", "/admin/users", "/admin/status"]


def csrf_of(client):
    return re.search(r'name="csrf_token" value="([^"]+)"', client.get("/account").text).group(1)


def login(client, username, password, **kw):
    return client.post("/login", data={"username": username, "password": password}, follow_redirects=False, **kw)


# ---------------------------------------------------------------- signing in

@pytest.mark.parametrize("path", AGENT_PAGES + ADMIN_PAGES)
def test_anonymous_visitors_are_sent_to_sign_in(anon, path):
    response = anon.get(path, follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"].startswith("/login?next=")


def test_sign_in_page_remembers_where_you_were_going(anon):
    response = anon.get("/reports", follow_redirects=True)
    assert response.status_code == 200 and 'name="next" value="/reports"' in response.text


def test_anonymous_change_is_refused_and_saves_nothing(app, anon, client, valid):
    _, number = submit(client, valid)
    response = anon.post(f"/tickets/{number}/reply", data={"body": "hi", "status_after": "open"}, follow_redirects=False)
    assert response.status_code == 303 and "/login" in response.headers["location"]
    session = app.state.session_factory()
    assert session.scalars(select(Ticket)).one().first_response_at is None
    session.close()


def test_customers_can_still_use_the_public_form(anon, valid):
    assert anon.get("/").status_code == 200
    response = anon.post("/tickets", data=valid, follow_redirects=True)
    assert response.status_code == 200 and "HD-000001" in response.text


def test_wrong_password_and_unknown_user_look_the_same(anon):
    wrong = login(anon, "admin", "not-the-password")
    unknown = login(anon, "nobody", "not-the-password")
    assert wrong.status_code == unknown.status_code == 401
    assert "Wrong username or password." in wrong.text and "Wrong username or password." in unknown.text


def test_username_is_not_case_sensitive_but_password_is(anon):
    assert login(anon, "  ADMIN ", PASSWORDS["admin"]).status_code == 303
    other = TestClient(anon.app)
    assert login(other, "admin", PASSWORDS["admin"].upper()).status_code == 401


def test_session_cookie_is_http_only_and_same_site(anon):
    cookie = login(anon, "admin", PASSWORDS["admin"]).headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie and "helpdesk_session" in cookie
    assert "secure" not in cookie     # plain http on localhost; secure_cookies turns it on


def test_secure_cookies_setting_adds_secure_flag_and_hsts(tmp_path):
    app = make_app(tmp_path, security=SecuritySettings(secure_cookies=True, ticket_limit=1000, login_limit=1000))
    client = TestClient(app, base_url="https://testserver")
    response = login(client, "admin", PASSWORDS["admin"])
    assert "secure" in response.headers["set-cookie"].lower()
    assert "strict-transport-security" in response.headers


@pytest.mark.parametrize("target", ["https://evil.example/", "//evil.example", "/\\evil.example", "javascript:alert(1)"])
def test_sign_in_cannot_be_used_to_redirect_elsewhere(anon, target):
    response = anon.post("/login", data={"username": "admin", "password": PASSWORDS["admin"], "next": target},
                         follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/queues"


def test_signed_in_users_skip_the_sign_in_page(client):
    assert client.get("/login", follow_redirects=False).status_code == 303


def test_sign_out_ends_the_session(client):
    assert client.get("/queues").status_code == 200
    assert client.post("/logout", follow_redirects=False).status_code == 303
    assert client.get("/queues", follow_redirects=False).status_code == 303


def test_sign_out_needs_the_csrf_token(client):
    assert client.post("/logout", data={"csrf_token": "forged"}).status_code == 403
    assert client.get("/queues").status_code == 200   # still signed in


def test_new_session_on_every_sign_in(app):
    one = Browser(app).sign_in("admin")
    two = Browser(app).sign_in("admin")
    assert one.csrf != two.csrf


def test_switched_off_account_stops_working_immediately(app, client, agent_client):
    assert agent_client.get("/queues").status_code == 200
    with app.state.session_factory() as db:
        agent = db.scalars(select(User).where(User.username == "agent")).one()
    client.post(f"/admin/users/{agent.id}", data={"display_name": "Agent", "role": "agent"})   # no "active" box ticked
    assert agent_client.get("/queues", follow_redirects=False).status_code == 303
    assert login(TestClient(app), "agent", PASSWORDS["agent"]).status_code == 401


# ---------------------------------------------------------------- lockout

def locked_app(tmp_path, limit=3):
    return make_app(tmp_path, security=SecuritySettings(login_limit=limit, ticket_limit=1000))


def test_username_is_locked_after_too_many_failures(tmp_path):
    client = TestClient(locked_app(tmp_path))
    assert [login(client, "agent", "wrong").status_code for _ in range(3)] == [401, 401, 401]
    blocked = login(client, "agent", "wrong")
    assert blocked.status_code == 429 and "Too many failed attempts" in blocked.text and "Retry-After" in blocked.headers
    assert login(client, "agent", PASSWORDS["agent"]).status_code == 429   # even the right password, while locked


def test_lockout_of_one_user_does_not_block_others_on_the_same_connection(tmp_path):
    client = TestClient(locked_app(tmp_path))
    for _ in range(4):
        login(client, "agent", "wrong")
    assert login(client, "admin", PASSWORDS["admin"]).status_code == 303


def test_a_successful_sign_in_clears_the_failure_count(tmp_path):
    app = locked_app(tmp_path)
    for _ in range(3):
        client = TestClient(app)
        login(client, "agent", "wrong"), login(client, "agent", "wrong")      # 2 failures
        assert login(client, "agent", PASSWORDS["agent"]).status_code == 303  # then success resets the count


def test_one_connection_trying_many_usernames_is_blocked(tmp_path):
    client = TestClient(locked_app(tmp_path, limit=3))       # connection limit is 5 x 3 = 15
    for i in range(15):
        assert login(client, f"user{i}", "wrong").status_code == 401
    assert login(client, "admin", PASSWORDS["admin"]).status_code == 429


def test_other_connections_are_not_affected(tmp_path):
    app = locked_app(tmp_path)
    attacker = TestClient(app, client=("10.0.0.1", 1))
    for _ in range(4):
        login(attacker, "admin", "wrong")
    elsewhere = TestClient(app, client=("10.0.0.2", 1))
    assert login(elsewhere, "agent", PASSWORDS["agent"]).status_code == 303


# ---------------------------------------------------------------- CSRF and roles

def test_changes_without_the_csrf_token_are_refused(app, client, valid):
    _, number = submit(client, valid)
    for token in (None, "wrong"):
        data = {"body": "hi", "status_after": "open"}
        if token:
            data["csrf_token"] = token
        raw = TestClient.post(client, f"/tickets/{number}/reply", data=data)   # bypass the helper that adds the token
        assert raw.status_code == 403 and "expired or is not valid" in raw.text
    session = app.state.session_factory()
    assert session.scalars(select(Ticket)).one().first_response_at is None
    session.close()


def test_a_token_from_another_session_is_refused(app, client, agent_client, valid):
    _, number = submit(client, valid)
    stolen = client.csrf
    raw = TestClient.post(agent_client, f"/tickets/{number}/status", data={"status": "open", "csrf_token": stolen})
    assert raw.status_code == 403


def test_pages_that_only_read_need_no_token(client):
    assert client.get("/queues").status_code == 200 and client.get("/reports").status_code == 200


@pytest.mark.parametrize("path", ADMIN_PAGES)
def test_agents_cannot_open_admin_pages(agent_client, path):
    response = agent_client.get(path)
    assert response.status_code == 403 and "Only admins" in response.text


def test_agents_cannot_change_admin_data(agent_client):
    assert agent_client.post("/admin/rules", data={"name": "x", "priority": 5, "queue_id": 1}).status_code == 403
    assert agent_client.post("/admin/users", data={"username": "sneaky", "display_name": "S", "role": "admin",
                                                    "password": "long-enough-1"}).status_code == 403
    assert agent_client.post("/admin/rules/1/delete").status_code == 403


@pytest.mark.parametrize("path", ADMIN_PAGES)
def test_admins_can_open_admin_pages(client, path):
    assert client.get(path).status_code == 200


def test_agents_can_do_everything_on_a_ticket(client, agent_client, valid):
    _, number = submit(client, valid)
    assert agent_client.post(f"/tickets/{number}/reply", data={"body": "On it", "status_after": "open"}).status_code == 200
    assert agent_client.post(f"/tickets/{number}/notes", data={"body": "note"}).status_code == 200
    assert agent_client.post(f"/tickets/{number}/status", data={"status": "resolved"}).status_code == 200


def test_navigation_shows_admin_links_only_to_admins(client, agent_client, anon):
    assert "Routing rules" in client.get("/queues").text and "Users" in client.get("/queues").text
    agent_page = agent_client.get("/queues").text
    assert "Agent queues" in agent_page and "Routing rules" not in agent_page and "/admin/users" not in agent_page
    public = anon.get("/").text
    assert "Agent sign in" in public and "Agent queues" not in public


def test_who_did_what_is_recorded_and_shown(app, agent_client, client, valid):
    _, number = submit(client, valid)
    agent_client.post(f"/tickets/{number}/reply", data={"body": "Hello", "status_after": "open"})
    agent_client.post(f"/tickets/{number}/notes", data={"body": "internal"})
    agent_client.post(f"/tickets/{number}/correct", data={"language": "en", "category": "billing", "urgency": "low", "queue_id": 2})
    page = client.get(f"/tickets/{number}").text
    assert page.count("by Agent") >= 4        # reply, note, history lines
    with app.state.session_factory() as db:
        agent = db.scalars(select(User).where(User.username == "agent")).one()
        assert all(c.user_id == agent.id for c in db.scalars(select(Correction)))


# ---------------------------------------------------------------- users and passwords

def test_admin_adds_a_user_who_can_sign_in(app, client):
    response = client.post("/admin/users", data={"username": "newagent", "display_name": "New Agent", "role": "agent",
                                                  "password": "a-good-password"}, follow_redirects=True)
    assert "newagent" in response.text
    assert login(TestClient(app), "newagent", "a-good-password").status_code == 303


@pytest.mark.parametrize("changes, field", [
    ({"username": "Bad Name"}, "username"), ({"username": "admin"}, "username"), ({"display_name": ""}, "display_name"),
    ({"role": "owner"}, "role"), ({"password": "short"}, "password"),
])
def test_bad_new_user_is_rejected(client, changes, field):
    data = {"username": "okname", "display_name": "Ok", "role": "agent", "password": "long-enough-1", **changes}
    response = client.post("/admin/users", data=data)
    assert response.status_code == 422 and 'class="error"' in response.text


def test_admin_cannot_switch_off_or_demote_themselves(app, client):
    with app.state.session_factory() as db:
        me = db.scalars(select(User).where(User.username == "admin")).one()
    for data in ({"display_name": "Admin", "role": "agent", "active": "1"}, {"display_name": "Admin", "role": "admin"}):
        response = client.post(f"/admin/users/{me.id}", data=data)
        assert response.status_code == 422 and "cannot switch off or demote your own account" in response.text
    assert client.get("/admin/users").status_code == 200


def test_admin_can_change_another_users_role(app, client):
    with app.state.session_factory() as db:
        agent = db.scalars(select(User).where(User.username == "agent")).one()
    client.post(f"/admin/users/{agent.id}", data={"display_name": "Agent", "role": "admin", "active": "1"})
    assert agent_page_ok(app)


def agent_page_ok(app):
    return signed_in(app, "agent").get("/admin/users").status_code == 200


def test_reset_password_shows_the_new_password_once(app, client):
    with app.state.session_factory() as db:
        agent = db.scalars(select(User).where(User.username == "agent")).one()
    response = client.post(f"/admin/users/{agent.id}/reset-password")
    new = re.search(r"<code>([^<]+)</code>", response.text).group(1)
    assert len(new) == 14
    assert "<code>" + new not in client.get("/admin/users").text           # gone on reload
    assert login(TestClient(app), "agent", PASSWORDS["agent"]).status_code == 401
    assert login(TestClient(app), "agent", new).status_code == 303


def test_change_own_password(app, client):
    bad = client.post("/account/password", data={"current": "wrong", "new": "brand-new-pass-1", "again": "brand-new-pass-1"})
    assert bad.status_code == 422 and "not your current password" in bad.text
    assert client.post("/account/password", data={"current": PASSWORDS["admin"], "new": "short", "again": "short"}).status_code == 422
    mismatch = client.post("/account/password", data={"current": PASSWORDS["admin"], "new": "brand-new-pass-1", "again": "other-pass-123"})
    assert mismatch.status_code == 422 and "do not match" in mismatch.text
    ok = client.post("/account/password", data={"current": PASSWORDS["admin"], "new": "brand-new-pass-1", "again": "brand-new-pass-1"})
    assert ok.status_code == 200 and "password was changed" in ok.text
    assert login(TestClient(app), "admin", PASSWORDS["admin"]).status_code == 401
    assert login(TestClient(app), "admin", "brand-new-pass-1").status_code == 303


def test_status_page_shows_settings_without_secrets(client, monkeypatch):
    monkeypatch.setenv("HELPDESK_IMPORT_TOKEN", "super-secret-token")
    page = client.get("/admin/status").text
    assert "Classifier trained on" in page and "On (needs the import token)" in page
    assert "super-secret-token" not in page


# ---------------------------------------------------------------- public form rate limit

def limited_app(tmp_path, limit=3):
    return make_app(tmp_path, security=SecuritySettings(ticket_limit=limit, login_limit=1000))


def test_public_form_is_rate_limited_per_connection(tmp_path, valid):
    app = limited_app(tmp_path)
    visitor = TestClient(app)
    codes = [visitor.post("/tickets", data=valid, follow_redirects=False).status_code for _ in range(5)]
    assert codes == [303, 303, 303, 429, 429]
    blocked = visitor.post("/tickets", data=valid)
    assert "Retry-After" in blocked.headers and int(blocked.headers["Retry-After"]) > 0
    assert "Too many tickets" in blocked.text and "wait about" in blocked.text
    with app.state.session_factory() as db:
        assert len(db.scalars(select(Ticket)).all()) == 3     # the refused ones were not saved


def test_rate_limit_is_per_connection_not_global(tmp_path, valid):
    app = limited_app(tmp_path, 1)
    first = TestClient(app, client=("10.0.0.1", 1))
    second = TestClient(app, client=("10.0.0.2", 1))
    assert first.post("/tickets", data=valid, follow_redirects=False).status_code == 303
    assert first.post("/tickets", data=valid, follow_redirects=False).status_code == 429
    assert second.post("/tickets", data=valid, follow_redirects=False).status_code == 303


def test_invalid_submissions_count_towards_the_limit(tmp_path):
    visitor = TestClient(limited_app(tmp_path, 2))
    assert [visitor.post("/tickets", data={}).status_code for _ in range(3)] == [422, 422, 429]


# ---------------------------------------------------------------- JSON import token

def import_call(client, payload, token="tok-123", **kw):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return client.post("/api/import", json=payload, headers=headers, **kw)


def test_import_is_off_until_a_token_is_set(anon, valid, monkeypatch):
    monkeypatch.delenv("HELPDESK_IMPORT_TOKEN", raising=False)
    response = import_call(anon, [valid])
    assert response.status_code == 503 and "HELPDESK_IMPORT_TOKEN" in response.json()["detail"]


@pytest.mark.parametrize("token", [None, "wrong", "tok-12", "tok-1234"])
def test_import_needs_the_exact_token(anon, valid, monkeypatch, token):
    monkeypatch.setenv("HELPDESK_IMPORT_TOKEN", "tok-123")
    response = import_call(anon, [valid], token)
    assert response.status_code == 401 and response.headers["www-authenticate"] == "Bearer"


def test_signing_in_does_not_replace_the_import_token(client, valid, monkeypatch):
    monkeypatch.setenv("HELPDESK_IMPORT_TOKEN", "tok-123")
    assert import_call(client, [valid], token=None).status_code == 401


def test_import_with_the_token_works_for_anonymous_machines(anon, valid, monkeypatch):
    monkeypatch.setenv("HELPDESK_IMPORT_TOKEN", "tok-123")
    body = import_call(anon, [valid, {**valid, "subject": ""}]).json()
    assert len(body["created"]) == 1 and body["rejected"][0]["index"] == 1


def test_import_size_limits(anon, valid, monkeypatch):
    monkeypatch.setenv("HELPDESK_IMPORT_TOKEN", "tok-123")
    assert import_call(anon, [valid] * 501).status_code == 413
    assert import_call(anon, [{**valid, "message": "x" * 20001}]).status_code == 422


def test_api_errors_are_json_not_html(anon):
    response = anon.get("/api/nothing-here")
    assert response.status_code == 404 and response.json() == {"detail": "Not Found"}


# ---------------------------------------------------------------- hardening

def test_security_headers_are_on_every_kind_of_response(anon, client):
    for response in (anon.get("/"), anon.get("/nope"), client.get("/queues")):
        h = response.headers
        assert "script-src 'self'" in h["content-security-policy"] and "frame-ancestors 'none'" in h["content-security-policy"]
        assert h["x-content-type-options"] == "nosniff" and h["x-frame-options"] == "DENY"
        assert h["referrer-policy"] == "same-origin"


def test_agent_pages_are_not_cached(client):
    assert client.get("/queues").headers["cache-control"] == "no-store"


def test_pages_load_no_inline_scripts_or_styles(client):
    for path in ("/queues", "/admin/rules", "/admin/users", "/reports", "/"):
        html = client.get(path).text
        assert "<script>" not in html and "onsubmit=" not in html and "onclick=" not in html and "style=\"" not in html


def test_api_docs_are_not_exposed(anon):
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert anon.get(path).status_code == 404


def test_oversized_request_is_refused(anon):
    response = anon.post("/tickets", content=b"x" * 1_000_001, headers={"content-type": "application/x-www-form-urlencoded"})
    assert response.status_code == 413


def test_customer_text_is_escaped_everywhere_it_appears(client, valid):
    attack = "<script>alert('x')</script>"
    _, number = submit(client, valid, name=f"Eve {attack}", subject=f"Help {attack}", message=f"{attack} my account is hacked")
    client.post(f"/tickets/{number}/notes", data={"body": f"note {attack}"})
    client.post(f"/tickets/{number}/reply", data={"body": f"reply {attack}", "status_after": "open"})
    for path in (f"/tickets/{number}", "/queues/4?show=all", "/queues/1?show=all", "/queues/5?show=all", f"/submitted/{number}"):
        html = client.get(path).text
        assert "<script>alert" not in html, path
    assert "&lt;script&gt;alert(&#39;x&#39;)&lt;/script&gt;" in client.get(f"/tickets/{number}").text


def test_control_characters_are_removed_from_input(app, client, valid):
    _, number = submit(client, valid, message="Hello\x00 there\x07, my pass\x1bword reset fails")
    with app.state.session_factory() as db:
        text = db.scalars(select(Ticket)).one().messages[0].body
    assert text == "Hello there, my password reset fails"


def test_field_length_limits(client, valid):
    for field, size in (("name", 101), ("subject", 151), ("message", 5001)):
        response = client.post("/tickets", data={**valid, field: "x" * size})
        assert response.status_code == 422 and "or fewer" in response.text, field
    assert client.post("/tickets", data={**valid, "email": "a" * 250 + "@example.com"}).status_code == 422


def test_multiline_message_keeps_its_line_breaks(app, client, valid):
    submit(client, valid, message="Line one of my problem\nLine two with more detail")
    with app.state.session_factory() as db:
        assert "\n" in db.scalars(select(Ticket)).one().messages[0].body


# ---------------------------------------------------------------- error pages

def test_missing_pages_show_a_friendly_page(anon, client):
    page = anon.get("/definitely-not-here")
    assert page.status_code == 404 and "Page not found" in page.text and "Back to the home page" in page.text
    assert "Traceback" not in page.text
    assert client.get("/tickets/HD-999999").status_code == 404
    assert "We could not find that ticket" in client.get("/tickets/HD-999999").text


def test_bad_values_in_the_address_show_a_friendly_page(client):
    page = client.get("/queues/not-a-number")
    assert page.status_code == 422 and "That request was not valid" in page.text


def test_unexpected_errors_show_a_plain_page_and_are_logged(app, monkeypatch, caplog):
    def boom(*args, **kwargs):
        raise RuntimeError("database exploded")
    monkeypatch.setattr("app.web.agent.build_report", boom)
    client = Browser(app, raise_server_exceptions=False).sign_in("admin")
    page = client.get("/reports")
    assert page.status_code == 500 and "Something went wrong" in page.text
    assert "database exploded" not in page.text and "RuntimeError" not in page.text
    assert "database exploded" in caplog.text


def test_wrong_method_shows_a_friendly_page(client):
    page = client.get("/tickets")
    assert page.status_code == 405 and "Not allowed" in page.text


def test_sign_in_is_logged_without_the_password(anon, caplog):
    import logging
    with caplog.at_level(logging.INFO, logger="helpdesk"):
        login(anon, "admin", "super-wrong-password-xyz")
        login(anon, "admin", PASSWORDS["admin"])
    assert "failed sign-in for 'admin'" in caplog.text and "admin signed in" in caplog.text
    assert "super-wrong-password-xyz" not in caplog.text and PASSWORDS["admin"] not in caplog.text
