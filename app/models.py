"""Data model.

Tables
------
users        agents and admins who work tickets and sign in with a password
queues       where tickets wait; exactly one queue is the triage queue
tickets      one row per customer request
messages     the thread: customer messages, agent replies, internal notes
routing_rules  admin-editable rules mapping (category, urgency, language) to a queue
corrections  an agent changing what the system decided; feeds the accuracy report
audit_log    every reroute and status change, for the ticket history
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base

CATEGORIES = ("billing", "technical", "security_incident", "account", "other")
URGENCIES = ("low", "medium", "high", "urgent")
LANGUAGES = ("en", "hi", "bn")
STATUSES = ("new", "open", "pending", "resolved", "closed")
ROLES = ("agent", "admin")
MESSAGE_KINDS = ("customer", "agent", "note", "system")
CORRECTION_FIELDS = ("language", "category", "urgency", "queue")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True)
    display_name: Mapped[str] = mapped_column(String(100))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(10), default="agent")
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Queue(Base):
    __tablename__ = "queues"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(50), unique=True)
    description: Mapped[str] = mapped_column(String(200), default="")
    is_triage: Mapped[bool] = mapped_column(Boolean, default=False)

    tickets: Mapped[list["Ticket"]] = relationship(back_populates="queue")


class Ticket(Base):
    __tablename__ = "tickets"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_name: Mapped[str] = mapped_column(String(100))
    customer_email: Mapped[str] = mapped_column(String(254))
    subject: Mapped[str] = mapped_column(String(150))
    source: Mapped[str] = mapped_column(String(10), default="web")  # web | import

    # Filled in by the classifier on Day 2; null means "not classified yet".
    language: Mapped[str | None] = mapped_column(String(2))
    script: Mapped[str | None] = mapped_column(String(12))
    category: Mapped[str | None] = mapped_column(String(20))
    urgency: Mapped[str | None] = mapped_column(String(10))
    language_conf: Mapped[float | None] = mapped_column(Float)
    category_conf: Mapped[float | None] = mapped_column(Float)
    urgency_conf: Mapped[float | None] = mapped_column(Float)

    queue_id: Mapped[int] = mapped_column(ForeignKey("queues.id"))
    status: Mapped[str] = mapped_column(String(10), default="new")
    assignee_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    first_response_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    queue: Mapped[Queue] = relationship(back_populates="tickets")
    messages: Mapped[list["Message"]] = relationship(
        back_populates="ticket", order_by="Message.id", cascade="all, delete-orphan"
    )

    @property
    def number(self) -> str:
        """Public ticket number shown to the customer, e.g. HD-000042."""
        return f"HD-{self.id:06d}"


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id"), index=True)
    kind: Mapped[str] = mapped_column(String(10))  # customer | agent | note | system
    author_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    ticket: Mapped[Ticket] = relationship(back_populates="messages")
    author: Mapped["User | None"] = relationship()


class RoutingRule(Base):
    """First enabled rule (lowest ``priority`` number) whose conditions match wins.

    A null condition means "any".
    """

    __tablename__ = "routing_rules"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    priority: Mapped[int] = mapped_column(Integer, default=100)
    match_category: Mapped[str | None] = mapped_column(String(20))
    match_urgency: Mapped[str | None] = mapped_column(String(10))
    match_language: Mapped[str | None] = mapped_column(String(2))
    queue_id: Mapped[int] = mapped_column(ForeignKey("queues.id"))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class Correction(Base):
    __tablename__ = "corrections"

    id: Mapped[int] = mapped_column(primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id"), index=True)
    field: Mapped[str] = mapped_column(String(10))  # language | category | urgency | queue
    old_value: Mapped[str | None] = mapped_column(String(50))
    new_value: Mapped[str] = mapped_column(String(50))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    ticket_id: Mapped[int | None] = mapped_column(ForeignKey("tickets.id"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(30))  # created | rerouted | status_changed ...
    detail: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    user: Mapped["User | None"] = relationship()
