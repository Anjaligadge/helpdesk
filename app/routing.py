"""Choosing a queue for a classified ticket.

The first enabled rule (lowest ``priority`` number, then lowest id) whose conditions
all match wins. A null condition means "any". If the classifier is not confident
enough, or no rule matches, the ticket goes to the Triage queue.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from .classify import Result
from .models import Queue, RoutingRule


def triage_queue(db: Session) -> Queue:
    return db.scalars(select(Queue).where(Queue.is_triage)).one()


def rule_matches(rule: RoutingRule, category: str | None, urgency: str | None, language: str | None) -> bool:
    return (
        (rule.match_category is None or rule.match_category == category)
        and (rule.match_urgency is None or rule.match_urgency == urgency)
        and (rule.match_language is None or rule.match_language == language)
    )


def choose_queue(db: Session, result: Result, threshold: float) -> tuple[Queue, str]:
    """Return the queue and a short plain-English reason, which is stored in the audit log."""
    if result.language is None or result.category is None:
        return triage_queue(db), "no readable text to classify"
    if result.min_conf < threshold:
        return triage_queue(db), f"low confidence ({result.min_conf:.2f} < {threshold:.2f})"

    rules = db.scalars(
        select(RoutingRule).where(RoutingRule.enabled).order_by(RoutingRule.priority, RoutingRule.id)
    ).all()
    for rule in rules:
        if rule_matches(rule, result.category, result.urgency, result.language):
            return db.get(Queue, rule.queue_id), f"rule \"{rule.name}\""
    return triage_queue(db), "no routing rule matched"
