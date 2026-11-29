"""
audio - Sound OS audio capture and wake-word module (Role 1: Abram).

Public API (CONTRACT.md Rule 1: neither function ever raises):

    wait_for_wake_word() -> None
        Blocks until the wake word is heard. Falls back to a loud sound or the
        Enter key when no wake-word model is configured.

    record_utterance(max_seconds: float = 6.0) -> str
        Records speech until ~1 s of silence (or max_seconds) and returns the
        absolute path of a 16 kHz / 16-bit / mono WAV file ("" only if even
        writing a fallback file failed).
"""

import sys


def wait_for_wake_word() -> bool:
    """Block until the wake word is heard. Never raises.

    True  = activation confirmed (wake word, direct command, or Enter).
    False = the listener failed (the error is printed); the caller must NOT continue as if Dave was called."""
    try:
        from .wakeword import wait_for_wake_word as _impl
        result = _impl()
        return result is not False          # old implementations returned None = success
    except Exception as exc:
        try:
            print(f"[audio] wait_for_wake_word error: {exc}", file=sys.stderr)
        except Exception:
            pass
        return False


def record_utterance(max_seconds: float = 6.0) -> str:
    """Record one utterance to a temp WAV (16 kHz mono) and return its path."""
    try:
        from .recorder import record_utterance as _impl
        return _impl(max_seconds)
    except Exception as exc:
        try:
            print(f"[audio] record_utterance error: {exc}", file=sys.stderr)
        except Exception:
            pass
        return ""


def record_wake_clip(max_seconds: float = 1.4, silence_seconds: float = 0.22) -> str:
    """Fast clip recorder optimized for wake phrase detection. Never raises."""
    try:
        from .recorder import record_wake_clip as _impl
        return _impl(max_seconds, silence_seconds)
    except Exception as exc:
        try:
            print(f"[audio] record_wake_clip error: {exc}", file=sys.stderr)
        except Exception:
            pass
        return ""


def get_pending_command():
    """Retrieve and clear any pre-captured direct command heard during wake detection."""
    try:
        from .wakeword import get_pending_command as _impl
        return _impl()
    except Exception:
        return None


def get_pending_audio():
    """The audio behind get_pending_command() (or None)."""
    try:
        from .wakeword import get_pending_audio as _impl
        return _impl()
    except Exception:
        return None


__all__ = ["wait_for_wake_word", "record_utterance", "record_wake_clip", "get_pending_command", "get_pending_audio"]
