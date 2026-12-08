"""Tests for Jarvis OS Groups 1-4 (parser, safety, LLM containment, and dry-run execution)."""
import pytest

from audio.wakeword import _classify, DIRECT_BLOCKED
from executor import execute, actions, _find_app
from intent_parser import parse
from intent_parser.llm_fallback import _validate
from safety import check


@pytest.mark.parametrize("phrase,intent,expected_params", [
    ("اعمل ريستارت", "restart", {}),
    ("restart computer", "restart", {}),
    ("وضع السكون", "sleep", {}),
    ("put computer to sleep", "sleep", {}),
    ("اقفل الشاشة", "lock_screen", {}),
    ("lock screen", "lock_screen", {}),
    ("تسجيل الخروج", "logout", {}),
    ("log out", "logout", {}),
    ("خد لقطة شاشة", "screenshot", {}),
    ("take a screenshot", "screenshot", {}),
    ("الساعة كام", "get_time", {}),
    ("what time is it", "get_time", {}),
    ("نسبة البطارية", "get_battery", {}),
    ("battery status", "get_battery", {}),
    ("حالة الجهاز", "system_status", {}),
    ("system status", "system_status", {}),
    ("شغل الواي فاي", "wifi_toggle", {"state": "on"}),
    ("turn off wifi", "wifi_toggle", {"state": "off"}),
    ("حالة الواي فاي", "wifi_toggle", {"state": "status"}),
    ("شغل البلوتوث", "bluetooth_toggle", {"state": "on"}),
    ("turn off bluetooth", "bluetooth_toggle", {"state": "off"}),
    ("خلي الصوت 50%", "set_volume", {"level": 50}),
    ("set volume to 80", "set_volume", {"level": 80}),
    ("خلي السطوع 70%", "set_brightness", {"level": 70}),
    ("set brightness to 60", "set_brightness", {"level": 60}),
    ("وقف الأغنية", "media_control", {"action": "play_pause"}),
    ("next track", "media_control", {"action": "next"}),
    ("previous song", "media_control", {"action": "previous"}),
    ("صغر النافذة", "window_control", {"action": "minimize"}),
    ("maximize window", "window_control", {"action": "maximize"}),
    ("show desktop", "window_control", {"action": "show_desktop"}),
    ("سجل ملاحظة اشتري لبن", "take_note", {"text": "اشتري لبن"}),
    ("take a note buy milk", "take_note", {"text": "buy milk"}),
    ("فكرني بعد 5 دقايق", "set_timer", {"seconds": 300, "label": ""}),
    ("set a timer for 10 seconds", "set_timer", {"seconds": 10, "label": ""}),
    ("فرغ سلة المهملات", "empty_trash", {}),
    ("empty trash", "empty_trash", {}),
    ("دور على ملف notes.txt", "find_file", {"query": "notes.txt"}),
    ("find file report.pdf", "find_file", {"query": "report.pdf"}),
    ("تليجرام ديسكتوب", "open_app", {"app": "telegram"}),
])
def test_jarvis_bilingual_parsing(phrase, intent, expected_params):
    out = parse(phrase)
    assert out["intent"] == intent, f"{phrase!r} -> {out}"
    assert out["params"] == expected_params


@pytest.mark.parametrize("dangerous_intent", ["restart", "logout", "empty_trash"])
def test_jarvis_dangerous_intents_require_confirm_and_blocked_from_llm_and_direct(dangerous_intent):
    assert dangerous_intent in DIRECT_BLOCKED
    assert _validate({"intent": dangerous_intent, "params": {}}) is None
    verdict = check({"intent": dangerous_intent, "params": {}, "lang": "en", "raw_text": dangerous_intent})
    assert verdict["decision"] == "confirm"


def test_jarvis_risky_direct_commands_require_wake_word():
    assert _classify("restart computer")[0] == "needs_wake"
    assert _classify("empty trash")[0] == "needs_wake"
    assert _classify("log out")[0] == "needs_wake"


def test_jarvis_dry_run_execution_and_live_info(monkeypatch, tmp_path):
    monkeypatch.setenv("SOUNDOS_DRY_RUN", "1")
    for cmd in [
        {"intent": "restart", "params": {}, "lang": "en"},
        {"intent": "sleep", "params": {}, "lang": "ar"},
        {"intent": "lock_screen", "params": {}, "lang": "en"},
        {"intent": "logout", "params": {}, "lang": "en"},
        {"intent": "screenshot", "params": {}, "lang": "en"},
        {"intent": "wifi_toggle", "params": {"state": "on"}, "lang": "en"},
        {"intent": "bluetooth_toggle", "params": {"state": "off"}, "lang": "ar"},
        {"intent": "set_volume", "params": {"level": 45}, "lang": "en"},
        {"intent": "set_brightness", "params": {"level": 75}, "lang": "ar"},
        {"intent": "media_control", "params": {"action": "next"}, "lang": "en"},
        {"intent": "window_control", "params": {"action": "show_desktop"}, "lang": "en"},
        {"intent": "set_timer", "params": {"seconds": 30, "label": "tea"}, "lang": "en"},
        {"intent": "empty_trash", "params": {}, "lang": "ar"},
    ]:
        res = execute(cmd)
        assert res["success"] is True, f"Failed dry-run for {cmd}: {res}"

    # Read-only device info commands
    for info_intent in ("get_time", "get_battery", "system_status"):
        res = execute({"intent": info_intent, "params": {}, "lang": "ar"})
        assert res["success"] is True and res["message"]

    # Real sandboxed note + find_file
    monkeypatch.delenv("SOUNDOS_DRY_RUN", raising=False)
    monkeypatch.setattr(actions, "SAFE_FILES_DIR", tmp_path / "SoundOS_Files")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    note_res = execute({"intent": "take_note", "params": {"text": "meeting at 5"}, "lang": "en"})
    assert note_res["success"] is True
    assert "meeting at 5" in (tmp_path / "SoundOS_Files" / "notes.md").read_text(encoding="utf-8")

    find_res = execute({"intent": "find_file", "params": {"query": "notes.md"}, "lang": "en"})
    assert find_res["success"] is True and "notes.md" in find_res["message"]


def test_desktop_app_discovery_allows_safe_desktop_and_blocks_shell(monkeypatch):
    monkeypatch.setattr(
        actions,
        "discover_desktop_apps",
        lambda: {"gimp": {"cmd": ["gimp"], "process": "gimp", "aliases": ["gimp"]}},
    )
    assert parse("open gimp") == {"intent": "open_app", "params": {"app": "gimp"}, "lang": "en", "raw_text": "open gimp"}
    assert check(parse("open gimp"))["decision"] == "allow"
    assert _find_app("gimp") is not None
    # Shell/dangerous commands remain blocked
    assert check({"intent": "open_app", "params": {"app": "bash"}, "lang": "en"})["decision"] == "block"
    assert _find_app("python3") is None
