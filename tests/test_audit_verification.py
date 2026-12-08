"""Regression tests for AUDIT-001 through AUDIT-025 verification."""
import pytest


# ---- AUDIT-001: Negative Confirmation ----
@pytest.mark.parametrize("phrase", ["مش موافق", "مش تمام", "ما موافق", "not ok", "not sure", "don't"])
def test_audit_001_negative_confirmation_not_accepted_as_positive(phrase):
    from intent_parser import parse_yes_no
    assert parse_yes_no(phrase) is not True


def test_audit_001_safety_ask_confirmation_rejects_negated_and_mixed():
    from safety.safety_layer import SafetyLayer
    sl = SafetyLayer()
    for bad in ("مش موافق", "مش تمام", "no, yes", "yes, no", "not ok", "لاء"):
        ok, _ = sl._ask_confirmation("delete_file", "en", lambda *_: None, lambda *_: None, lambda *_: bad)
        assert ok is False, f"Expected False for {bad!r}"


# ---- AUDIT-002: Questions as Commands ----
@pytest.mark.parametrize("question", [
    "what is sleep mode",
    "how to disable sleep mode",
    "why does sleep mode turn on?",
    "ايه هو وضع السكون",
    "ما هو وضع السكون؟",
])
def test_audit_002_sleep_questions_are_not_sleep_command(question):
    from intent_parser import parse
    assert parse(question, allow_llm=False)["intent"] == "unknown"


def test_audit_002_imperative_sleep_still_works():
    from intent_parser import parse
    assert parse("put computer to sleep", allow_llm=False)["intent"] == "sleep"
    assert parse("sleep mode", allow_llm=False)["intent"] == "sleep"
    assert parse("وضع السكون", allow_llm=False)["intent"] == "sleep"


# ---- AUDIT-016: Numeric LLM Parameters ----
def test_audit_016_llm_numeric_params_validated():
    from intent_parser.llm_fallback import _validate_ex

    assert _validate_ex({"intent": "set_volume", "params": {"level": 50}}) == ("ok", ("set_volume", {"level": 50}))
    assert _validate_ex({"intent": "set_brightness", "params": {"level": "80"}}) == ("ok", ("set_brightness", {"level": 80}))
    assert _validate_ex({"intent": "set_timer", "params": {"seconds": 30, "label": "tea"}}) == (
        "ok", ("set_timer", {"seconds": 30, "label": "tea"})
    )

    for invalid in (
        {"intent": "set_volume", "params": {"level": 150}},
        {"intent": "set_volume", "params": {"level": -1}},
        {"intent": "set_volume", "params": {"level": "abc"}},
        {"intent": "set_volume", "params": {}},
        {"intent": "set_brightness", "params": {}},
        {"intent": "set_timer", "params": {"seconds": 0}},
        {"intent": "set_timer", "params": {"seconds": 999999}},
        {"intent": "set_timer", "params": {}},
    ):
        assert _validate_ex(invalid) == ("invalid", None), f"Expected invalid for {invalid!r}"


# ---- AUDIT-025: Alias Precedence & Collisions ----
def test_audit_025_telegram_desktop_not_shadowed():
    from intent_parser import parse
    assert parse("open telegram desktop", allow_llm=False) == {
        "intent": "open_app", "params": {"app": "telegram"}, "lang": "en", "raw_text": "open telegram desktop",
    }
    res_ar = parse("افتح تطبيق تليجرام", allow_llm=False)
    assert (res_ar["intent"], res_ar["params"]) == ("open_app", {"app": "telegram"})
