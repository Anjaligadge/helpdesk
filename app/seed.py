"""Default queues and routing rules, created on first start. Safe to run repeatedly."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Queue, RoutingRule

# Queue name, description, is_triage
DEFAULT_QUEUES = [
    ("Triage", "New tickets and tickets the system is unsure about", True),
    ("Billing", "Payments, invoices and refunds", False),
    ("Technical", "Bugs, errors and performance problems", False),
    ("Security", "Hacked accounts, ransomware, phishing", False),
    ("Accounts", "Logins, passwords and profile changes", False),
    ("General", "Everything else", False),
]

# Rule name, priority, category, urgency, queue name. Lower priority number is checked first.
DEFAULT_RULES = [
    ("Urgent security incidents", 10, "security_incident", "urgent", "Security"),
    ("Security incidents", 100, "security_incident", None, "Security"),
    ("Billing", 110, "billing", None, "Billing"),
    ("Technical problems", 120, "technical", None, "Technical"),
    ("Account help", 130, "account", None, "Accounts"),
    ("Everything else", 140, "other", None, "General"),
]


def seed(db: Session) -> None:
    existing = set(db.scalars(select(Queue.name)))
    for name, description, is_triage in DEFAULT_QUEUES:
        if name not in existing:
            db.add(Queue(name=name, description=description, is_triage=is_triage))
    db.commit()

    if db.scalar(select(func.count()).select_from(RoutingRule)) == 0:
        by_name = {q.name: q.id for q in db.scalars(select(Queue))}
        for name, priority, category, urgency, queue in DEFAULT_RULES:
            db.add(RoutingRule(name=name, priority=priority, match_category=category,
                               match_urgency=urgency, queue_id=by_name[queue]))
        db.commit()
