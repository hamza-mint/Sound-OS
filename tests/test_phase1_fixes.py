"""Regression tests for Phase 1 code-review and integration fixes."""
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import audio
from audio import wakeword
import main as sm
from executor import actions, _find_app
from intent_parser import parse
from safety.safety_layer import SafetyLayer
import stt as stt_module
import ui_tts


def test_listen_utterance_cleans_up_temp_wav_on_success_and_error(tmp_path, monkeypatch):
    wav1 = tmp_path / "utt1.wav"
    wav1.write_bytes(b"RIFF0000WAVE")
    monkeypatch.setattr(sm, "wait_until_silent", lambda: None)
    monkeypatch.setattr(sm, "say_bubble", lambda *a, **k: None)
    monkeypatch.setattr(sm, "record_utterance", lambda: str(wav1))
    monkeypatch.setattr(sm, "transcribe", lambda p: {"text": "volume up", "lang": "en", "confidence": 0.9})

    res = sm.listen_utterance(resolve_open_close=False)
    assert res["text"] == "volume up"
    assert not wav1.exists()

    wav2 = tmp_path / "utt2.wav"
    wav2.write_bytes(b"RIFF0000WAVE")
    monkeypatch.setattr(sm, "record_utterance", lambda: str(wav2))

    def boom(p):
        raise RuntimeError("stt failed")

    monkeypatch.setattr(sm, "transcribe", boom)
    with pytest.raises(RuntimeError):
        sm.listen_utterance(resolve_open_close=False)
    assert not wav2.exists()


def test_pending_meta_preserves_lang_and_confidence():
    wakeword.set_pending("volume up", lang="ar", confidence=0.77)
    meta = audio.get_pending_meta()
    assert meta is not None
    assert meta["lang"] == "ar"
    assert meta["confidence"] == pytest.approx(0.77)
    assert wakeword.consume_pending() == "volume up"
    assert audio.get_pending_meta() is None


def test_stt_transcribe_includes_recovered_flag(monkeypatch):
    class FakeModel:
        last_confidence = 0.88

        def transcribe(self, wav_path, language=None):
            return "garbage", "en"

    monkeypatch.setattr(stt_module, "get_model", lambda: FakeModel())
    monkeypatch.setattr(stt_module, "_recover_transcript", lambda m, p, t, l: ("open firefox", "en"))

    res = stt_module.transcribe("dummy.wav")
    assert res["text"] == "open firefox"
    assert res["recovered"] is True
    assert res["confidence"] is None


def test_safety_blocks_delete_outside_sandbox_before_confirm():
    sl = SafetyLayer()
    res = sl.check({"intent": "delete_file", "params": {"name": "~/Documents/secret.txt"}, "lang": "en"})
    assert res["decision"] == "block"
    assert "outside safe directories" in res["message"]

    # Bare filename still reaches confirm (executor verifies existence/sandbox)
    res_bare = sl.check({"intent": "delete_file", "params": {"name": "demo.txt"}, "lang": "en"})
    assert res_bare["decision"] == "confirm"


def test_run_subcommand_terminates_timed_out_subprocess():
    ok, msg = actions._run_subcommand(
        [sys.executable, "-c", "import time; time.sleep(5)"],
        timeout_sec=0.1,
    )
    assert ok is False
    assert "timed out" in msg.lower()


def test_ask_close_localized_and_compound_partial_success(monkeypatch):
    spoken = []
    monkeypatch.setattr(sm, "speak", lambda text, lang="en": spoken.append((text, lang)))
    monkeypatch.delenv("SOUNDOS_TTS_LANG", raising=False)
    ans = sm._ask_close("firefox", lambda: "نعم", lang="ar")
    assert ans is True
    assert spoken[-1][1] == "ar" and "تقفل" in spoken[-1][0]

    monkeypatch.setattr(sm, "notify", lambda *a, **k: None)
    monkeypatch.setattr(sm, "on_done", lambda *a, **k: None)
    monkeypatch.setattr(sm, "on_heard", lambda *a, **k: None)
    monkeypatch.setattr(
        sm,
        "_execute_single",
        lambda cmd, *a, **k: (
            {"success": True, "message": "Volume increased.", "lang": "en", "tts_lang": "en"}
            if "volume" in cmd.lower()
            else {"success": False, "message": "Unknown intent.", "lang": "en", "tts_lang": "en"}
        ),
    )
    out = sm.handle("volume up and mute", ask_yes_no=None)
    assert out["success"] is False
    assert "Succeeded:" in out["message"] and "Failed:" in out["message"]


def test_ui_tts_records_error_without_raising_and_stop_safe(monkeypatch):
    from ui_tts import dave_voice
    monkeypatch.setattr(dave_voice, "speak", lambda *a, **k: False)
    ui_tts.speak("Hello", "en")
    assert ui_tts.get_last_tts_error() is not None
    ui_tts.stop()


def test_vscode_synced_across_parser_and_executor():
    assert parse("open vs code")["intent"] == "open_app"
    assert parse("open vs code")["params"]["app"] == "code"
    assert parse("افتح في اس كود")["params"]["app"] == "code"
    assert _find_app("code") is not None
