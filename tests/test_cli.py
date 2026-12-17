"""The command line: setup, demo data and password reset. Each test uses its own database."""
import re
from datetime import timezone

import pytest
from sqlalchemy import func, select

from app import cli
from app.accounts import authenticate
from app.db import make_engine, make_session_factory
from app.models import AuditLog, Correction, Message, Ticket, User


@pytest.fixture()
def db_path(tmp_path, monkeypatch):
    path = tmp_path / "cli.db"
    monkeypatch.setenv("HELPDESK_DB", f"sqlite:///{path}")
    monkeypatch.chdir(tmp_path)   # so a stray settings.toml in the current folder is not picked up
    return path


def sessions(path):
    return make_session_factory(make_engine(f"sqlite:///{path}"))


def passwords_in(output):
    return dict(re.findall(r"username: (\w+)\s+password: (\S+)", output))


def count(db, model):
    return db.scalar(select(func.count()).select_from(model))


def test_setup_creates_admin_and_prints_password_once(db_path, capsys):
    assert cli.main(["setup"]) == 0
    logins = passwords_in(capsys.readouterr().out)
    assert list(logins) == ["admin"]
    with sessions(db_path)() as db:
        assert authenticate(db, "admin", logins["admin"]) is not None
        assert count(db, Ticket) == 0   # no demo data unless asked


def test_password_is_not_stored_in_plain_text(db_path, capsys):
    cli.main(["setup"])
    password = passwords_in(capsys.readouterr().out)["admin"]
    with sessions(db_path)() as db:
        stored = db.scalars(select(User.password_hash)).all()
    assert all(password not in value for value in stored)
    assert stored[0].startswith("scrypt$")


def test_setup_twice_keeps_the_same_admin(db_path, capsys):
    cli.main(["setup"])
    first = passwords_in(capsys.readouterr().out)["admin"]
    assert cli.main(["setup"]) == 0
    second_output = capsys.readouterr().out
    assert passwords_in(second_output) == {}                    # nothing new to show
    assert "Users already exist" in second_output
    with sessions(db_path)() as db:
        assert count(db, User) == 1
        assert authenticate(db, "admin", first) is not None


def test_demo_setup_loads_users_and_tickets(db_path, capsys):
    assert cli.main(["setup", "--demo"]) == 0
    logins = passwords_in(capsys.readouterr().out)
    assert set(logins) == {"admin", "agent1", "agent2"}
    assert len(set(logins.values())) == 3                       # every account has its own password
    with sessions(db_path)() as db:
        assert count(db, Ticket) == 60
        assert count(db, User) == 3
        assert count(db, Correction) > 0                        # agents fixed some routing, so the report has data
        assert db.scalar(select(func.count()).select_from(Message).where(Message.kind == "agent")) > 0
        assert db.scalar(select(func.count()).select_from(Message).where(Message.kind == "note")) > 0


def test_demo_setup_twice_does_not_duplicate(db_path, capsys):
    cli.main(["setup", "--demo"])
    capsys.readouterr()
    cli.main(["setup", "--demo"])
    output = capsys.readouterr().out
    assert "already has tickets" in output
    with sessions(db_path)() as db:
        assert count(db, Ticket) == 60
        assert count(db, User) == 3


def test_demo_history_is_in_time_order(db_path, capsys):
    """Every ticket's history must read forwards: created, then corrected, then replied."""
    cli.main(["setup", "--demo"])
    with sessions(db_path)() as db:
        for ticket in db.scalars(select(Ticket)):
            stamps = [e.created_at.replace(tzinfo=e.created_at.tzinfo or timezone.utc)
                      for e in db.scalars(select(AuditLog).where(AuditLog.ticket_id == ticket.id).order_by(AuditLog.id))]
            assert stamps == sorted(stamps), ticket.number
            if ticket.first_response_at:
                assert ticket.first_response_at.replace(tzinfo=timezone.utc) >= ticket.created_at.replace(tzinfo=timezone.utc)


def test_reset_password(db_path, capsys):
    cli.main(["setup"])
    old = passwords_in(capsys.readouterr().out)["admin"]
    assert cli.main(["reset-password", "Admin"]) == 0         # the name is not case sensitive
    new = re.search(r"New password for Admin: (\S+)", capsys.readouterr().out).group(1)
    assert new != old
    with sessions(db_path)() as db:
        assert authenticate(db, "admin", new) is not None
        assert authenticate(db, "admin", old) is None


def test_reset_password_for_unknown_user(db_path, capsys):
    cli.main(["setup"])
    capsys.readouterr()
    assert cli.main(["reset-password", "nobody"]) == 1
    assert "no user called" in capsys.readouterr().err


def test_no_command_is_an_error():
    with pytest.raises(SystemExit):
        cli.main([])
