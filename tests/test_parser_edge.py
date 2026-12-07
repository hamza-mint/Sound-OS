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


@pytest.mark.parametrize("phrase", [
    "unmute",
    "un mute",
    "turn on the sound",
    "فك الكتم",
    "الغي الكتم",
    "شيل الكتم",
    "رجع الصوت",
    "افتح الصوت",
    "شغل الصوت",
])
def test_unmute_ar_en_and_executor(phrase, dry_run_env):
    import safety
    import executor
    res = parse(phrase)
    assert_contract(res)
    assert res["intent"] == "unmute"
    assert safety.check(res)["decision"] == "allow"
    exe = executor.execute(res)
    assert exe["success"] is True


def test_wakeword_hay_dave_and_phonetic_variants():
    from audio.wakeword import _is_wake_word
    for w in ("hay dave", "Hey Dave", "hey diff", "hay dive", "هاي ديف", "يا ديف", "هايديف"):
        assert _is_wake_word(w) is True, f"Missed wake phrase: {w}"
    for non_wake in ("deep learning", "have a nice day", "diff file"):
        assert _is_wake_word(non_wake) is False, f"False wake on: {non_wake}"


def test_egyptian_msa_only_rules():
    assert parse("اكتم الصوت")["intent"] == "mute"
    assert parse("اقفل الكروم")["intent"] == "close_app"
    assert parse("افتح الكروم")["intent"] == "open_app"
    assert parse("سكر الكروم")["intent"] != "close_app"
    assert parse("اسكت")["intent"] != "mute"


def test_create_file_prompts_for_name(dry_run_env, monkeypatch):
    import main
    monkeypatch.setenv("SOUNDOS_TTS", "0")

    res = main.handle("create python file", ask_yes_no=lambda: "app")
    assert res["success"] is True
    assert "app.py" in res["message"]

    res_ar = main.handle("اعمل ملف بايثون", ask_yes_no=lambda: "اسمه test_app")
    assert res_ar["success"] is True
    assert "test_app.py" in res_ar["message"]

    res_cancel = main.handle("اعمل ملف بايثون", ask_yes_no=lambda: "لا")
    assert res_cancel["success"] is False
    assert "الإلغاء" in res_cancel["message"]

    called = {"asked": False}

    def _should_not_ask():
        called["asked"] = True
        return "other"

    res_named = main.handle("create file notes.py", ask_yes_no=_should_not_ask)
    assert called["asked"] is False
    assert res_named["success"] is True
    assert "notes.py" in res_named["message"]

    res_default_ext = main.handle("create file", ask_yes_no=lambda: "readme")
    assert res_default_ext["success"] is True
    assert "readme.txt" in res_default_ext["message"]

    res_spoken_dot = main.handle("اعمل ملف", ask_yes_no=lambda: "script دوت py")
    assert res_spoken_dot["success"] is True
    assert "script.py" in res_spoken_dot["message"]

    res_type_in_reply = main.handle("اعمل ملف", ask_yes_no=lambda: "تيست بايثون")
    assert res_type_in_reply["success"] is True
    assert "تيست.py" in res_type_in_reply["message"]


def test_session4_whisper_mishearings_fast_rules(monkeypatch):
    monkeypatch.setenv("SOUNDOS_LLM", "0")
    r1 = parse("Oben brałser.")
    assert (r1["intent"], r1["params"]) == ("open_app", {"app": "firefox"})

    r2 = parse("Hope in YouTube.")
    assert r2["intent"] == "web_search"
    assert r2["params"]["query"] == "https://www.youtube.com"


def test_audit_p1_02_executor_blocks_bash_alias(monkeypatch):
    import executor
    monkeypatch.setenv("SOUNDOS_DRY_RUN", "1")
    res = executor.execute({"intent": "open_app", "params": {"app": "bash"}, "lang": "en"})
    assert res["success"] is False


def test_audit_p2_02_nonfinite_confidence_rejected():
    import safety
    for bad in (float("nan"), float("inf"), float("-inf"), -0.1, 1.5):
        res = safety.check({
            "intent": "open_app", "params": {"app": "firefox"},
            "lang": "en", "raw_text": "open firefox", "confidence": bad,
        })
        assert res["decision"] == "block", f"Expected block for confidence={bad!r}"


def test_audit_p2_03_tts_lang_does_not_overwrite_command_lang(dry_run_env, monkeypatch):
    import main
    monkeypatch.setenv("SOUNDOS_TTS", "0")
    monkeypatch.setenv("SOUNDOS_TTS_LANG", "en")
    res = main.handle("افتح الملفات", ask_yes_no=lambda: "no")
    assert res["success"] is True
    assert res["results"][0]["lang"] == "ar"
    assert res["results"][0]["tts_lang"] == "en"


def test_llm_off_by_default_in_main(monkeypatch):
    import os
    import main
    monkeypatch.delenv("SOUNDOS_LLM", raising=False)
    main._setup_llm(block=False)
    assert os.environ.get("SOUNDOS_LLM") == "0"
