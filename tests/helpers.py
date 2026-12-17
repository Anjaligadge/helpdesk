"""Small helpers shared by the workflow tests."""
import re
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.accounts import create_user
from app.config import SecuritySettings, Settings
from app.main import create_app
from app.models import Ticket

PASSWORDS = {"admin": "admin-password-1", "agent": "agent-password-1"}

HACKED = "My account was hacked, I can see logins from another city. Please help immediately!"


def submit(client, valid, **changes):
    response = client.post("/tickets", data={**valid, **changes}, follow_redirects=True)
    return response, re.search(r"HD-\d{6}", response.text).group(0)


def queue_id(client, name):
    page = client.get("/queues").text
    found = re.findall(r'href="/queues/(\d+)">\s*<span class="count">\d+</span>\s*<strong>(\w+)</strong>', page)
    return dict((n, i) for i, n in found)[name]


def db_ticket(client, number):
    """Open a session on the app's database and return (session, ticket). Caller closes the session."""
    session = client.app.state.session_factory()
    ticket = session.scalars(select(Ticket).where(Ticket.id == int(number[3:]))).one()
    return session, ticket


def age_ticket(client, number, hours):
    """Pretend the ticket was created `hours` ago."""
    session, ticket = db_ticket(client, number)
    ticket.created_at = datetime.now(timezone.utc) - timedelta(hours=hours)
    session.commit()
    session.close()


def make_app(tmp_path, name="test.db", **overrides):
    """A fresh app on its own database. Rate limits are high unless a test sets its own security settings."""
    security = overrides.pop("security", SecuritySettings(ticket_limit=1000, login_limit=1000))
    settings = Settings(db_url=f"sqlite:///{tmp_path / name}", security=security, **overrides)
    app = create_app(settings=settings)
    with app.state.session_factory() as db:
        for username in ("admin", "agent"):
            create_user(db, username, username.title(), username, PASSWORDS[username])
    return app


class Browser(TestClient):
    """A test client that remembers its CSRF token and adds it to every form it posts, like a real page does."""

    csrf = None

    def sign_in(self, username):
        response = self.post("/login", data={"username": username, "password": PASSWORDS[username]},
                             follow_redirects=False)
        assert response.status_code == 303, response.text
        self.csrf = re.search(r'name="csrf_token" value="([^"]+)"', self.get("/account").text).group(1)
        return self

    def post(self, url, data=None, **kwargs):
        is_form = "json" not in kwargs and "content" not in kwargs
        if self.csrf and is_form and (data is None or isinstance(data, dict)) and "csrf_token" not in (data or {}):
            data = {**(data or {}), "csrf_token": self.csrf}
        return super().post(url, data=data, **kwargs)


def signed_in(app, username="admin", client_address=("testclient", 50000)):
    return Browser(app, client=client_address).sign_in(username)
