import os
import tempfile

import pytest

# Importing app.main builds a default app at import time; keep it away from the real database.
os.environ.setdefault("HELPDESK_DB", f"sqlite:///{tempfile.mkdtemp()}/import-time.db")

from fastapi.testclient import TestClient  # noqa: E402

from helpers import make_app, signed_in  # noqa: E402

VALID = {
    "name": "Anjali",
    "email": "anjali@example.com",
    "subject": "Password reset",
    "message": "I forgot my password and the reset link is not arriving.",
}


@pytest.fixture()
def app(tmp_path):
    return make_app(tmp_path)


@pytest.fixture()
def client(app):
    """Signed in as an admin, so it can use every page. Most tests use this."""
    return signed_in(app, "admin")


@pytest.fixture()
def agent_client(app):
    return signed_in(app, "agent")


@pytest.fixture()
def anon(app):
    """Not signed in, like a customer."""
    return TestClient(app)


@pytest.fixture()
def valid():
    return dict(VALID)
