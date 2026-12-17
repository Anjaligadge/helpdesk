"""Accuracy floors per language. These fail if a change makes detection or routing quality worse.

Sample set: 5-fold cross-validation (a model never sees the ticket it predicts).
Hold-out set: 60 hand-written tickets with new wording, the honest measure.
The floors sit a little below the measured numbers in docs/accuracy.md so normal retraining
noise does not fail the test, but a real regression does.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import evaluate  # noqa: E402
from app.classify.engine import read_rows, train  # noqa: E402


@pytest.fixture(scope="module")
def sample():
    return read_rows(evaluate.SAMPLE)


@pytest.fixture(scope="module")
def holdout_acc(sample):
    model = train(sample)
    return evaluate.accuracy_table(evaluate.predict_rows(model, read_rows(evaluate.HOLDOUT)))


@pytest.fixture(scope="module")
def sample_acc(sample):
    return evaluate.accuracy_table(evaluate.cross_validate(sample))


def rate(table, group, field):
    correct, total = table[group][field]
    return correct / total


@pytest.mark.parametrize("group", ["en", "hi", "bn", "romanised", "all"])
def test_language_detection_is_at_least_95_percent_on_the_sample_set(sample_acc, group):
    assert rate(sample_acc, group, "language") >= 0.95


@pytest.mark.parametrize("group", ["en", "hi", "bn", "romanised", "all"])
def test_language_detection_on_new_wording(holdout_acc, group):
    assert rate(holdout_acc, group, "language") >= 0.95


@pytest.mark.parametrize("group", ["en", "hi", "bn"])
def test_category_on_sample_set(sample_acc, group):
    assert rate(sample_acc, group, "category") >= 0.95


@pytest.mark.parametrize("group,floor", [("en", 0.65), ("hi", 0.75), ("bn", 0.55), ("all", 0.65)])
def test_category_on_new_wording(holdout_acc, group, floor):
    assert rate(holdout_acc, group, "category") >= floor


def test_every_language_has_the_same_number_of_holdout_tickets(holdout_acc):
    assert {holdout_acc[g]["language"][1] for g in ("en", "hi", "bn")} == {20}


def test_security_incidents_are_urgent_in_all_three_languages(sample):
    model = train(sample)
    cases = ["my account was hacked", "ransomware locked all our files",
             "मेरा अकाउंट हैक हो गया है", "हमारी सारी फाइल रैनसमवेयर से लॉक हो गई",
             "amar account hack hoyeche", "আমার অ্যাকাউন্ট হ্যাক হয়েছে", "আমাদের ফাইল র‍্যানসমওয়্যারে লক হয়ে গেছে"]
    for text in cases:
        result = model.classify(text)
        assert (result.category, result.urgency) == ("security_incident", "urgent"), text
