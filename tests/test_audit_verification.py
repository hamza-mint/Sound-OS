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


# ---- AUDIT-003: False Wake Activation ----
def test_audit_003_wait_enter_only_returns_false_without_tty_or_eof(monkeypatch):
    import io
    from audio import wakeword
    monkeypatch.setattr(wakeword, "_stdin_is_tty", lambda: False)
    monkeypatch.setattr(wakeword.time, "sleep", lambda *_: None)
    assert wakeword._wait_enter_only() is False

    monkeypatch.setattr(wakeword, "_stdin_is_tty", lambda: True)
    monkeypatch.setattr(wakeword.sys, "stdin", io.StringIO(""))  # EOF
    assert wakeword._wait_enter_only() is False

    monkeypatch.setattr(wakeword.sys, "stdin", io.StringIO("\n"))
    assert wakeword._wait_enter_only() is True

    monkeypatch.setattr(wakeword, "_load_oww", lambda: None)
    monkeypatch.setattr(wakeword, "_wait_phrase_or_enter", lambda: False)
    monkeypatch.setattr(wakeword, "_stdin_is_tty", lambda: False)
    assert wakeword.wait_for_wake_word() is False


# ---- AUDIT-005: Partial WAV on mic.read() None ----
def test_audit_005_partial_wav_discarded_on_read_failure(monkeypatch, tmp_path):
    from audio import recorder

    speech_block = b"\x00\x40" * recorder.BLOCK_SAMPLES
    quiet_block = b"\x01\x00" * recorder.BLOCK_SAMPLES
    blocks = iter([quiet_block] * 4 + [speech_block] * 3 + [None])

    class FakeMic:
        def __init__(self, *_a, **_kw):
            pass
        def open(self):
            return True
        def read(self):
            return next(blocks, None)
        def close(self):
            pass

    monkeypatch.setattr(recorder, "MicStream", FakeMic)
    monkeypatch.setattr(recorder, "write_wav", lambda p, pcm: pytest.fail("Should not write partial WAV on read failure"))
    res = recorder._record_utterance(max_seconds=3.0, silence_seconds=0.45, is_wake=True)
    assert res == ""


# ---- AUDIT-006: STT Concurrency ----
def test_audit_006_fast_transcribe_does_not_mutate_shared_model():
    from stt import _fast_transcribe, get_model
    import inspect, stt
    assert hasattr(stt, "_model_lock"), "stt must guard get_model() with a lock"

    class StubModel:
        def transcribe(self, wav_path, language="en", use_prompt=True, beam_size=None):
            assert not hasattr(self, "_force_beam_size")
            return f"ok:{beam_size}", language

    m = StubModel()
    txt, _ = _fast_transcribe(m, "x.wav", "en")
    assert txt == "ok:1"


# ---- AUDIT-007: Wake Silence Blocks Env Validation ----
def test_audit_007_get_wake_silence_blocks_validates_and_clamps(monkeypatch):
    from audio import wakeword
    monkeypatch.setenv("SOUNDOS_WAKE_SILENCE_BLOCKS", "invalid")
    assert wakeword.get_wake_silence_blocks() == 7
    monkeypatch.setenv("SOUNDOS_WAKE_SILENCE_BLOCKS", "-5")
    assert wakeword.get_wake_silence_blocks() == 7
    monkeypatch.setenv("SOUNDOS_WAKE_SILENCE_BLOCKS", "0")
    assert wakeword.get_wake_silence_blocks() == 7
    monkeypatch.setenv("SOUNDOS_WAKE_SILENCE_BLOCKS", "999")
    assert wakeword.get_wake_silence_blocks() == 100
    monkeypatch.setenv("SOUNDOS_WAKE_SILENCE_BLOCKS", "10")
    assert wakeword.get_wake_silence_blocks() == 10


# ---- AUDIT-008: Created Files Registry Root/Entry Validation ----
def test_audit_008_malformed_created_registry_handled_safely(monkeypatch, tmp_path):
    from executor import actions
    from safety.safety_layer import SafetyLayer

    reg = tmp_path / "soundos" / "created_files.json"
    reg.parent.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))

    for bad_json in ("123", "null", '{"a": 1}', '["/tmp/ok", 123, null, {"x": 1}]'):
        reg.write_text(bad_json, encoding="utf-8")
        loaded = actions._load_created()
        assert isinstance(loaded, set)
        assert not any(not isinstance(x, str) or x == "a" for x in loaded)
        assert SafetyLayer._in_created_registry("/tmp/a") is False


# ---- AUDIT-009: Invalid Non-Dict Parameters ----
def test_audit_009_non_dict_params_rejected():
    import safety
    import executor

    for bad_params in (["bad"], "bad", 123):
        s_res = safety.check({"intent": "volume_up", "params": bad_params, "lang": "en", "raw_text": "volume up"})
        assert s_res["decision"] == "block"
        e_res = executor.execute({"intent": "volume_up", "params": bad_params, "lang": "en"})
        assert e_res["success"] is False

    # Valid parameterless commands (None or omitted) remain allowed
    assert safety.check({"intent": "volume_up", "lang": "en", "raw_text": "volume up"})["decision"] == "allow"
    assert safety.check({"intent": "volume_up", "params": None, "lang": "en", "raw_text": "volume up"})["decision"] == "allow"


# ---- AUDIT-012: Sensitive Logging Redaction ----
def test_audit_012_sensitive_user_text_and_params_redacted_in_logs(caplog):
    import logging
    from safety.safety_layer import SafetyLayer

    sl = SafetyLayer()
    with caplog.at_level(logging.INFO, logger="soundos.safety"):
        sl.check({
            "intent": "send_message",
            "params": {"recipient": "secret@example.com", "message": "my secret payload"},
            "lang": "en",
            "raw_text": "send message to secret@example.com saying my secret payload",
        })
        sl._ask_confirmation(
            "delete_file", "en", lambda *_: None, lambda *_: None, lambda *_: "my secret reply"
        )
    logs = caplog.text
    assert "secret@example.com" not in logs
    assert "my secret payload" not in logs
    assert "my secret reply" not in logs


# ---- AUDIT-013: Confirmation Timeout Passed to Input ----
def test_audit_013_confirmation_timeout_passed_to_ask_yes_no(dry_run_env, monkeypatch):
    import main
    monkeypatch.setenv("SOUNDOS_TTS", "0")
    seen = {}

    def _ask_with_timeout(timeout=None):
        seen["timeout"] = timeout
        return "yes"

    main.handle("delete file temp.txt", ask_yes_no=_ask_with_timeout)
    assert isinstance(seen.get("timeout"), float) and seen["timeout"] > 0


# ---- AUDIT-014: Commands After exit_app ----
def test_audit_014_compound_stops_after_exit_app(dry_run_env, monkeypatch):
    import main
    monkeypatch.setenv("SOUNDOS_TTS", "0")
    res = main.handle("goodbye and open calculator", ask_yes_no=lambda: "no")
    assert res["exit"] is True
    assert len(res["results"]) == 1


# ---- AUDIT-024: Cooldown Synchronization ----
def test_audit_024_cooldown_lock_present():
    from safety.safety_layer import SafetyLayer
    sl = SafetyLayer()
    assert hasattr(sl, "_cooldown_lock")
