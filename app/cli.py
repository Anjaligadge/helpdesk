"""Command line tool.

    python -m app.cli setup [--demo]      create the database, train the classifier, create the first admin
    python -m app.cli serve               start the helpdesk
    python -m app.cli reset-password NAME make a new random password for a user
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from sqlalchemy import func, select

from .accounts import create_user, set_password
from .classify import get_classifier
from .config import load_settings
from .db import Base, make_engine, make_session_factory
from .models import Ticket, User
from .security import generate_password
from .seed import seed


def _open_database():
    settings = load_settings()
    if settings.db_url.startswith("sqlite:///"):
        Path(settings.db_url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    engine = make_engine(settings.db_url)
    Base.metadata.create_all(engine)
    return settings, make_session_factory(engine)


def setup(demo: bool) -> int:
    from .demo import create_demo_users, load_demo_tickets

    settings, session_factory = _open_database()
    print("Setting up the database and queues ...")
    with session_factory() as db:
        seed(db)
    print("Training the classifier on the sample tickets (a few seconds) ...")
    classifier = get_classifier()

    logins: dict[str, str] = {}
    with session_factory() as db:
        if db.scalar(select(func.count()).select_from(User)) == 0:
            password = generate_password()
            create_user(db, "admin", "Administrator", "admin", password)
            logins["admin"] = password
        else:
            print("Users already exist, so no new admin was created.")
        if demo:
            logins.update(create_demo_users(db))
            print("Loading demo tickets and simulated agent activity ...")
            handled = load_demo_tickets(db, classifier, settings)
            print(f"  {handled} demo tickets were handled by the demo agents." if handled
                  else "  The database already has tickets, so no demo tickets were added.")

    print()
    if logins:
        print("Sign-in details (shown once, write them down):")
        for username, password in logins.items():
            print(f"  username: {username:<8} password: {password}")
        print("Change a password after signing in under 'My account', or run: python -m app.cli reset-password NAME")
    print()
    print("Done. Start the helpdesk with:  python run.py")
    return 0


def serve(host: str, port: int) -> int:
    import uvicorn
    print(f"Helpdesk is starting on http://{host}:{port}  (press Ctrl+C to stop)")
    uvicorn.run("app.main:app", host=host, port=port, log_level="info")
    return 0


def reset_password(username: str) -> int:
    _, session_factory = _open_database()
    with session_factory() as db:
        user = db.scalars(select(User).where(User.username == username.strip().lower())).first()
        if user is None:
            print(f"There is no user called {username!r}.", file=sys.stderr)
            return 1
        password = generate_password()
        set_password(db, user, password)
    print(f"New password for {username}: {password}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="Helpdesk command line tool")
    commands = parser.add_subparsers(dest="command", required=True)

    p = commands.add_parser("setup", help="create the database, train the classifier, create the first admin")
    p.add_argument("--demo", action="store_true", help="also add demo agents and 60 demo tickets")

    p = commands.add_parser("serve", help="start the helpdesk")
    p.add_argument("--host", default="127.0.0.1", help="use 0.0.0.0 to allow other computers (default 127.0.0.1)")
    p.add_argument("--port", type=int, default=8000)

    p = commands.add_parser("reset-password", help="make a new random password for a user")
    p.add_argument("username")

    args = parser.parse_args(argv)
    logging.getLogger("helpdesk").setLevel(logging.WARNING if args.command == "setup" else logging.INFO)
    if args.command == "setup":
        return setup(args.demo)
    if args.command == "serve":
        return serve(args.host, args.port)
    return reset_password(args.username)


if __name__ == "__main__":
    sys.exit(main())
