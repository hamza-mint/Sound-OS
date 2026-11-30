"""Unit tests for intent_parser JSON contract, edge cases, and mocked pipeline."""
import pytest
from intent_parser import parse

REQUIRED_KEYS = {"intent", "params", "lang", "raw_text"}


def assert_contract(result: dict):
    """Verify the 4-key JSON contract defined in CONTRACT.md."""
    assert set(result.keys()) == REQUIRED_KEYS
    assert isinstance(result["intent"], str)
    assert isinstance(result["params"], dict)
    assert result["lang"] in ("ar", "en")
    assert isinstance(result["raw_text"], str)


@pytest.mark.parametrize("text", ["", "   ", "\n\t", "..."])
def test_empty_and_whitespace_returns_unknown(text):
    res = parse(text)
    assert_contract(res)
    assert res["intent"] == "unknown"


@pytest.mark.parametrize("text", [
    "الجو عامل إيه النهاردة",
    "tell me a funny joke",
    "xyzzy qwerty",
])
def test_unknown_commands(text):
    res = parse(text)
    assert_contract(res)
    assert res["intent"] == "unknown"


@pytest.mark.parametrize("text,expected_intent,expected_app", [
    ("open فايرفوكس", "open_app", "firefox"),
    ("افتح firefox", "open_app", "firefox"),
    ("اقفل chrome لو سمحت", "close_app", "chrome"),
])
def test_mixed_arabic_and_english(text, expected_intent, expected_app):
    res = parse(text)
    assert_contract(res)
    assert res["intent"] == expected_intent
    assert res["params"].get("app") == expected_app


@pytest.mark.parametrize("variant", [
    "افتح الآلة الحاسبة",
    "افتح الاله الحاسبه",
    "افتح الحاسبة",
    "افتح الحاسبه",
])
def test_arabic_spelling_variants(variant):
    res = parse(variant)
    assert_contract(res)
    assert res["intent"] == "open_app"
    assert res["params"].get("app") == "calculator"


def test_pipeline_without_mic(stub_audio, stub_stt, dry_run_env):
    """Test audio -> stt -> parser -> safety -> executor using mocks (no mic)."""
    stub_stt("افتح فايرفوكس", lang="ar", confidence=0.95)
    import audio
    import stt
    import safety
    import executor

    assert audio.wait_for_wake_word() is True
    wav = audio.record_utterance()
    stt_res = stt.transcribe(wav)
    parsed = parse(stt_res["text"], lang=stt_res["lang"])
    assert_contract(parsed)
    saf = safety.check({**parsed, "confidence": stt_res["confidence"]})
    assert saf["decision"] == "allow"
    res = executor.execute(parsed)
    assert res["success"] is True
