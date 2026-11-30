"""Shared pytest fixtures and offline stubs for Sound OS."""
import pytest


@pytest.fixture
def stub_stt(monkeypatch):
    """Replace stt.transcribe with a deterministic stub (no Whisper/mic needed)."""
    def _set(text: str, lang: str = "ar", confidence: float = 0.92):
        import stt
        monkeypatch.setattr(
            stt,
            "transcribe",
            lambda wav_path, lang_hint=None: {
                "text": text,
                "lang": lang,
                "confidence": confidence,
            },
        )
    return _set


@pytest.fixture
def stub_audio(monkeypatch):
    """Skip microphone capture and return a dummy WAV path."""
    import audio
    monkeypatch.setattr(audio, "wait_for_wake_word", lambda: True)
    monkeypatch.setattr(audio, "record_utterance", lambda max_seconds=6.0: "dummy.wav")


@pytest.fixture
def dry_run_env(monkeypatch):
    """Force SOUNDOS_DRY_RUN=1 so executor never triggers real system actions."""
    monkeypatch.setenv("SOUNDOS_DRY_RUN", "1")
