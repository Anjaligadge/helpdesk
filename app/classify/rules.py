"""Hard rules for security incidents.

The brief says a hacked account or ransomware ticket must be urgent and go to the
security queue. A statistical model can miss that, so these keyword rules run on top
of the model. They only ever raise urgency and set the category to security_incident.

Patterns are checked on NFC-normalised text, in English, Hindi and Bangla, native
script and romanised.
"""
from __future__ import annotations

import re

URGENCY_ORDER = ("low", "medium", "high", "urgent")

# Account takeover or ransomware: always urgent.
URGENT = [
    re.compile(r"\bhack(ed|ing|er|ers)?\b", re.I),
    re.compile(r"\bransom(ware)?\b", re.I),
    re.compile(r"हैक"),
    re.compile(r"रैंसम"),
    re.compile(r"হ্যাক"),
    re.compile(r"র‍?্যানসম"),
]

# Phishing: a security incident, at least high.
HIGH = [
    re.compile(r"\bphishing\b", re.I),
    re.compile("फ़?िशिंग"),
    re.compile("ফিশিং"),
]


def security_rule(text: str) -> str | None:
    """Return the minimum urgency the rules demand, or None when no rule matches."""
    if any(p.search(text) for p in URGENT):
        return "urgent"
    if any(p.search(text) for p in HIGH):
        return "high"
    return None


def at_least(current: str, minimum: str) -> str:
    return current if URGENCY_ORDER.index(current) >= URGENCY_ORDER.index(minimum) else minimum
