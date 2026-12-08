"""
Sound OS - Safety Layer Module (Owner: Antonius)
Interface Contract: CONTRACT.md v1.0
Entry point: check(parsed: dict) -> dict
Output: {"decision": "allow" | "confirm" | "block", "message": str}
"""
import json
import secrets
import threading
import time
from typing import Dict, Any, Optional, Callable
from .safety_layer import SafetyLayer, YES_WORDS, NO_WORDS

DANGEROUS = {"shutdown", "delete_file", "restart", "logout", "empty_trash"}

_safety_instance: Optional[SafetyLayer] = None


def get_safety_layer() -> SafetyLayer:
    """Singleton getter for the SafetyLayer instance."""
    global _safety_instance
    if _safety_instance is None:
        _safety_instance = SafetyLayer()
    return _safety_instance


def check(
    parsed: Dict[str, Any],
    speak_fn: Optional[Callable[[str, str], None]] = None,
    update_state_fn: Optional[Callable[[str, Optional[str]], None]] = None,
    listen_yes_no_fn: Optional[Callable[[float], Optional[str]]] = None,
) -> Dict[str, Any]:
    """
    Evaluates parsed intent against the allowlist and safety rules.
    Fulfills CONTRACT.md specification:
        check(parsed) -> {"decision": "allow" | "confirm" | "block", "message": str}
    Never raises exceptions.
    """
    try:
        safety = get_safety_layer()
        return safety.check(
            parsed_command=parsed,
            speak_fn=speak_fn,
            update_state_fn=update_state_fn,
            listen_yes_no_fn=listen_yes_no_fn,
        )
    except Exception as exc:
        lang = parsed.get("lang", "en") if isinstance(parsed, dict) else "en"
        msg = f"Safety check error: {exc}" if lang == "en" else f"خطأ في فحص الأمان: {exc}"
        return {
            "decision": "block",
            "message": msg,
            "approved": False,
            "reason": str(exc),
            "command": parsed if isinstance(parsed, dict) else {},
        }


def notify_confirmed(intent: str) -> None:
    """Notify safety layer that user confirmed dangerous intent, activating cooldown."""
    try:
        get_safety_layer().notify_confirmed(intent)
    except Exception:
        pass


_APPROVAL_LOCK = threading.Lock()
_APPROVAL_TOKENS: Dict[str, tuple] = {}


def _canonical_params(params: Optional[Dict[str, Any]]) -> str:
    return json.dumps(params or {}, sort_keys=True, ensure_ascii=False)


def issue_approval_token(intent: str, params: Optional[Dict[str, Any]] = None, ttl: float = 15.0) -> str:
    """Issue a single-use, short-lived, intent+params-bound approval token for dangerous actions."""
    token = secrets.token_urlsafe(24)
    now = time.monotonic()
    with _APPROVAL_LOCK:
        expired = [k for k, (_, _, exp) in _APPROVAL_TOKENS.items() if exp <= now]
        for k in expired:
            _APPROVAL_TOKENS.pop(k, None)
        _APPROVAL_TOKENS[token] = (str(intent or ""), _canonical_params(params), now + max(1.0, float(ttl)))
    return token


def consume_approval_token(token: Optional[str], intent: str, params: Optional[Dict[str, Any]] = None) -> bool:
    """Verify and consume an approval token. Returns True only for valid, unexpired, matching tokens."""
    if not isinstance(token, str) or not token:
        return False
    now = time.monotonic()
    with _APPROVAL_LOCK:
        entry = _APPROVAL_TOKENS.pop(token, None)
    if entry is None:
        return False
    tok_intent, tok_params, exp = entry
    if exp <= now:
        return False
    return tok_intent == str(intent or "") and tok_params == _canonical_params(params)


__all__ = [
    "check", "notify_confirmed", "issue_approval_token", "consume_approval_token",
    "SafetyLayer", "DANGEROUS", "YES_WORDS", "NO_WORDS", "get_safety_layer",
]
