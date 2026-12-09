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
    from safety import get_safety_layer
    monkeypatch.setenv("SOUNDOS_TTS", "0")
    monkeypatch.setattr(get_safety_layer(), "last_dangerous_time", {})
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


# ---- AUDIT-011: Desktop Exec Arguments ----
def test_audit_011_desktop_exec_preserves_args_and_strips_field_codes(monkeypatch, tmp_path):
    from executor import actions
    desk = tmp_path / "myapp.desktop"
    desk.write_text(
        "[Desktop Entry]\nType=Application\nName=My App\n"
        'Exec=env VAR=1 "/usr/bin/myapp" --profile "work space" %U\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(actions, "_DESKTOP_CACHE", None)
    monkeypatch.setattr(
        actions, "discover_desktop_apps",
        actions.discover_desktop_apps.__wrapped__ if hasattr(actions.discover_desktop_apps, "__wrapped__") else actions.discover_desktop_apps,
    )
    # Point XDG_DATA_DIRS to tmp_path/share via Path.home()/.local/share/applications
    app_dir = tmp_path / ".local" / "share" / "applications"
    app_dir.mkdir(parents=True, exist_ok=True)
    desk.replace(app_dir / "myapp.desktop")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_DATA_DIRS", str(tmp_path / "empty"))
    monkeypatch.setattr(actions, "_DESKTOP_CACHE", None)

    cfg = actions.discover_desktop_app("my app")
    assert cfg is not None
    assert cfg["cmd"] == ["myapp", "--profile", "work space"]


# ---- AUDIT-017: Stale Execution Metadata ----
def test_audit_017_early_return_clears_stale_metadata(monkeypatch):
    import executor
    monkeypatch.setenv("SOUNDOS_DRY_RUN", "0")
    # Run a failing/succeeding command first to populate metadata
    executor.execute({"intent": "unknown_xyz", "params": {}, "lang": "en"})
    meta1 = executor.get_last_result_meta()
    assert meta1["status"] == "failed" and meta1["operation_id"]

    # Non-dict early return must NOT leave stale status/operation_id
    res2 = executor.execute("not-a-dict")
    meta2 = executor.get_last_result_meta()
    assert res2["success"] is False
    assert meta2["status"] == "failed"
    assert meta2["operation_id"] != meta1["operation_id"]


# ---- AUDIT-019: Timer Registry Cleanup ----
def test_audit_019_completed_timer_removed_from_registry(monkeypatch):
    from executor import actions
    monkeypatch.setattr(actions, "_ACTIVE_TIMERS", [])
    ok, _ = actions.start_timer(1, label="quick", lang="en", dry_run=False)
    assert ok is True
    assert len(actions._ACTIVE_TIMERS) == 1
    # Cancel & clean up or wait up to 1.5s for completion
    t = actions._ACTIVE_TIMERS[0]
    t.join(timeout=1.8)
    assert len(actions._ACTIVE_TIMERS) == 0


# ---- AUDIT-020: Bounded File Search ----
def test_audit_020_find_user_files_respects_max_depth(monkeypatch, tmp_path):
    from executor import actions
    monkeypatch.setenv("SOUNDOS_FILES_DIR", str(tmp_path))
    monkeypatch.setattr(actions, "SAFE_FILES_DIR", tmp_path)
    monkeypatch.setattr(actions.Path, "home", staticmethod(lambda: tmp_path))
    deep = tmp_path
    for i in range(8):
        deep = deep / f"d{i}"
    deep.mkdir(parents=True, exist_ok=True)
    (deep / "hidden_deep_target.txt").write_text("x", encoding="utf-8")

    ok, _ = actions.find_user_files("hidden_deep_target", lang="en")
    assert ok is False


# ---- AUDIT-022: Screenshot Fallback ----
def test_audit_022_screenshot_continues_after_first_tool_failure(monkeypatch, tmp_path):
    from executor import actions
    monkeypatch.setattr(actions.Path, "home", staticmethod(lambda: tmp_path))
    monkeypatch.setattr(actions.shutil, "which", lambda name: f"/usr/bin/{name}")
    tried = []

    def _fake_run(cmd, timeout_sec=0.9):
        tried.append(cmd[0])
        if cmd[0] == "xfce4-screenshooter":
            return False, "display error"
        return True, ""

    monkeypatch.setattr(actions, "_run_subcommand", _fake_run)
    ok, _ = actions.take_screenshot(dry_run=False)
    assert ok is True
    assert tried == ["xfce4-screenshooter", "gnome-screenshot"]


# ---- AUDIT-023: Unmute Failure ----
def test_audit_023_adjust_and_set_volume_check_unmute_failure(monkeypatch):
    from executor import actions
    monkeypatch.setattr(actions.shutil, "which", lambda name: "/usr/bin/wpctl" if name == "wpctl" else None)

    def _fail_unmute(cmd, timeout_sec=0.85):
        if "set-mute" in cmd:
            return False, "mute error"
        return True, ""

    monkeypatch.setattr(actions, "_run_subcommand", _fail_unmute)
    ok1, _ = actions.adjust_volume("up")
    ok2, _ = actions.set_volume_level(50, dry_run=False)
    assert ok1 is False
    assert ok2 is False


# ---- AUDIT-004: Speech During TTS Lifecycle ----
def test_audit_004_tts_wait_mic_release_and_interrupted_tts(monkeypatch):
    import ui_tts
    from ui_tts import dave_voice
    from audio import recorder

    # 1 & 4. wait_until_silent waits for speech, and interrupted/stopped TTS does not deadlock
    states = iter([True, True, False])
    monkeypatch.setattr(dave_voice, "is_speaking", lambda: next(states, False))
    ui_tts.wait_until_silent(timeout=1.0, tail=0.0)
    dave_voice.stop_speaking()
    assert dave_voice.is_speaking() is False

    # 2 & 3. Unavailable mic does not start recording; MicStream.close() is called on failure
    closed = {"called": False}

    class BrokenMic:
        def __init__(self, *_a, **_kw):
            pass
        def open(self):
            return False
        def read(self):
            raise AssertionError("Should not read when open() fails")
        def close(self):
            closed["called"] = True

    monkeypatch.setattr(recorder, "MicStream", BrokenMic)
    assert recorder._record_utterance(max_seconds=2.0, silence_seconds=0.4, is_wake=True) == ""

    class FailingReadMic:
        def __init__(self, *_a, **_kw):
            pass
        def open(self):
            return True
        def read(self):
            raise OSError("mic disconnected")
        def close(self):
            closed["called"] = True

    monkeypatch.setattr(recorder, "MicStream", FailingReadMic)
    assert recorder._record_utterance(max_seconds=2.0, silence_seconds=0.4, is_wake=True) == ""
    assert closed["called"] is True


# ---- AUDIT-012 (Extended): Sensitive Paths & Params Never Leak in Logs ----
def test_audit_012_private_path_and_param_redacted(caplog):
    import logging
    from safety.safety_layer import SafetyLayer

    sl = SafetyLayer()
    with caplog.at_level(logging.INFO, logger="soundos.safety"):
        sl.check({
            "intent": "delete_file",
            "params": {"name": "/etc/PRIVATE_TEST_PATH_73921"},
            "lang": "en",
            "raw_text": "delete /etc/PRIVATE_TEST_PATH_73921",
        })
        sl.check({
            "intent": "open_app",
            "params": {"app": "PRIVATE_PARAMETER_73921"},
            "lang": "en",
            "raw_text": "open PRIVATE_PARAMETER_73921",
        })
        sl.check({
            "intent": "wifi_toggle",
            "params": {"state": "PRIVATE_PARAMETER_73921"},
            "lang": "en",
            "raw_text": "wifi PRIVATE_PARAMETER_73921",
        })
        res_ok = sl.check({
            "intent": "open_app",
            "params": {"app": "firefox"},
            "lang": "en",
            "raw_text": "open firefox",
        })
        assert res_ok["decision"] == "allow"

    logs = caplog.text
    assert "PRIVATE_TEST_PATH_73921" not in logs
    assert "PRIVATE_PARAMETER_73921" not in logs
    assert "APPROVED | intent=open_app | param_keys=['app']" in logs


# ---- AUDIT-013 (Extended): Full Confirmation Timeout Matrix ----
def test_audit_013_confirmation_matrix(dry_run_env, monkeypatch):
    import io
    import main
    from safety import get_safety_layer

    monkeypatch.setenv("SOUNDOS_TTS", "0")
    monkeypatch.setattr(get_safety_layer(), "last_dangerous_time", {})

    # Test B: Negative response
    res_no = main.handle("shutdown computer", ask_yes_no=lambda timeout=None: "no")
    assert res_no["success"] is False and res_no["status"] == "cancelled"

    # Test C: No response / silence
    res_empty = main.handle("shutdown computer", ask_yes_no=lambda timeout=None: "")
    assert res_empty["success"] is False and res_empty["status"] == "cancelled"

    # Test D: Late response after deadline
    clock = [0.0]

    def _advancing_mono():
        val = clock[0]
        clock[0] += 10.0
        return val

    monkeypatch.setattr(main.time, "monotonic", _advancing_mono)
    res_late = main.handle("shutdown computer", ask_yes_no=lambda timeout=None: "yes")
    assert res_late["success"] is False and res_late["status"] == "cancelled"

    # Test E: CLI timeout with EOF stdin returns without blocking
    monkeypatch.setattr(main.sys, "stdin", io.StringIO(""))
    assert main._cli_ask_yes_no(timeout=0.05) == ""


def test_audit_013_stt_decode_time_does_not_cause_false_timeout(dry_run_env, monkeypatch):
    import main
    from safety import get_safety_layer

    monkeypatch.setenv("SOUNDOS_TTS", "0")
    monkeypatch.setattr(get_safety_layer(), "last_dangerous_time", {})

    def _ask_with_stt_delay(timeout=None):
        # User answered in 0.5s, but STT took 6.0s -> total 6.5s > 5.0s, effective user wait = 0.5s
        main._last_stt_seconds = 6.0
        clock[0] += 6.5
        return "yes"

    clock = [0.0]
    monkeypatch.setattr(main.time, "monotonic", lambda: clock[0])
    res = main.handle("shutdown computer", ask_yes_no=_ask_with_stt_delay)
    assert res["success"] is True


# ---- AUDIT-021: Executor Timeout, Cancellation, Duplicate & Cleanup ----
def test_audit_021_worker_cancellation_duplicate_and_cleanup(monkeypatch):
    import threading
    import time
    import executor

    monkeypatch.setenv("SOUNDOS_DRY_RUN", "0")
    monkeypatch.setattr(executor, "_MAX_EXECUTION_SECS", 0.08)

    observed = {"cancelled": False, "finished": threading.Event()}

    def _slow_cancellable(params, lang, dry_run, cancel_event=None):
        if cancel_event is not None:
            cancel_event.wait(timeout=1.0)
            observed["cancelled"] = cancel_event.is_set()
        observed["finished"].set()
        return True, "done"

    monkeypatch.setitem(executor.DISPATCH_TABLE, "volume_up", _slow_cancellable)

    # Test A & B: Timeout triggers cancel_event
    res1 = executor.execute({"intent": "volume_up", "params": {}, "lang": "en"})
    assert res1["success"] is False
    assert "timed out" in res1["message"].lower()

    # Test C: Duplicate execution prevented while first is still active
    res_dup = executor.execute({"intent": "volume_up", "params": {}, "lang": "en"})
    assert res_dup["success"] is False
    assert executor.get_last_result_meta()["status"] == "in_progress"

    # Test E: Worker observes cancel_event and _ACTIVE_OPS cleans up
    assert observed["finished"].wait(timeout=1.0)
    assert observed["cancelled"] is True
    time.sleep(0.02)
    assert len(executor._ACTIVE_OPS) == 0


# ---- AUDIT-002 (Extended): Question vs Command Matrix ----
@pytest.mark.parametrize("phrase,expected_intent", [
    ("What is sleep mode?", "unknown"),
    ("Explain sleep mode", "unknown"),
    ("Enable sleep mode", "sleep"),
    ("What does shutdown mean?", "unknown"),
    ("Shutdown the computer", "shutdown"),
    ("ما هو وضع السكون؟", "unknown"),
    ("اشرح وضع السكون", "unknown"),
    ("فعّل وضع السكون", "sleep"),
    ("what is a screenshot", "unknown"),
    ("what time is it", "get_time"),
])
def test_audit_002_question_vs_command_matrix(phrase, expected_intent):
    from intent_parser import parse
    assert parse(phrase, allow_llm=False)["intent"] == expected_intent


# ---- AUDIT-025 (Extended): Exact, Ambiguous, Fuzzy, Collision Inventory ----
def test_audit_025_collision_inventory_and_precedence():
    from intent_parser import parse
    from intent_parser.rules import APPS, FOLDERS, WEBSITES
    from intent_parser.normalize import normalize as N

    # Test A: Exact match
    assert parse("open firefox", allow_llm=False)["params"] == {"app": "firefox"}

    # Test C: Fuzzy match on misspelled alias
    assert parse("افتح المتصف", allow_llm=False) == {
        "intent": "open_app", "params": {"app": "firefox"}, "lang": "ar", "raw_text": "افتح المتصف",
    }

    # Test D: Collision inventory across APPS, FOLDERS, WEBSITES
    seen = {}
    dups = []
    for table_name, table in (("APPS", APPS), ("FOLDERS", FOLDERS), ("WEBSITES", WEBSITES)):
        for canon, aliases in table.items():
            for a in aliases:
                na = N(a)
                if na in seen:
                    dups.append((na, seen[na], (table_name, canon)))
                else:
                    seen[na] = (table_name, canon)
    assert dups == [], f"Alias collisions found: {dups}"


def test_audit_004_energy_wake_skips_tts_playback(monkeypatch):
    from audio import wakeword

    loud = b"\x00\x30" * wakeword.WAKE_BLOCK_SAMPLES
    reads = iter([loud, loud, loud, None])

    class FakeMic:
        def __init__(self, *_a, **_kw):
            pass
        def open(self):
            return True
        def read(self):
            return next(reads, None)
        def close(self):
            pass

    monkeypatch.setattr(wakeword, "MicStream", FakeMic)
    monkeypatch.setattr(wakeword, "_enter_pressed", lambda: False)
    monkeypatch.setattr(wakeword, "_tts_is_speaking", lambda: True)
    monkeypatch.setenv("SOUNDOS_WAKE_ENERGY_RMS", "100")
    assert wakeword._wait_energy_or_enter() is False


def test_audit_006_stt_thread_local_metadata():
    import threading
    from stt.stt import SpeechToText

    inst = SpeechToText.__new__(SpeechToText)
    inst._tls = threading.local()
    inst.last_confidence = 0.91
    other = {}

    def _worker():
        other["initial"] = inst.last_confidence
        inst.last_confidence = 0.25
        other["updated"] = inst.last_confidence

    t = threading.Thread(target=_worker)
    t.start()
    t.join()
    assert other == {"initial": None, "updated": 0.25}
    assert inst.last_confidence == 0.91


def test_config_validation_in_safety_and_executor(tmp_path):
    from safety.safety_layer import SafetyLayer
    import executor

    bad_cfg = tmp_path / "bad.json"
    bad_cfg.write_text("[1, 2, 3]", encoding="utf-8")
    loaded_safety = SafetyLayer._load_config(str(bad_cfg))
    assert isinstance(loaded_safety, dict) and "allowed_apps" in loaded_safety
    loaded_apps = executor._load_app_config(bad_cfg)
    assert loaded_apps == {"apps": {}, "folders": {}}


def test_repeat_window_env_validation_and_lock(monkeypatch):
    import main
    assert hasattr(main, "_RECENT_OPEN_LOCK")
    monkeypatch.setenv("SOUNDOS_REPEAT_WINDOW", "not-an-int")
    assert main._env_int("SOUNDOS_REPEAT_WINDOW", 15, min_val=0, max_val=300) == 15
    monkeypatch.setenv("SOUNDOS_REPEAT_WINDOW", "-5")
    assert main._env_int("SOUNDOS_REPEAT_WINDOW", 15, min_val=0, max_val=300) == 0


def test_audit_025_ambiguous_fuzzy_rejected():
    from intent_parser import fuzzy
    # Near-tied aliases ("appfoo" vs "appfor") must not pick an arbitrary one when margin < SLOT_MARGIN
    aliases = {"appfoo": "app_a", "appfor": "app_b"}
    hit = fuzzy._best_alias("appfob", aliases)
    assert hit is not None and hit[3] < fuzzy.SLOT_MARGIN


@pytest.mark.parametrize("phrase,expected_intent", [
    ("what is restart", "unknown"),
    ("explain logout", "unknown"),
    ("how to lock screen", "unknown"),
    ("what does empty trash mean", "unknown"),
    ("ما معني حذف ملف", "unknown"),
    ("how much battery", "get_battery"),
    ("restart computer", "restart"),
    ("lock screen", "lock_screen"),
])
def test_audit_002_expanded_command_families(phrase, expected_intent):
    from intent_parser import parse
    assert parse(phrase, allow_llm=False)["intent"] == expected_intent


def test_launch_app_continues_on_fallback_failure_and_bluetooth_rfkill(monkeypatch):
    from executor import actions

    monkeypatch.setattr(actions.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(actions, "_try_focus_window", lambda *_: False)
    spawned = []

    def _fake_spawn(cmd):
        spawned.append(cmd[0])
        if cmd[0] in ("primary", "fb1"):
            return False, "launch failed"
        return True, "Launched fb2."

    monkeypatch.setattr(actions, "_spawn_detached", _fake_spawn)
    ok, msg = actions.launch_app({"cmd": ["primary"], "fallback_cmds": [["fb1"], ["fb2"]]})
    assert ok is True and "fb2" in msg
    assert spawned == ["primary", "fb1", "fb2"]

    bt_calls = []

    def _fake_bt(cmd, timeout_sec=0.85):
        bt_calls.append(cmd[0])
        if cmd[0] == "bluetoothctl":
            return False, "bt error"
        return True, ""

    monkeypatch.setattr(actions, "_run_subcommand", _fake_bt)
    ok_bt, _ = actions.control_bluetooth("on", dry_run=False)
    assert ok_bt is True
    assert bt_calls == ["bluetoothctl", "rfkill"]
