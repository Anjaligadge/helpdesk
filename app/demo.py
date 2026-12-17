"""Demo data: a few agents and 60 tickets that look like a real couple of days of work.

The tickets are the 60 hand-written hold-out tickets, sent through the real pipeline (classify, route),
so some land in Triage and some are misrouted. Simulated agents then reply, add notes and correct
mistakes, so the queues, SLA timers and reports have something to show. Everything is created with
past timestamps. Run once on an empty database: ``python -m app.cli setup --demo``.
"""
from __future__ import annotations

import csv
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .accounts import create_user
from .classify import Classifier, Result
from .config import LlmSettings, Settings
from .drafts import make_draft
from .models import AuditLog, Queue, Ticket, User
from .routing import choose_queue
from .security import generate_password
from .service import add_note, apply_correction, create_ticket, send_reply

HOLDOUT = Path(__file__).resolve().parent.parent / "data" / "holdout_tickets.csv"

DEMO_AGENTS = [
    ("agent1", "Ravi Sharma", "agent"),
    ("agent2", "Asha Sen", "agent"),
]
CUSTOMERS = ["Priya Nair", "Subhasish Roy", "Meera Kapoor", "Anirban Ghosh", "Kavita Singh", "Sourav Das",
             "Neha Verma", "Tanmoy Dutta", "Rohit Jain", "Mitali Bose", "Aman Gupta", "Ritika Paul"]
NOTES = ["Called the customer, no answer. Will try again after lunch.",
         "Checked the logs. Nothing unusual before the customer's report.",
         "Customer is on the Business plan, handle with care."]


def create_demo_users(db: Session) -> dict[str, str]:
    """Create the demo agents if they do not exist. Returns {username: password} for the new ones."""
    created = {}
    for username, name, role in DEMO_AGENTS:
        if db.scalars(select(User).where(User.username == username)).first() is None:
            password = generate_password()
            create_user(db, username, name, role, password)
            created[username] = password
    return created


def _subject(text: str) -> str:
    if len(text) <= 60:
        return text
    return text[:60].rsplit(" ", 1)[0] + "..."


def load_demo_tickets(db: Session, classifier: Classifier, settings: Settings, now: datetime | None = None,
                      seed: int = 11) -> int:
    """Add the demo tickets and simulate agents handling them. Does nothing if tickets already exist."""
    if db.scalars(select(Ticket).limit(1)).first() is not None:
        return 0
    now = now or datetime.now(timezone.utc)
    rng = random.Random(seed)
    agents = db.scalars(select(User).where(User.username.in_([a[0] for a in DEMO_AGENTS]))).all()
    with HOLDOUT.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))

    # Spread the arrival times over the last 40 hours, oldest first.
    ages = sorted((rng.uniform(0.2, 40) for _ in rows), reverse=True)
    threshold = settings.confidence_threshold
    handled = 0
    for i, (row, age) in enumerate(zip(rows, ages)):
        name = rng.choice(CUSTOMERS)
        email = name.lower().replace(" ", ".") + "@example.com"
        ticket = create_ticket(db, classifier, threshold, name=name, email=email,
                               subject=_subject(row["text"]), message=row["text"], source="import")
        created = now - timedelta(hours=age)
        ticket.created_at = created
        for entry in ticket.messages:
            entry.created_at = created
        for entry in db.scalars(select(AuditLog).where(AuditLog.ticket_id == ticket.id)):
            entry.created_at = created
        db.commit()

        agent = agents[i % len(agents)] if agents else None
        if agent is None or rng.random() > 0.6:
            continue   # nobody has opened this one yet
        handled += 1
        queue = db.get(Queue, ticket.queue_id)
        wrong = ticket.category != row["category"] or ticket.language != row["language"] or ticket.urgency != row["urgency"]
        if wrong or queue.is_triage:
            truth = Result(row["language"], row["script"], 1.0, row["category"], 1.0, row["urgency"], 1.0)
            target, _ = choose_queue(db, truth, threshold)
            apply_correction(db, threshold, ticket, language=row["language"], category=row["category"],
                             urgency=row["urgency"], queue_id=target.id, user_id=agent.id,
                             at=min(created + timedelta(minutes=rng.uniform(2, 20)), now - timedelta(minutes=2)))
        if rng.random() < 0.15:
            add_note(db, ticket, rng.choice(NOTES), agent.id,
                     at=min(created + timedelta(minutes=rng.uniform(20, 40)), now - timedelta(minutes=1)))
        if rng.random() < 0.75:
            draft = make_draft(ticket, row["text"], LlmSettings(enabled=False))
            replied_at = min(created + timedelta(minutes=rng.uniform(40, 300)), now - timedelta(minutes=1))
            send_reply(db, ticket, draft.text, rng.choice(["pending", "pending", "resolved"]), "template",
                       agent.id, at=replied_at)
    return handled
