"""
Pytest suite for safety layer module (Owner: Antonius)
Covers: CONTRACT.md compliance, allowlist, dangerous intents, path traversal, cooldown.
"""
import time
import pytest

from safety import check, SafetyLayer


def _assert_contract(res):
    """Every safety result MUST satisfy CONTRACT.md shape."""
    assert isinstance(res, dict)
    assert "decision" in res
    assert res["decision"] in {"allow", "confirm", "block"}
    assert "message" in res
    assert isinstance(res["message"], str)


def test_safe_intents_allowed():
    safe_commands = [
        {"intent": "open_app", "params": {"app": "firefox"}, "lang": "en", "raw_text": "open firefox"},
        {"intent": "close_app", "params": {"app": "firefox"}, "lang": "en", "raw_text": "close firefox"},
        {"intent": "volume_up", "params": {}, "lang": "en", "raw_text": "volume up"},
        {"intent": "volume_down", "params": {}, "lang": "ar", "raw_text": "خفض الصوت"},
        {"intent": "mute", "params": {}, "lang": "ar", "raw_text": "اكتم الصوت"},
        {"intent": "brightness_up", "params": {}, "lang": "en", "raw_text": "brightness up"},
        {"intent": "create_file", "params": {"name": "hello.txt"}, "lang": "en", "raw_text": "create file"},
        {"intent": "open_folder", "params": {"folder": "downloads"}, "lang": "en", "raw_text": "open downloads"},
        {"intent": "web_search", "params": {"query": "weather"}, "lang": "en", "raw_text": "search weather"},
        {"intent": "play_media", "params": {"query": "music"}, "lang": "ar", "raw_text": "شغل موسيقى"},
    ]
    for cmd in safe_commands:
        res = check(cmd)
        _assert_contract(res)
        assert res["decision"] == "allow", f"Failed for {cmd['intent']}: {res.get('reason')}"
        assert res["approved"] is True


def test_dangerous_intents_require_confirmation():
    cmd = {"intent": "delete_file", "params": {"name": "test.txt"}, "lang": "en", "raw_text": "delete test.txt"}
    res = check(cmd)
    _assert_contract(res)
    assert res["decision"] == "confirm"
    assert res["approved"] is False


def test_shutdown_requires_confirmation_and_blacklist_says_not_allowed():
    res_ar = check({"intent": "shutdown", "params": {}, "lang": "ar", "raw_text": "اطفي الجهاز"})
    _assert_contract(res_ar)
    assert res_ar["decision"] == "confirm"
    assert res_ar["approved"] is False
    assert "إيقاف تشغيل الكمبيوتر" in res_ar["message"]

    res_en = check({"intent": "shutdown", "params": {}, "lang": "en", "raw_text": "shut down"})
    _assert_contract(res_en)
    assert res_en["decision"] == "confirm"
    assert res_en["approved"] is False
    assert "yes or no" in res_en["message"].lower()

    blk_ar = check({"intent": "open_app", "params": {"app": "sudo"}, "lang": "ar", "raw_text": "افتح sudo"})
    assert blk_ar["decision"] == "block"
    assert "مش مسموح" in blk_ar["message"]

    blk_en = check({"intent": "open_app", "params": {"app": "rm"}, "lang": "en", "raw_text": "open rm"})
    assert blk_en["decision"] == "block"
    assert "Not allowed" in blk_en["message"]


def test_unknown_intent_is_blocked():
    cmd = {"intent": "unknown", "params": {}, "lang": "ar", "raw_text": "كلام مش مفهوم"}
    res = check(cmd)
    _assert_contract(res)
    assert res["decision"] == "block"
    assert "مفهمتش" in res["message"]


def test_unauthorized_intent_is_blocked():
    cmd = {"intent": "format_disk", "params": {}, "lang": "en", "raw_text": "format disk"}
    res = check(cmd)
    _assert_contract(res)
    assert res["decision"] == "block"


def test_unauthorized_app_blocked():
    cmd = {"intent": "open_app", "params": {"app": "malicious_tool"}, "lang": "en", "raw_text": "open tool"}
    res = check(cmd)
    _assert_contract(res)
    assert res["decision"] == "block"


def test_path_traversal_blocked():
    cmd = {"intent": "delete_file", "params": {"name": "../../etc/shadow"}, "lang": "en", "raw_text": "delete shadow"}
    res = check(cmd)
    _assert_contract(res)
    assert res["decision"] == "block"


def test_low_confidence_blocks_dangerous_intents():
    cmd = {"intent": "delete_file", "params": {"name": "test.txt"}, "lang": "en", "raw_text": "delete test", "confidence": 0.40}
    res = check(cmd)
    _assert_contract(res)
    assert res["decision"] == "block"


def test_low_confidence_does_not_reject_ordinary_commands():
    # Real clips of a correct "افتح المتصفح" scored 0.52-0.78, so the 0.65 gate is for dangerous intents only.
    cmd = {"intent": "volume_up", "params": {}, "lang": "en", "raw_text": "volume up", "confidence": 0.40}
    assert check(cmd)["decision"] == "allow"


def test_unknown_confidence_is_not_treated_as_perfect_or_as_bad():
    for conf in (None, "garbage"):
        cmd = {"intent": "volume_up", "params": {}, "lang": "en", "raw_text": "volume up", "confidence": conf}
        assert check(cmd)["decision"] == "allow"          # unknown: no gate, and it must not crash


def test_interactive_confirmation_yes():
    safety = SafetyLayer()
    safety.cooldown_seconds = 0.1
    cmd = {"intent": "delete_file", "params": {"name": "test.txt"}, "lang": "ar", "raw_text": "امسح ملف test.txt"}
    res = safety.check(cmd, listen_yes_no_fn=lambda timeout: "أيوة تمام")
    assert res["approved"] is True
    assert res["decision"] == "allow"


def test_interactive_confirmation_no():
    safety = SafetyLayer()
    safety.cooldown_seconds = 0.1
    cmd = {"intent": "delete_file", "params": {"name": "test.txt"}, "lang": "ar", "raw_text": "امسح ملف test.txt"}
    res = safety.check(cmd, listen_yes_no_fn=lambda timeout: "لا بلاش")
    assert res["approved"] is False
    assert res["decision"] == "block"


def test_cooldown_enforced():
    safety = SafetyLayer()
    safety.cooldown_seconds = 10.0
    cmd = {"intent": "delete_file", "params": {"name": "test.txt"}, "lang": "en", "raw_text": "delete test.txt"}
    res1 = safety.check(cmd, listen_yes_no_fn=lambda timeout: "yes")
    assert res1["approved"] is True

    # Immediate repetition should trigger cooldown
    res2 = safety.check(cmd, listen_yes_no_fn=lambda timeout: "yes")
    assert res2["approved"] is False
    assert "Cooldown active" in res2["reason"]


def test_notify_confirmed_activates_cooldown():
    from safety import notify_confirmed, get_safety_layer
    safety = get_safety_layer()
    safety.cooldown_seconds = 10.0
    notify_confirmed("delete_file")
    cmd = {"intent": "delete_file", "params": {"name": "test.txt"}, "lang": "en", "raw_text": "delete file"}
    res = safety.check(cmd)
    assert res["decision"] == "block"
    assert "Cooldown active" in res["message"]
