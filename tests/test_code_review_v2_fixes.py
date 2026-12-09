"""Regression tests for mic/echo cancellation, cache sizes, and Sound-OS_Code_Review.md F-01..F-15."""
import json
import sys
import threading
import time
from types import SimpleNamespace

import pytest

import executor
from executor import actions
from intent_parser import llm_fallback, parse
import main as sm
import ui_tts
from ui_tts import dave_voice


# --- Cache memory & Echo protection ---
def test_cache_memory_sizes_increased():
    assert dave_voice._MAX_IN_MEMORY_CACHE >= 256
    assert llm_fallback._CACHE_MAX >= 512
    assert ui_tts._RECENT.maxlen >= 16


def test_wait_until_silent_respects_echo_tail(monkeypatch):
    slept = []
    monkeypatch.setenv("SOUNDOS_ECHO_TAIL", "0.4")
    monkeypatch.setattr(dave_voice, "is_speaking", lambda: False)
    ui_tts.wait_until_silent()

    calls = iter([True, False])
    monkeypatch.setattr(dave_voice, "is_speaking", lambda: next(calls, False))
    monkeypatch.setattr(ui_tts.time, "sleep", lambda s: slept.append(s))
    ui_tts.wait_until_silent()
    assert slept and slept[-1] == pytest.approx(0.4)


# --- F-02: Arabic fractional timer parsing ---
@pytest.mark.parametrize("phrase,expected_secs", [
    ("نص ساعة", 1800),
    ("ربع ساعة", 900),
    ("نص دقيقة", 30),
    ("ساعة ونصف", 5400),
    ("فكرني بعد نص ساعة", 1800),
    ("set a timer for 30 minutes", 1800),
])
def test_arabic_fractional_timer_parsing(phrase, expected_secs):
    out = parse(phrase)
    assert out["intent"] == "set_timer"
    assert out["params"]["seconds"] == expected_secs


# --- F-03 & F-08: Allowlist fail-closed & no failed cache ---
def test_allowlist_fail_closed_and_reload(tmp_path, monkeypatch):
    orig_path = executor.ALLOWLIST_PATH
    try:
        bad_file = tmp_path / "missing_allowlist.json"
        monkeypatch.setattr(executor, "ALLOWLIST_PATH", bad_file)
        executor.reload_allowlist()

        assert executor._is_app_permitted("firefox", "firefox") is False
        assert executor._find_app("firefox") is None

        # Now write valid allowlist and reload -> recovers cleanly
        bad_file.write_text(json.dumps({
            "allowed_apps": ["firefox"],
            "blocked_apps": ["rm"],
            "blocked_intents": [],
        }), encoding="utf-8")
        assert executor.reload_allowlist() is True
        assert executor._is_app_permitted("firefox", "firefox") is True
    finally:
        monkeypatch.setattr(executor, "ALLOWLIST_PATH", orig_path)
        executor.reload_allowlist()


# --- F-01: Duplicate in-progress operation blocked during timeout ---
def test_duplicate_active_operation_rejected(monkeypatch):
    started = threading.Event()
    release = threading.Event()

    def slow_handler(params, lang, dry_run):
        started.set()
        release.wait(timeout=2.0)
        return True, "done"

    with executor._ACTIVE_OPS_LOCK:
        executor._ACTIVE_OPS.clear()
    monkeypatch.setitem(executor.DISPATCH_TABLE, "volume_down", slow_handler)
    monkeypatch.delenv("SOUNDOS_DRY_RUN", raising=False)
    monkeypatch.setattr(executor, "_MAX_EXECUTION_SECS", 0.05)

    res1 = executor.execute({"intent": "volume_down", "params": {}, "lang": "en"})
    assert res1["success"] is False
    assert executor.get_last_result_meta()["status"] == "timeout"
    assert started.is_set()

    # Retrying while slow_handler is still running must not execute twice
    res2 = executor.execute({"intent": "volume_down", "params": {}, "lang": "en"})
    assert res2["success"] is False
    assert executor.get_last_result_meta()["status"] == "in_progress"
    release.set()


