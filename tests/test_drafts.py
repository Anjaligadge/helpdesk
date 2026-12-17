"""Reply drafts: templates in five language forms, and the model with its safety checks."""
import json
from types import SimpleNamespace

import httpx
import pytest

from app.classify.text import count_scripts
from app.config import LlmSettings
from app.drafts import TEMPLATES, make_draft, right_script, template_draft

LLM = LlmSettings(enabled=True, base_url="http://model.test/v1", model="test-model", api_key_env="TEST_KEY_NOT_SET")


def ticket(language="hi", script="devanagari", category="billing"):
    return SimpleNamespace(language=language, script=script, category=category, urgency="high",
                           customer_name="Anjali", number="HD-000007")


def model_returning(content, status=200, seen=None):
    def handler(request):
        if seen is not None:
            seen.append(request)
        if status != 200:
            return httpx.Response(status)
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})
    return httpx.MockTransport(handler)


# ---- templates ----

@pytest.mark.parametrize("language, script, category", [
    (lang, script, cat)
    for lang, script in [("en", "latin"), ("hi", "devanagari"), ("hi", "latin"), ("bn", "bengali"), ("bn", "latin")]
    for cat in ("billing", "technical", "security_incident", "account", "other")
])
def test_every_template_has_name_ticket_number_and_the_right_script(language, script, category):
    text = template_draft(ticket(language, script, category))
    assert "Anjali" in text and "HD-000007" in text
    native = language == "en" or script != "latin"
    assert right_script(text, native, language)


def test_hindi_native_reply_is_devanagari_and_romanised_is_not():
    assert count_scripts(template_draft(ticket("hi", "devanagari")))["devanagari"] > 50
    assert count_scripts(template_draft(ticket("hi", "latin")))["devanagari"] == 0


def test_bangla_native_reply_is_bengali_and_romanised_is_not():
    assert count_scripts(template_draft(ticket("bn", "bengali")))["bengali"] > 50
    assert count_scripts(template_draft(ticket("bn", "latin")))["bengali"] == 0


def test_security_template_tells_the_customer_to_change_their_password():
    assert "password" in template_draft(ticket("en", "latin", "security_incident")).lower()


def test_all_templates_cover_every_category():
    for key, t in TEMPLATES.items():
        assert set(t["body"]) == {"billing", "technical", "security_incident", "account", "other"}, key


def test_unclassified_ticket_gets_english_and_a_note():
    draft = make_draft(ticket(language=None, script=None, category=None), "hello", LlmSettings())
    assert "Hello Anjali" in draft.text and "no language yet" in draft.note


def test_model_off_uses_template():
    draft = make_draft(ticket(), "text", LlmSettings(enabled=False))
    assert draft.source == "template" and "no language model" in draft.note


# ---- model ----

GOOD_HINDI = "नमस्ते Anjali, आपका टिकट HD-000007 हमें मिल गया है। हम आपके भुगतान की जाँच कर रहे हैं। धन्यवाद, सपोर्ट टीम"


def test_good_model_answer_is_used():
    seen = []
    draft = make_draft(ticket(), "मेरा पैसा दो बार कट गया", LLM, model_returning(GOOD_HINDI, seen=seen))
    assert draft.source == "model" and draft.text == GOOD_HINDI
    sent = json.loads(seen[0].content)
    assert sent["model"] == "test-model"
    assert "Devanagari" in sent["messages"][0]["content"] and "HD-000007" in sent["messages"][0]["content"]
    assert "मेरा पैसा दो बार कट गया" in sent["messages"][1]["content"]
    assert str(seen[0].url) == "http://model.test/v1/chat/completions"
    assert "authorization" not in seen[0].headers


def test_api_key_is_read_from_the_environment_not_the_settings_file(monkeypatch):
    monkeypatch.setenv("TEST_KEY_NOT_SET", "secret-123")
    seen = []
    make_draft(ticket(), "x", LLM, model_returning(GOOD_HINDI, seen=seen))
    assert seen[0].headers["authorization"] == "Bearer secret-123"


def test_wrong_script_from_the_model_falls_back_to_template():
    draft = make_draft(ticket(), "x", LLM, model_returning("Hello, we are checking your payment. Regards, Support"))
    assert draft.source == "template" and "wrong script" in draft.note
    assert count_scripts(draft.text)["devanagari"] > 50


def test_romanised_hindi_rejects_a_devanagari_answer():
    draft = make_draft(ticket("hi", "latin"), "x", LLM, model_returning(GOOD_HINDI))
    assert draft.source == "template"


@pytest.mark.parametrize("transport, expected", [
    (model_returning("", status=500), "returned an error (500)"),
    (model_returning("x", status=401), "returned an error (401)"),
    (httpx.MockTransport(lambda r: (_ for _ in ()).throw(httpx.ConnectError("down"))), "could not be reached"),
    (httpx.MockTransport(lambda r: (_ for _ in ()).throw(httpx.ReadTimeout("slow"))), "took too long"),
    (httpx.MockTransport(lambda r: httpx.Response(200, json={"unexpected": True})), "unexpected format"),
    (httpx.MockTransport(lambda r: httpx.Response(200, text="not json")), "unexpected format"),
    (model_returning("   "), "empty"),
    (model_returning("नमस्ते " * 1000), "very long"),
])
def test_model_problems_fall_back_to_template_with_a_clear_note(transport, expected):
    draft = make_draft(ticket(), "x", LLM, transport)
    assert draft.source == "template"
    assert expected in draft.note and "template was used" in draft.note


def test_right_script_check():
    assert right_script("नमस्ते, आपका टिकट", True, "hi")
    assert not right_script("Hello there", True, "hi")
    assert right_script("Hello there", True, "en")
    assert not right_script("नमस्ते", True, "en")
    assert right_script("আপনার টিকিট নম্বর", True, "bn")
    assert not right_script("12345", True, "en")
