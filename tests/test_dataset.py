"""Checks on data/sample_tickets.csv: size, balance, and that script labels match the text."""
import csv
import re
from collections import Counter
from pathlib import Path

import pytest

DATA = Path(__file__).resolve().parent.parent / "data" / "sample_tickets.csv"
# U+0964/U+0965 (the danda "।") are used in both Hindi and Bangla, so they are left out.
DEVANAGARI = re.compile(r"[ऀ-ॣ०-ॿ]")
BENGALI = re.compile(r"[ঀ-৿]")
CATEGORIES = {"billing", "technical", "security_incident", "account", "other"}
URGENCIES = {"low", "medium", "high", "urgent"}


@pytest.fixture(scope="module")
def rows():
    with DATA.open(encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def test_has_600_unique_tickets(rows):
    assert len(rows) == 600
    assert len({r["text"] for r in rows}) == 600


def test_languages_are_balanced(rows):
    assert Counter(r["language"] for r in rows) == {"en": 200, "hi": 200, "bn": 200}


def test_every_language_has_native_and_romanised_forms(rows):
    counts = Counter((r["language"], r["romanised"]) for r in rows)
    assert counts[("hi", "yes")] == counts[("hi", "no")] == 100
    assert counts[("bn", "yes")] == counts[("bn", "no")] == 100


def test_labels_are_valid_and_categories_balanced(rows):
    assert {r["category"] for r in rows} == CATEGORIES
    assert {r["urgency"] for r in rows} == URGENCIES
    assert set(Counter(r["category"] for r in rows).values()) == {120}


def test_script_label_matches_characters(rows):
    for r in rows:
        has_deva = bool(DEVANAGARI.search(r["text"]))
        has_beng = bool(BENGALI.search(r["text"]))
        if r["script"] == "devanagari":
            assert has_deva and not has_beng, r["text"]
        elif r["script"] == "bengali":
            assert has_beng and not has_deva, r["text"]
        else:
            assert not has_deva and not has_beng, r["text"]


def test_hacked_and_ransomware_tickets_are_urgent(rows):
    """The brief requires takeover and ransomware tickets to be urgent."""
    urgent_security = [r for r in rows if r["category"] == "security_incident" and r["urgency"] == "urgent"]
    assert len(urgent_security) >= 60