# --- F-06: Process group termination on timeout ---
def test_subprocess_timeout_terminates_child_process_group(tmp_path):
    pid_file = tmp_path / "child.pid"
    script = (
        f"import subprocess, sys, time; "
        f"p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(10)']); "
        f"open({str(pid_file)!r}, 'w').write(str(p.pid)); "
        f"time.sleep(10)"
    )
    ok, msg = actions._run_subcommand([sys.executable, "-c", script], timeout_sec=0.35)
    assert ok is False and "timed out" in msg.lower()
    time.sleep(0.1)
    assert pid_file.exists(), "Child process did not write pid_file before timeout"
    child_pid = int(pid_file.read_text().strip())
    with pytest.raises(ProcessLookupError):
        import os
        os.kill(child_pid, 0)


# --- F-04, F-05, F-12: Confirmation timeout & skipped != success ---
def test_confirmation_timeout_cancels_dangerous_action(monkeypatch):
    monkeypatch.setenv("SOUNDOS_DRY_RUN", "1")
    monkeypatch.setattr(sm, "speak", lambda *a, **k: None)
    from safety import get_safety_layer
    sl = get_safety_layer()
    old_to = sl.confirmation_timeout
    sl.confirmation_timeout = 0.05
    try:
        def slow_ask():
            time.sleep(0.12)
            return "yes"
        res = sm._execute_single("shut down", slow_ask, lang_hint="en")
        assert res["success"] is False
        assert res["status"] == "cancelled"
        assert "timed out" in res["message"].lower()
    finally:
        sl.confirmation_timeout = old_to


def test_ambiguous_repeat_open_is_skipped_not_success(monkeypatch):
    sm._RECENT_OPEN.clear()
    monkeypatch.setenv("SOUNDOS_DRY_RUN", "1")
    monkeypatch.setattr(sm, "speak", lambda *a, **k: None)
    monkeypatch.setattr(sm, "notify", lambda *a, **k: None)
    sm.handle("افتح المتصفح", ask_yes_no=lambda: "لا")
    out = sm.handle("افتح المتصفح", ask_yes_no=lambda: "ممكن")
    assert out["success"] is False
    assert out["status"] == "skipped"


# --- F-11 & F-14: SILMA cancellation & TTS lifecycle status ---
def test_silma_cancellation_respects_generation(monkeypatch, tmp_path):
    class FakeReq:
        done = threading.Event()
        ok = True
        path = str(tmp_path / "x.wav")
        error = None
        cancelled = False

        def cancel(self):
            self.cancelled = True

    req = FakeReq()
    fake_client = SimpleNamespace(synthesize=lambda text: req)
    monkeypatch.setattr(dave_voice, "_silma_client", lambda: fake_client)
    monkeypatch.setattr(dave_voice, "_cache_path", lambda *a, **k: str(tmp_path / "c.wav"))

    gen_before = dave_voice._gen
    def bump():
        time.sleep(0.05)
        dave_voice.stop_speaking()
    threading.Thread(target=bump, daemon=True).start()

    out = dave_voice._render_silma("مرحبا", "ar", gen_before)
    assert out is None
    assert req.cancelled is True
    assert dave_voice.get_tts_status()["state"] == "cancelled"


# --- F-13: Mixed Arabic-English normalization ---
@pytest.mark.parametrize("phrase,expected_intent", [
    ("افتح Google Chrome", "open_app"),
    ("افتح VSCode", "open_app"),
    ("اعمل ملف test_file.py", "create_file"),
])
def test_mixed_arabic_english_inputs(phrase, expected_intent):
    out = parse(phrase)
    assert out["intent"] == expected_intent
    if expected_intent == "create_file":
        assert out["params"]["name"] == "test_file.py"
    from intent_parser.normalize import normalize
    assert "report_2026.pdf" in normalize("افتح report_2026.pdf")
