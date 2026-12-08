"""
audio - Sound OS audio capture and wake-word module (Role 1: Abram).

Public API (CONTRACT.md Rule 1: neither function ever raises):

    wait_for_wake_word() -> bool
        Blocks until the wake word is heard. Falls back to a loud sound or the
        Enter key when no wake-word model is configured.
        Returns True if activation confirmed, False if listener failed.

    record_utterance(max_seconds: float = 6.0) -> str
        Records speech until ~1 s of silence (or max_seconds) and returns the
        absolute path of a 16 kHz / 16-bit / mono WAV file ("" only if even
        writing a fallback file failed).

    record_wake_clip(max_seconds: float = 1.4, silence_seconds: float = 0.22) -> str
        Fast clip recorder optimized for wake phrase detection. Never raises.

    get_pending_command() -> Optional[str]
        Retrieve and clear any pre-captured direct command heard during wake detection.

    get_pending_audio() -> Optional[np.ndarray]
        The audio behind get_pending_command() (or None).
"""

import logging
import sys
from typing import Optional

# Configure module logger
_logger = logging.getLogger(__name__)
_logger.addHandler(logging.NullHandler())  # No output by default; apps configure handlers


def _log(msg: str, level: int = logging.DEBUG) -> None:
    """Log a message at the given level. Uses stderr fallback if no handlers configured."""
    try:
        _logger.log(level, msg)
    except Exception:
        try:
            print(f"[audio] {msg}", file=sys.stderr)
        except Exception:
            pass


def wait_for_wake_word() -> bool:
    """Block until the wake word is heard. Never raises.

    Returns:
        True  = activation confirmed (wake word, direct command, or Enter).
        False = the listener failed (the error is printed); the caller must NOT
                continue as if Dave was called.
    """
    try:
        from .wakeword import wait_for_wake_word as _impl
        result = _impl()
        return result is not False  # old implementations returned None = success
    except Exception as exc:
        _log(f"wait_for_wake_word error: {exc}", logging.ERROR)
        return False


def record_utterance(max_seconds: float = 6.0) -> str:
    """Record one utterance to a temp WAV (16 kHz mono) and return its path.

    Args:
        max_seconds: Maximum recording duration.

    Returns:
        Absolute path to the WAV file, or "" on failure.
    """
    try:
        from .recorder import record_utterance as _impl
        return _impl(max_seconds)
    except Exception as exc:
        _log(f"record_utterance error: {exc}", logging.ERROR)
        return ""


def record_wake_clip(max_seconds: float = 1.4, silence_seconds: float = 0.22) -> str:
    """Fast clip recorder optimized for wake phrase detection. Never raises.

    Args:
        max_seconds: Maximum recording duration.
        silence_seconds: Silence timeout for end of speech.

    Returns:
        Absolute path to the WAV file, or "" on failure.
    """
    try:
        from .recorder import record_wake_clip as _impl
        return _impl(max_seconds, silence_seconds)
    except Exception as exc:
        _log(f"record_wake_clip error: {exc}", logging.ERROR)
        return ""


def get_pending_command() -> Optional[str]:
    """Retrieve and clear any pre-captured direct command heard during wake detection.

    Returns:
        The command string, or None if nothing pending or on error.
    """
    try:
        from .wakeword import get_pending_command as _impl
        return _impl()
    except Exception as exc:
        _log(f"get_pending_command error: {exc}", logging.ERROR)
        return None


def get_pending_audio():
    """The audio behind get_pending_command() (or None)."""
    try:
        from .wakeword import get_pending_audio as _impl
        return _impl()
    except Exception as exc:
        _log(f"get_pending_audio error: {exc}", logging.ERROR)
        return None


def get_pending_meta() -> Optional[dict]:
    """Retrieve and clear STT metadata (lang, confidence) for get_pending_command(), or None."""
    try:
        from .wakeword import get_pending_meta as _impl
        return _impl()
    except Exception as exc:
        _log(f"get_pending_meta error: {exc}", logging.ERROR)
        return None


__all__ = [
    "wait_for_wake_word",
    "record_utterance",
    "record_wake_clip",
    "get_pending_command",
    "get_pending_audio",
    "get_pending_meta",
]
