"""Routing rules and the Triage fallback."""
import pytest
from sqlalchemy import select

from app.classify import Result
from app.db import Base, make_engine, make_session_factory
from app.models import Queue, RoutingRule
from app.routing import choose_queue
from app.seed import seed


@pytest.fixture()
def db(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'r.db'}")
    Base.metadata.create_all(engine)
    with make_session_factory(engine)() as session:
        seed(session)
        yield session


def result(category="billing", urgency="low", language="en", conf=0.9):
    return Result(language, "latin", conf, category, conf, urgency, conf)


def test_default_rules_send_each_category_to_its_queue(db):
    expected = {"billing": "Billing", "technical": "Technical", "security_incident": "Security",
                "account": "Accounts", "other": "General"}
    for category, queue in expected.items():
        assert choose_queue(db, result(category), 0.45)[0].name == queue


def test_low_confidence_goes_to_triage_before_any_rule(db):
    queue, reason = choose_queue(db, result("security_incident", "urgent", conf=0.3), 0.45)
    assert queue.name == "Triage"
    assert "low confidence" in reason


def test_confidence_exactly_at_threshold_is_routed(db):
    assert choose_queue(db, result("billing", conf=0.45), 0.45)[0].name == "Billing"


def test_lowest_priority_number_wins(db):
    general = db.scalars(select(Queue).where(Queue.name == "General")).one()
    db.add(RoutingRule(name="Hindi first", priority=1, match_language="hi", queue_id=general.id))
    db.commit()
    assert choose_queue(db, result("billing", language="hi"), 0.45)[0].name == "General"
    assert choose_queue(db, result("billing", language="en"), 0.45)[0].name == "Billing"


def test_disabled_rule_is_skipped(db):
    for rule in db.scalars(select(RoutingRule).where(RoutingRule.match_category == "billing")):
        rule.enabled = False
    db.commit()
    queue, reason = choose_queue(db, result("billing"), 0.45)
    assert queue.name == "Triage" and "no routing rule" in reason


def test_no_rules_means_triage(db):
    for rule in db.scalars(select(RoutingRule)):
        db.delete(rule)
    db.commit()
    assert choose_queue(db, result("billing"), 0.45)[0].name == "Triage"


def test_unreadable_text_goes_to_triage(db):
    empty = Result(None, None, 0.0, None, 0.0, None, 0.0)
    assert choose_queue(db, empty, 0.45)[1] == "no readable text to classify"
