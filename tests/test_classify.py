"""Language, category and urgency detection."""
import pytest

from app.classify import get_classifier
from app.classify.language import detect_script
from app.classify.rules import security_rule
from app.classify.engine import read_rows, ROOT


@pytest.fixture(scope="module")
def model():
    return get_classifier()


def test_script_detection():
    assert detect_script("मेरा पासवर्ड भूल गया").script == "devanagari"
    assert detect_script("আমার পাসওয়ার্ড ভুলে গেছি").script == "bengali"
    assert detect_script("I forgot my password").script == "latin"
    assert detect_script("mera password bhool gaya").script == "latin"
    assert detect_script("12345 !!!").script is None


def test_script_is_the_majority_script_in_mixed_text():
    assert detect_script("मेरा app crash ho raha है और बंद हो जाता है").script == "devanagari"


def test_native_script_gives_language_without_the_model(model):
    assert model.classify("मेरा पैसा दो बार कट गया").language == "hi"
    assert model.classify("আমার টাকা দুইবার কেটে নিয়েছে").language == "bn"


def test_romanised_text_is_told_apart(model):
    assert model.classify("I forgot my password and the reset link is not arriving").language == "en"
    assert model.classify("main password bhool gaya hoon aur reset link nahi aa raha").language == "hi"
    assert model.classify("ami password bhule giyechi ar reset link ashche na").language == "bn"


def test_language_detection_is_at_least_95_percent_on_unseen_wording(model):
    """The brief's bar. Uses the hand-written hold-out set, which the model was not trained on."""
    rows = read_rows(ROOT / "data" / "holdout_tickets.csv")
    correct = sum(model.classify(r["text"]).language == r["language"] for r in rows)
    assert correct / len(rows) >= 0.95


@pytest.mark.parametrize("text", [
    "My account was hacked",
    "We were hit by ransomware",
    "mera account hack ho gaya hai",
    "मेरा अकाउंट हैक हो गया है",
    "আমার অ্যাকাউন্ট হ্যাক হয়েছে",
    "hamare computer par ransom note aaya hai",
])
def test_hacked_and_ransomware_are_urgent_security(model, text):
    result = model.classify(text)
    assert result.category == "security_incident"
    assert result.urgency == "urgent"
    assert result.rule_hit


def test_phishing_is_security_and_at_least_high(model):
    result = model.classify("I got a phishing email and clicked it")
    assert result.category == "security_incident"
    assert result.urgency in ("high", "urgent")


def test_rules_do_not_fire_on_similar_words():
    assert security_rule("We are running a hackathon next week") is None
    assert security_rule("How do I reset my password?") is None


def test_gibberish_has_low_confidence(model):
    assert model.classify("asdf qwer zxcv").min_conf < 0.45


def test_text_without_letters_is_not_classified(model):
    result = model.classify("12345 😀")
    assert result.language is None and result.category is None
