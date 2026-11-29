"""Regression tests for the issues listed in Sound_OS_All_Code_and_Integration_Issues.md that turned out to be real."""
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from executor import actions, execute, _find_app            # noqa: E402


# ------------------------------------------------------------------ 1.1 delete is limited to Sound OS files
@pytest.fixture
def files_env(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / "SoundOS_Files").mkdir(parents=True)
    monkeypatch.setenv("SOUNDOS_FILES_DIR", str(home))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setattr(actions, "SAFE_FILES_DIR", home / "SoundOS_Files")
    return home


def test_delete_refuses_a_file_sound_os_did_not_create(files_env):
    (files_env / "thesis.docx").write_text("precious")
    ok, msg = actions.delete_user_file("thesis.docx", dry_run=True)
    assert not ok and "not created by Sound OS" in msg


def test_delete_allows_a_file_sound_os_created(files_env):
    ok, _ = actions.create_user_file("notes.txt")
    assert ok
    ok, msg = actions.delete_user_file("notes.txt", dry_run=True)
    assert ok, msg


def test_delete_allows_files_inside_the_sandbox_folder(files_env):
    (files_env / "SoundOS_Files" / "draft.txt").write_text("x")
    ok, msg = actions.delete_user_file("draft.txt", dry_run=True)
    assert ok, msg


def test_delete_refuses_symlinks_and_directories(files_env, tmp_path):
    outside = tmp_path / "outside.txt"
    outside.write_text("secret")
    (files_env / "link.txt").symlink_to(outside)
    (files_env / "somedir").mkdir()
    for name in ("link.txt", "somedir"):
        ok, msg = actions.delete_user_file(name, dry_run=True)
        assert not ok and "not a regular file" in msg


# ------------------------------------------------------------------ 1.5 a timeout must not claim cancellation
def test_timeout_message_does_not_claim_the_command_was_stopped(monkeypatch):
    import executor
    monkeypatch.delenv("SOUNDOS_DRY_RUN", raising=False)
    original = executor.DISPATCH_TABLE["volume_up"]
    monkeypatch.setitem(executor.DISPATCH_TABLE, "volume_up", lambda *a, **k: (time.sleep(2), (True, "late"))[1])
    res = execute({"intent": "volume_up", "params": {}, "lang": "en"})
    assert res["success"] is False
    assert "timed out" in res["message"].lower() and "not cancelled" in res["message"].lower()
    assert executor.DISPATCH_TABLE["volume_up"] is not original


# ------------------------------------------------------------------ 2.3 executor uses the Safety allowlist
def test_find_app_rejects_programs_outside_the_allowlist():
    assert _find_app("rm") is None
    assert _find_app("python3") is None
    assert _find_app("nc") is None


def test_find_app_still_resolves_allowlisted_apps():
    assert _find_app("firefox") is not None


# ------------------------------------------------------------------ 2.1 no silent browser swaps
def test_firefox_and_chrome_never_fall_back_to_another_brand():
    import json
    cfg = json.loads((Path(__file__).resolve().parent.parent / "executor" / "apps.json").read_text())["apps"]
    flat = lambda a: {c[0] for c in a.get("fallback_cmds", []) + a.get("fallbacks", [])}
    assert not flat(cfg["firefox"]) & {"google-chrome", "chromium", "chromium-browser", "brave-browser"}
    assert not flat(cfg["chrome"]) & {"firefox", "firefox-esr", "chromium", "chromium-browser", "brave-browser"}


# ------------------------------------------------------------------ 1.2 real STT confidence
def _seg(avg_logprob, start=0.0, end=1.0, no_speech=0.0):
    return SimpleNamespace(avg_logprob=avg_logprob, start=start, end=end, no_speech_prob=no_speech)


def test_confidence_is_derived_from_whisper_numbers_not_invented():
    from stt.stt import SpeechToText
    conf = SpeechToText._confidence
    assert conf([_seg(-0.1)]) > conf([_seg(-0.8)]) > conf([_seg(-2.0)])
    assert conf([_seg(-0.1, no_speech=0.5)]) < conf([_seg(-0.1)])
    assert 0.0 <= conf([_seg(-5.0)]) <= conf([_seg(-0.01)]) <= 1.0


def test_confidence_is_none_when_whisper_gave_no_numbers():
    from stt.stt import SpeechToText
    assert SpeechToText._confidence([]) is None
    assert SpeechToText._confidence([SimpleNamespace(text="x")]) is None


# ------------------------------------------------------------------ 1.3 wake word: ordinary words do not wake Dave
@pytest.mark.parametrize("text", ["have a nice day", "what day is it today", "the device is broken",
                                  "they said hello to me", "see you on the date we agreed",
                                  "developer tools are open"])
def test_ordinary_sentences_do_not_wake_dave(text):
    from audio import wakeword
    assert wakeword._is_wake_word(text) is False


@pytest.mark.parametrize("text", ["hey dave volume up", "Dave", "day", "hey day", "hey day, volume up",
                                  "يا ديف افتح المتصفح", "hi dev"])
def test_real_and_misheard_calls_still_wake_dave(text):
    from audio import wakeword
    assert wakeword._is_wake_word(text) is True


# ------------------------------------------------------------------ 1.4 a failed listener is not an activation
def test_failed_wake_listener_returns_false(monkeypatch):
    import audio
    from audio import wakeword

    def boom():
        raise RuntimeError("no microphone")

    monkeypatch.setattr(wakeword, "_load_oww", boom)
    monkeypatch.setattr(wakeword.time, "sleep", lambda s: None)
    assert wakeword.wait_for_wake_word() is False
    assert audio.wait_for_wake_word() is False


# ------------------------------------------------------------------ 4.3 .env is really loaded
def test_env_file_loads_without_overriding_the_shell(tmp_path):
    from envfile import load_env_file, parse_env_text
    env_file = tmp_path / ".env"
    env_file.write_text("# comment\nSOUNDOS_A=1\nexport SOUNDOS_B='two words'\nSOUNDOS_C=3 # note\nbad line\nSOUNDOS_KEEP=file\n")
    environ = {"SOUNDOS_KEEP": "shell"}
    applied = load_env_file(env_file, environ)
    assert environ == {"SOUNDOS_KEEP": "shell", "SOUNDOS_A": "1", "SOUNDOS_B": "two words", "SOUNDOS_C": "3"}
    assert sorted(applied) == ["SOUNDOS_A", "SOUNDOS_B", "SOUNDOS_C"]
    assert parse_env_text("1BAD=x\nOK_1=y") == {"OK_1": "y"}
    assert load_env_file(tmp_path / "missing.env", {}) == []
