"""
Sound OS - Command Executor Module (Owner: Yassin)
Interface Contract: CONTRACT.md v1.0
Entry point: execute(command: dict) -> dict
Output: {"success": bool, "message": str}
"""
import json
import logging
import os
import re
import threading
import time
import urllib.parse
import uuid
from pathlib import Path
from typing import Dict, Any, Tuple

from executor import actions

logger = logging.getLogger("soundos.executor")

# CONTRACT.md §7: executor must complete under 1 second
_MAX_EXECUTION_SECS = 1.0
_SUB_COMMAND_TIMEOUT = 0.85  # sub-commands must complete within this

CONFIG_PATH = Path(__file__).parent / "apps.json"
_SAFE_BINARY = re.compile(r"[a-z0-9][a-z0-9._+-]{0,40}")

def _load_app_config(path: Path) -> Dict[str, Any]:
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and isinstance(data.get("apps"), dict):
            if not isinstance(data.get("folders"), dict):
                data["folders"] = {}
            return data
    except Exception:
        pass
    return {"apps": {}, "folders": {}}


APP_CONFIG = _load_app_config(CONFIG_PATH)


_POLICY_CACHE = None
_POLICY_LOCK = threading.Lock()
ALLOWLIST_PATH = Path(__file__).resolve().parent.parent / "safety" / "allowlist.json"


def reload_allowlist() -> bool:
    """Clear cached allowlist policy and reload from disk. Returns True on valid load."""
    global _POLICY_CACHE
    with _POLICY_LOCK:
        _POLICY_CACHE = None
    return _allowlist_policy()[3]


def _allowlist_policy() -> Tuple[set, set, set, bool]:
    """Load (allowed_apps, blocked_apps, blocked_intents, ok) from safety/allowlist.json.
    Never caches a failed load (F-08) and fails closed on missing/invalid config (F-03)."""
    global _POLICY_CACHE
    with _POLICY_LOCK:
        if _POLICY_CACHE is not None:
            return _POLICY_CACHE
        try:
            with open(ALLOWLIST_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                raise ValueError("allowlist.json root must be a JSON object")
            policy = (
                {str(a).strip().lower() for a in data.get("allowed_apps", [])},
                {str(a).strip().lower() for a in data.get("blocked_apps", [])},
                {str(i).strip() for i in data.get("blocked_intents", [])},
                True,
            )
            _POLICY_CACHE = policy
            return policy
        except Exception as exc:
            logger.error("Failed to load allowlist policy (%s): %s", ALLOWLIST_PATH, exc)
            return (set(), set(), set(), False)


def _allowed_app_names() -> set:
    """Lower-cased `allowed_apps` of safety/allowlist.json."""
    return _allowlist_policy()[0]


def _blocked_app_names() -> set:
    return _allowlist_policy()[1]


def _blocked_intents() -> set:
    return _allowlist_policy()[2]


def _is_app_permitted(requested: str, canonical: str) -> bool:
    allowed, blocked, _, ok = _allowlist_policy()
    if not ok or not allowed:
        return False
    if requested in blocked or canonical in blocked:
        return False
    return canonical in allowed and (requested == canonical or requested in allowed)


def _find_app(app_name: str) -> Tuple[str, Dict[str, Any]] | None:
    """Finds app config by canonical name or alias (Arabic/English), enforcing safety allowlist/blocklist."""
    if not app_name:
        return None
    app_clean = app_name.strip().lower()
    allowed_set, blocked_set, _, policy_ok = _allowlist_policy()
    if not policy_ok or not allowed_set or app_clean in blocked_set:
        return None

    # Exact canonical match
    apps = APP_CONFIG.get("apps", {})
    if app_clean in apps:
        return (app_clean, apps[app_clean]) if _is_app_permitted(app_clean, app_clean) else None

    # Search in aliases
    for canonical, details in apps.items():
        aliases = [a.lower() for a in details.get("aliases", [])]
        if app_clean in aliases:
            return (canonical, details) if _is_app_permitted(app_clean, canonical) else None

    # Fallback: run the name as a program (needed for allowlisted apps such as "telegram") but ONLY if it
    # looks like a plain program name. No path ("/x/y"), no flag ("--help"), no spaces: defense in depth in
    # case execute() is ever called without the safety layer in front of it.
    if app_clean in _allowed_app_names():       # same allowlist as the Safety layer (safety/allowlist.json)
        if not _SAFE_BINARY.fullmatch(app_clean):
            return None
        if app_clean == "telegram":
            return app_clean, {
                "cmd": ["telegram-desktop"],
                "fallback_cmds": [["telegram-desktop"], ["Telegram"], ["telegram"]],
                "process": "telegram-desktop",
                "process_fallbacks": ["Telegram", "telegram"],
                "aliases": [app_clean],
            }
        return app_clean, {
            "cmd": [app_clean],
            "process": app_clean,
            "aliases": [app_clean]
        }
    discovered = actions.discover_desktop_app(app_clean)
    if discovered and discovered["process"].lower() not in _blocked_app_names():
        return app_clean, discovered
    return None


def _resolve_folder(folder_name: str) -> str:
    """Maps folder name or alias to directory path string. Returns "" for an unsafe custom name."""
    folder_clean = (folder_name or "").strip().lower()
    folders = APP_CONFIG.get("folders", {})
    if folder_clean in folders:
        return folders[folder_clean]
    if not folder_clean:
        return "~"
    # Custom name -> a sub-folder of home. Never a path that climbs out of it.
    if ".." in folder_clean or "/" in folder_clean or "\\" in folder_clean or os.path.isabs(folder_clean) \
            or folder_clean.startswith("~"):
        return ""
    return f"~/{folder_name.strip()}"


def _validate_params(intent: str, params: dict, lang: str) -> Tuple[bool, str]:
    """
    Strict per-intent input validation.
    Returns (is_valid, error_message).
    """
    if not isinstance(params, dict):
        return False, "Invalid params: must be object." if lang == "en" else "معاملات غير صالحة: يجب أن تكون كائناً."

    # Per-intent validation rules
    if intent == "open_app":
        app = params.get("app")
        if not app or not isinstance(app, str) or not app.strip():
            return False, "Missing or invalid 'app' parameter (string required)." if lang == "en" else "معامل 'app' مفقود أو غير صالح (مطلوب نص)."

    elif intent == "close_app":
        app = params.get("app")
        if app is not None and (not isinstance(app, str) or not app.strip()):
            return False, "Invalid 'app' parameter (string required if provided)." if lang == "en" else "معامل 'app' غير صالح (مطلوب نص إن وجد)."

    elif intent == "web_search":
        query = params.get("query")
        if not query or not isinstance(query, str) or not query.strip():
            return False, "Missing or invalid 'query' parameter (non-empty string required)." if lang == "en" else "معامل 'query' مفقود أو غير صالح (مطلوب نص غير فارغ)."

    elif intent == "create_file":
        name = params.get("name")
        if name is not None:
            if not isinstance(name, str):
                return False, "Invalid 'name' parameter (string required)." if lang == "en" else "معامل 'name' غير صالح (مطلوب نص)."
            # Path traversal check (also done in action, but defense in depth)
            if "/" in name or "\\" in name or ".." in name or os.path.isabs(name):
                return False, "Invalid filename: path traversal is not permitted." if lang == "en" else "اسم ملف غير صالح: غير مسموح بالمسارات المتداخلة."

    elif intent == "delete_file":
        name = params.get("name")
        if not name or not isinstance(name, str) or not name.strip():
            return False, "Missing or invalid 'name' parameter (non-empty string required)." if lang == "en" else "معامل 'name' مفقود أو غير صالح (مطلوب نص غير فارغ)."
        if "/" in name or "\\" in name or ".." in name or os.path.isabs(name):
            return False, "Invalid filename: path traversal is not permitted." if lang == "en" else "اسم ملف غير صالح: غير مسموح بالمسارات المتداخلة."

    elif intent == "open_folder":
        folder = params.get("folder")
        if folder is not None and (not isinstance(folder, str) or not folder.strip()):
            return False, "Invalid 'folder' parameter (string required if provided)." if lang == "en" else "معامل 'folder' غير صالح (مطلوب نص إن وجد)."

    elif intent == "play_media":
        query = params.get("query")
        if query is not None and (not isinstance(query, str)):
            return False, "Invalid 'query' parameter (string required if provided)." if lang == "en" else "معامل 'query' غير صالح (مطلوب نص إن وجد)."

    elif intent == "send_message":
        recipient = params.get("recipient")
        message = params.get("message")
        if recipient is not None and (not isinstance(recipient, str)):
            return False, "Invalid 'recipient' parameter (string required if provided)." if lang == "en" else "معامل 'recipient' غير صالح (مطلوب نص إن وجد)."
        if message is not None and (not isinstance(message, str)):
            return False, "Invalid 'message' parameter (string required if provided)." if lang == "en" else "معامل 'message' غير صالح (مطلوب نص إن وجد)."

    elif intent in ("wifi_toggle", "bluetooth_toggle"):
        state = params.get("state")
        if state is not None and str(state).strip().lower() not in ("on", "off", "status"):
            return False, "Invalid 'state' parameter (must be on, off, or status)."

    elif intent in ("set_volume", "set_brightness"):
        try:
            lvl = int(params.get("level"))
            if lvl < 0 or lvl > 100:
                return False, "Level must be between 0 and 100."
        except (TypeError, ValueError):
            return False, "Invalid or missing 'level' parameter."

    elif intent == "media_control":
        if str(params.get("action") or "").strip().lower() not in ("play_pause", "next", "previous", "stop"):
            return False, "Invalid 'action' for media_control."

    elif intent == "window_control":
        if str(params.get("action") or "").strip().lower() not in ("minimize", "maximize", "switch", "show_desktop"):
            return False, "Invalid 'action' for window_control."

    elif intent == "take_note":
        if not str(params.get("text") or "").strip():
            return False, "Missing or invalid 'text' for take_note."

    elif intent == "set_timer":
        try:
            secs = int(params.get("seconds"))
            if secs <= 0 or secs > 86400:
                return False, "Timer seconds must be between 1 and 86400."
        except (TypeError, ValueError):
            return False, "Invalid or missing 'seconds' for set_timer."

    elif intent == "find_file":
        q = str(params.get("query") or "").strip()
        if not q or "/" in q or "\\" in q or ".." in q:
            return False, "Invalid 'query' for find_file."

    elif intent in (
        "volume_up", "volume_down", "mute", "unmute",
        "brightness_up", "brightness_down", "shutdown", "restart",
        "sleep", "lock_screen", "logout", "screenshot",
        "get_time", "get_battery", "system_status", "empty_trash", "exit_app",
    ):
        # These intents accept empty params - no validation needed
        pass

    else:
        # Unknown intent - will be caught by dispatch table
        pass

    return True, ""


# ---------------------------------------------------------------------------
# Handlers for Dispatch Table
# ---------------------------------------------------------------------------
def _handle_open_app(params: dict, lang: str, dry_run: bool) -> Tuple[bool, str]:
    app_name = (params.get("app") or "").strip()
    if not app_name:
        msg = "No application specified." if lang == "en" else "لم يتم تحديد التطبيق."
        return False, msg

    app_info = _find_app(app_name)
    if not app_info:
        msg = f"Unknown application: '{app_name}'" if lang == "en" else f"تطبيق غير معروف: '{app_name}'"
        return False, msg

    canonical, cfg = app_info
    if dry_run:
        msg = f"[DRY-RUN] Opening {canonical}" if lang == "en" else f"[تجربة] فتح تطبيق {canonical}"
        return True, msg

    if canonical == "files":                       # "xdg-open ." would open the default *directory handler* (an editor?)
        ok, err = actions.open_directory("~")
    else:
        ok, err = actions.launch_app(cfg)
    if ok:
        if "Focused" in err:
            msg = f"Focused {canonical}." if lang == "en" else f"تم إظهار {canonical}."
        elif "already" in err:
            msg = f"{canonical} is already open." if lang == "en" else f"{canonical} مفتوح بالفعل."
        else:
            msg = f"Opened {canonical}." if lang == "en" else f"تم فتح {canonical}."
    else:
        msg = f"Failed to open {canonical}: {err}" if lang == "en" else f"فشل فتح {canonical}: {err}"
    return ok, msg


def _handle_close_app(params: dict, lang: str, dry_run: bool) -> Tuple[bool, str]:
    app_name = (params.get("app") or "").strip()
    if not app_name:
        app_name = "current"

    app_info = _find_app(app_name)
    if not app_info:
        msg = f"Unknown application: '{app_name}'" if lang == "en" else f"تطبيق غير معروف: '{app_name}'"
        return False, msg

    canonical, cfg = app_info
    if dry_run:
        if canonical == "current":
            msg = "[DRY-RUN] Closing active window." if lang == "en" else "[تجربة] إغلاق النافذة الحالية."
        else:
            msg = f"[DRY-RUN] Closing {canonical}" if lang == "en" else f"[تجربة] إغلاق تطبيق {canonical}"
        return True, msg

    ok, err = actions.terminate_app(cfg)
    if ok:
        if canonical == "current":
            msg = "Closed active application." if lang == "en" else "تم إغلاق التطبيق الحالي."
        else:
            msg = f"Closed {canonical}." if lang == "en" else f"تم إغلاق {canonical}."
    else:
        if canonical == "current":
            msg = "Could not close active application: no running window or app found." if lang == "en" else "تعذر إغلاق التطبيق الحالي: لم يتم العثور على نافذة أو تطبيق مفتوح."
        else:
            msg = f"Could not close {canonical}: {err}" if lang == "en" else f"تعذر إغلاق {canonical}: {err}"
    return ok, msg


def _handle_volume_up(params: dict, lang: str, dry_run: bool) -> Tuple[bool, str]:
    if dry_run:
        return True, "[DRY-RUN] Volume increased." if lang == "en" else "[تجربة] تم رفع الصوت."
    ok, err = actions.adjust_volume("up")
    msg = ("Volume increased." if ok else f"Volume error: {err}") if lang == "en" else ("تم رفع الصوت." if ok else f"خطأ في الصوت: {err}")
    return ok, msg


def _handle_volume_down(params: dict, lang: str, dry_run: bool) -> Tuple[bool, str]:
    if dry_run:
        return True, "[DRY-RUN] Volume decreased." if lang == "en" else "[تجربة] تم خفض الصوت."
    ok, err = actions.adjust_volume("down")
    msg = ("Volume decreased." if ok else f"Volume error: {err}") if lang == "en" else ("تم خفض الصوت." if ok else f"خطأ في الصوت: {err}")
    return ok, msg


def _handle_mute(params: dict, lang: str, dry_run: bool) -> Tuple[bool, str]:
    if dry_run:
        return True, "[DRY-RUN] Muted." if lang == "en" else "[تجربة] تم كتم الصوت."
    ok, err = actions.set_mute()
    msg = ("Sound muted." if ok else f"Mute error: {err}") if lang == "en" else ("تم كتم الصوت." if ok else f"خطأ في كتم الصوت: {err}")
    return ok, msg


def _handle_unmute(params: dict, lang: str, dry_run: bool) -> Tuple[bool, str]:
    if dry_run:
        return True, "[DRY-RUN] Unmuted." if lang == "en" else "[تجربة] تم إلغاء كتم الصوت."
    ok, err = actions.set_unmute()
    msg = ("Sound unmuted." if ok else f"Unmute error: {err}") if lang == "en" else ("تم إلغاء كتم الصوت." if ok else f"خطأ في إلغاء كتم الصوت: {err}")
    return ok, msg


def _handle_brightness_up(params: dict, lang: str, dry_run: bool) -> Tuple[bool, str]:
    if dry_run:
        return True, "[DRY-RUN] Brightness increased." if lang == "en" else "[تجربة] زيادة السطوع."
    ok, err = actions.adjust_brightness("up")
    msg = ("Brightness increased." if ok else f"Brightness error: {err}") if lang == "en" else ("تمت زيادة السطوع." if ok else f"خطأ في السطوع: {err}")
    return ok, msg


def _handle_brightness_down(params: dict, lang: str, dry_run: bool) -> Tuple[bool, str]:
    if dry_run:
        return True, "[DRY-RUN] Brightness decreased." if lang == "en" else "[تجربة] خفض السطوع."
    ok, err = actions.adjust_brightness("down")
    msg = ("Brightness decreased." if ok else f"Brightness error: {err}") if lang == "en" else ("تم تقليل السطوع." if ok else f"خطأ في السطوع: {err}")
    return ok, msg


def _handle_open_folder(params: dict, lang: str, dry_run: bool) -> Tuple[bool, str]:
    folder_raw = params.get("folder") or "home"
    target_path = _resolve_folder(folder_raw)
    if not target_path:
        msg = "Invalid folder name." if lang == "en" else "اسم مجلد غير صالح."
        return False, msg
    if dry_run:
        return True, f"[DRY-RUN] Opening folder {target_path}" if lang == "en" else f"[تجربة] فتح مجلد {target_path}"
    ok, err = actions.open_directory(target_path)
    msg = (f"Opened folder." if ok else f"Folder error: {err}") if lang == "en" else ("تم فتح المجلد." if ok else f"خطأ في فتح المجلد: {err}")
    return ok, msg


def _handle_create_file(params: dict, lang: str, dry_run: bool) -> Tuple[bool, str]:
    fname = params.get("name") or "new_file.txt"
    if "/" in fname or "\\" in fname or ".." in fname or os.path.isabs(fname):
        msg = "Invalid filename: path traversal is not permitted." if lang == "en" else "اسم ملف غير صالح: غير مسموح بالمسارات المتداخلة."
        return False, msg
    if dry_run:
        return True, f"[DRY-RUN] Creating file {fname}" if lang == "en" else f"[تجربة] إنشاء ملف {fname}"
    ok, err = actions.create_user_file(fname)
    if ok:
        msg = f"File '{fname}' created." if lang == "en" else f"تم إنشاء الملف '{fname}'."
    else:
        # Translate common error messages
        if "already exists" in err:
            msg = f"File '{fname}' already exists." if lang == "en" else f"الملف '{fname}' موجود بالفعل."
        else:
            msg = f"Create failed: {err}" if lang == "en" else f"فشل إنشاء الملف: {err}"
    return ok, msg


def _handle_delete_file(params: dict, lang: str, dry_run: bool) -> Tuple[bool, str]:
    fname = params.get("name", "")
    if not fname:
        return False, "No file specified." if lang == "en" else "لم يتم تحديد اسم الملف."
    if "/" in fname or "\\" in fname or ".." in fname or os.path.isabs(fname):
        msg = "Invalid filename: path traversal is not permitted." if lang == "en" else "اسم ملف غير صالح: غير مسموح بالمسارات المتداخلة."
        return False, msg
    ok, err = actions.delete_user_file(fname, dry_run=dry_run)
    msg = (f"File '{fname}' deleted." if ok else f"Delete failed: {err}") if lang == "en" else (f"تم حذف الملف '{fname}'." if ok else f"فشل حذف الملف: {err}")
    return ok, msg


def _handle_web_search(params: dict, lang: str, dry_run: bool) -> Tuple[bool, str]:
    query = (params.get("query") or "").strip()
    if not query:
        msg = "Empty search query." if lang == "en" else "استعلام البحث فارغ."
        return False, msg
    is_url = query.startswith(("https://", "http://")) and not any(c.isspace() for c in query)
    site_label = urllib.parse.urlparse(query).netloc.removeprefix("www.") if is_url else query
    if dry_run:
        if is_url:
            return True, f"[DRY-RUN] Opening {site_label} in Firefox" if lang == "en" else f"[تجربة] فتح {site_label} في فايرفوكس"
        return True, f"[DRY-RUN] Searching web for: {query}" if lang == "en" else f"[تجربة] بحث ويب عن: {query}"
    ok, err = actions.search_web(query, budget_sec=_SUB_COMMAND_TIMEOUT)
    if not ok and (err == "offline" or "No internet" in err):
        msg = "No internet connection available." if lang == "en" else "لا يوجد اتصال بالإنترنت حالياً."
        return False, msg
    if is_url:
        msg = (f"Opened {site_label}." if ok else f"Open failed: {err}") if lang == "en" else (f"تم فتح {site_label}." if ok else f"فشل فتح الموقع: {err}")
        return ok, msg
    msg = (f"Searching for '{query}'." if ok else f"Search error: {err}") if lang == "en" else (f"جاري البحث عن '{query}'." if ok else f"خطأ في البحث: {err}")
    return ok, msg


def _handle_play_media(params: dict, lang: str, dry_run: bool) -> Tuple[bool, str]:
    query = (params.get("query") or "").strip()
    if dry_run:
        return True, "[DRY-RUN] Playing media." if lang == "en" else "[تجربة] تشغيل الوسائط."
    ok, err = actions.play_media_content(query, budget_sec=_SUB_COMMAND_TIMEOUT)
    if not ok and (err == "offline" or "No internet" in err):
        msg = "No internet connection to stream media." if lang == "en" else "لا يوجد اتصال بالإنترنت لتشغيل الوسائط."
        return False, msg
    msg = ("Playing media." if ok else f"Media error: {err}") if lang == "en" else ("جاري تشغيل الوسائط." if ok else f"خطأ في الوسائط: {err}")
    return ok, msg


def _handle_shutdown(params: dict, lang: str, dry_run: bool) -> Tuple[bool, str]:
    if dry_run:
        msg = "[DRY-RUN] Shutdown simulated." if lang == "en" else "[تجربة] تم محاكاة إيقاف التشغيل."
        return True, msg
    ok, err = actions.system_shutdown(dry_run=False)
    msg = ("Shutting down system." if ok else f"Shutdown error: {err}") if lang == "en" else ("جاري إيقاف تشغيل الجهاز." if ok else f"خطأ في إيقاف التشغيل: {err}")
    return ok, msg


def _handle_send_message(params: dict, lang: str, dry_run: bool) -> Tuple[bool, str]:
    """Generic send_message handler: open the system mail client or messaging app."""
    recipient = (params.get("recipient") or params.get("contact") or "").strip()
    msg_text = (params.get("message") or params.get("text") or "").strip()
    if dry_run:
        return True, (f"[DRY-RUN] Send message to {recipient or 'contact'}" if lang == "en"
                      else f"[تجربة] إرسال رسالة إلى {recipient or 'جهة الاتصال'}")
    # Open the default messaging app via xdg-open mailto: (works across distros)
    import urllib.parse
    target = f"mailto:{urllib.parse.quote(recipient)}" if recipient else "mailto:"
    if msg_text:
        target += f"?body={urllib.parse.quote(msg_text)}"
    ok, err = actions.launch_app({"cmd": ["xdg-open", target], "process": "", "aliases": []})
    if ok:
        # This only OPENS a draft in the mail app (mailto:); nothing is sent until the user presses Send there.
        msg = (f"Opened a draft for {recipient} in your mail app (not sent yet)." if recipient
               else "Opened your mail app (nothing was sent).") if lang == "en" \
              else (f"فتحت مسودة إلى {recipient} في تطبيق البريد (لم تُرسل بعد)." if recipient
                    else "فتحت تطبيق البريد (لم يتم إرسال أي شيء).")
    else:
        msg = (f"Failed to open messaging app: {err}" if lang == "en"
               else f"فشل فتح تطبيق الرسائل: {err}")
    return ok, msg


def _handle_exit_app(params: dict, lang: str, dry_run: bool) -> Tuple[bool, str]:
    msg = "مع السلامة!" if lang == "ar" else "Goodbye!"
    if dry_run:
        return True, (f"[تجربة] {msg}" if lang == "ar" else f"[DRY-RUN] {msg}")
    return True, msg




def _handle_restart(params: dict, lang: str, dry_run: bool) -> Tuple[bool, str]:
    if dry_run:
        return True, "[DRY-RUN] Restart simulated." if lang == "en" else "[تجربة] تم محاكاة إعادة التشغيل."
    ok, err = actions.system_restart(dry_run=False)
    msg = ("Restarting system." if ok else f"Restart error: {err}") if lang == "en" else ("جاري إعادة تشغيل الجهاز." if ok else f"خطأ في إعادة التشغيل: {err}")
    return ok, msg


def _handle_sleep(params: dict, lang: str, dry_run: bool) -> Tuple[bool, str]:
    if dry_run:
        return True, "[DRY-RUN] Sleep mode simulated." if lang == "en" else "[تجربة] تم محاكاة وضع السكون."
    ok, err = actions.system_sleep(dry_run=False)
    msg = ("Putting system to sleep." if ok else f"Sleep error: {err}") if lang == "en" else ("تم إدخال الجهاز في وضع السكون." if ok else f"خطأ في وضع السكون: {err}")
    return ok, msg


def _handle_lock_screen(params: dict, lang: str, dry_run: bool) -> Tuple[bool, str]:
    if dry_run:
        return True, "[DRY-RUN] Screen lock simulated." if lang == "en" else "[تجربة] تم محاكاة قفل الشاشة."
    ok, err = actions.lock_screen(dry_run=False)
    msg = ("Screen locked." if ok else f"Lock error: {err}") if lang == "en" else ("تم قفل الشاشة." if ok else f"خطأ في قفل الشاشة: {err}")
    return ok, msg


def _handle_logout(params: dict, lang: str, dry_run: bool) -> Tuple[bool, str]:
    if dry_run:
        return True, "[DRY-RUN] Logout simulated." if lang == "en" else "[تجربة] تم محاكاة تسجيل الخروج."
    ok, err = actions.system_logout(dry_run=False)
    msg = ("Logging out." if ok else f"Logout error: {err}") if lang == "en" else ("جاري تسجيل الخروج." if ok else f"خطأ في تسجيل الخروج: {err}")
    return ok, msg


def _handle_screenshot(params: dict, lang: str, dry_run: bool) -> Tuple[bool, str]:
    ok, msg = actions.take_screenshot(dry_run=dry_run)
    if lang == "ar" and ok:
        if dry_run:
            return True, f"[تجربة] تم محاكاة لقطة الشاشة ({msg.split('to ')[-1].rstrip('.')})."
        return True, f"تم حفظ لقطة الشاشة في {msg.split('to ')[-1].rstrip('.')}."
    return ok, msg


def _handle_get_time(params: dict, lang: str, dry_run: bool) -> Tuple[bool, str]:
    return actions.get_current_time_date(lang=lang)


def _handle_get_battery(params: dict, lang: str, dry_run: bool) -> Tuple[bool, str]:
    return actions.get_battery_status(lang=lang)


def _handle_system_status(params: dict, lang: str, dry_run: bool) -> Tuple[bool, str]:
    return actions.get_system_status(lang=lang)


def _handle_wifi_toggle(params: dict, lang: str, dry_run: bool) -> Tuple[bool, str]:
    state = str(params.get("state") or "status").strip().lower()
    return actions.control_wifi(state=state, lang=lang, dry_run=dry_run)


def _handle_bluetooth_toggle(params: dict, lang: str, dry_run: bool) -> Tuple[bool, str]:
    state = str(params.get("state") or "status").strip().lower()
    return actions.control_bluetooth(state=state, lang=lang, dry_run=dry_run)




def _handle_set_volume(params: dict, lang: str, dry_run: bool) -> Tuple[bool, str]:
    return actions.set_volume_level(int(params.get("level", 50)), lang=lang, dry_run=dry_run)


def _handle_set_brightness(params: dict, lang: str, dry_run: bool) -> Tuple[bool, str]:
    return actions.set_brightness_level(int(params.get("level", 70)), lang=lang, dry_run=dry_run)


def _handle_media_control(params: dict, lang: str, dry_run: bool) -> Tuple[bool, str]:
    return actions.control_media(str(params.get("action", "play_pause")), lang=lang, dry_run=dry_run)


def _handle_window_control(params: dict, lang: str, dry_run: bool) -> Tuple[bool, str]:
    return actions.control_window(str(params.get("action", "show_desktop")), lang=lang, dry_run=dry_run)


def _handle_take_note(params: dict, lang: str, dry_run: bool) -> Tuple[bool, str]:
    return actions.save_note(str(params.get("text", "")), lang=lang, dry_run=dry_run)


def _handle_set_timer(params: dict, lang: str, dry_run: bool) -> Tuple[bool, str]:
    return actions.start_timer(
        int(params.get("seconds", 60)),
        label=str(params.get("label") or ""),
        lang=lang,
        dry_run=dry_run,
    )


def _handle_empty_trash(params: dict, lang: str, dry_run: bool) -> Tuple[bool, str]:
    return actions.empty_trash_bin(dry_run=dry_run, lang=lang)


def _handle_find_file(params: dict, lang: str, dry_run: bool) -> Tuple[bool, str]:
    return actions.find_user_files(str(params.get("query", "")), lang=lang)


# ---------------------------------------------------------------------------
# Dispatch Table
# ---------------------------------------------------------------------------
DISPATCH_TABLE = {
    "open_app": _handle_open_app,
    "close_app": _handle_close_app,
    "volume_up": _handle_volume_up,
    "volume_down": _handle_volume_down,
    "mute": _handle_mute,
    "unmute": _handle_unmute,
    "brightness_up": _handle_brightness_up,
    "brightness_down": _handle_brightness_down,
    "open_folder": _handle_open_folder,
    "create_file": _handle_create_file,
    "delete_file": _handle_delete_file,
    "web_search": _handle_web_search,
    "play_media": _handle_play_media,
    "send_message": _handle_send_message,
    "shutdown": _handle_shutdown,
    "exit_app": _handle_exit_app,
    "restart": _handle_restart,
    "sleep": _handle_sleep,
    "lock_screen": _handle_lock_screen,
    "logout": _handle_logout,
    "screenshot": _handle_screenshot,
    "get_time": _handle_get_time,
    "get_battery": _handle_get_battery,
    "system_status": _handle_system_status,
    "wifi_toggle": _handle_wifi_toggle,
    "bluetooth_toggle": _handle_bluetooth_toggle,
    "set_volume": _handle_set_volume,
    "set_brightness": _handle_set_brightness,
    "media_control": _handle_media_control,
    "window_control": _handle_window_control,
    "take_note": _handle_take_note,
    "set_timer": _handle_set_timer,
    "empty_trash": _handle_empty_trash,
    "find_file": _handle_find_file,
}


import queue
import threading
from typing import Callable


_ACTIVE_OPS: set[tuple[str, str]] = set()
_ACTIVE_OPS_LOCK = threading.Lock()
_LAST_META_LOCK = threading.Lock()
_LAST_RESULT_META: dict = {"status": "unknown", "operation_id": ""}


def get_last_result_meta() -> dict:
    """Return structured status and operation_id for the most recent execute() call."""
    with _LAST_META_LOCK:
        return dict(_LAST_RESULT_META)


def _set_last_meta(status: str, operation_id: str) -> None:
    with _LAST_META_LOCK:
        _LAST_RESULT_META["status"] = status
        _LAST_RESULT_META["operation_id"] = operation_id


def _run_with_timeout(
    func: Callable,
    timeout_sec: float,
    *args,
    cancel_event: threading.Event | None = None,
    **kwargs,
) -> Tuple[bool, str]:
    """
    Run a function with a hard timeout using threading.
    Returns (success, result_or_error_message).
    Handler functions return (bool, str) tuples.
    Sets `cancel_event` (when provided) if the deadline expires while the worker is still alive.
    """
    result_queue = queue.Queue()

    def target() -> None:
        """Thread target that executes the handler and puts result in queue."""
        try:
            success, message = func(*args, **kwargs)
            result_queue.put(("success", (success, message)))
        except Exception as exc:
            result_queue.put(("error", str(exc)))

    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    thread.join(timeout=timeout_sec)

    if thread.is_alive():
        if cancel_event is not None:
            cancel_event.set()
        # Timeout exceeded
        return False, "Command execution timed out."  # Will be localized by caller

    try:
        status, result = result_queue.get_nowait()
        if status == "success":
            return result  # result is already (bool, str) tuple from handler
        else:
            return False, f"Execution error: {result}"
    except queue.Empty:
        return False, "Command execution timed out."


def execute(command: dict) -> dict:
    """
    Main entry point for command execution.
    Complies with CONTRACT.md:
    - Never raises exceptions.
    - Honours SOUNDOS_DRY_RUN=1 environment variable.
    - Enforces direct approval on dangerous intents (Slide 7 & 9).
    - Returns format: {"success": bool, "message": str} in the requested lang.
    - Enforces 1-second execution timeout with user-facing error messages (CONTRACT.md §7).
    """
    t0 = time.monotonic()
    op_id = uuid.uuid4().hex[:12]

    def _finish(ok: bool, msg: str, status: str) -> dict:
        _set_last_meta(status, op_id)
        return {"success": bool(ok), "message": msg}

    try:
        if not isinstance(command, dict):
            return _finish(False, "Invalid command format.", "failed")

        intent = command.get("intent")
        raw_params = command.get("params")
        if raw_params is None:
            params = {}
        elif not isinstance(raw_params, dict):
            return _finish(False, "Invalid parameters: Expected a dictionary.", "failed")
        else:
            params = raw_params

        lang = command.get("lang") or "en"
        dry_run = os.getenv("SOUNDOS_DRY_RUN") == "1"

        if intent in _blocked_intents() and not dry_run:
            msg = "مش مسموح." if lang == "ar" else "Not allowed."
            return _finish(False, msg, "failed")

        # Strict per-intent parameter validation (NEW)
        valid, err_msg = _validate_params(intent, params, lang)
        if not valid:
            return _finish(False, err_msg, "failed")

        # Direct approval enforcement for dangerous commands (Slide 7 & 9)
        # Requires a single-use, intent+params-bound approval token from safety.issue_approval_token()
        if intent in ("shutdown", "delete_file", "restart", "logout", "empty_trash") and not dry_run:
            from safety import consume_approval_token
            if not consume_approval_token(command.get("approval_token"), intent, params):
                msg = "Direct approval required for dangerous action." if lang == "en" else "يتطلب هذا الإجراء موافقة صريحة للأمان."
                return _finish(False, msg, "failed")

        handler = DISPATCH_TABLE.get(intent)
        if not handler:
            msg = f"Unknown or unsupported intent: '{intent}'" if lang == "en" else f"أمر غير مدعوم أو غير معروف: '{intent}'"
            return _finish(False, msg, "failed")

        # Execute handler with timeout enforcement
        # A timeout only means "no answer in time": the worker thread is NOT cancelled and the action may still
        # complete, so the message must not claim that it was stopped.
        timeout_msg_en = "Command execution timed out waiting for a result; it may still be running (it was not cancelled)."
        timeout_msg_ar = "انتهت مهلة انتظار النتيجة، وقد يكون الأمر لا يزال يعمل (لم يتم إلغاؤه)."
        timeout_msg = timeout_msg_en if lang == "en" else timeout_msg_ar

        op_key = (str(intent), json.dumps(params, sort_keys=True, ensure_ascii=False))
        with _ACTIVE_OPS_LOCK:
            if op_key in _ACTIVE_OPS:
                busy_msg = (
                    "This command is already running; please wait."
                    if lang == "en"
                    else "هذا الأمر قيد التنفيذ بالفعل؛ انتظر قليلاً."
                )
                return _finish(False, busy_msg, "in_progress")
            _ACTIVE_OPS.add(op_key)

        cancel_event = threading.Event()
        try:
            import inspect
            try:
                sig = inspect.signature(handler)
                accepts_cancel = "cancel_event" in sig.parameters or any(
                    p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
                )
            except (TypeError, ValueError):
                accepts_cancel = False

            def _guarded_run():
                try:
                    if accepts_cancel:
                        return handler(params, lang, dry_run, cancel_event=cancel_event)
                    return handler(params, lang, dry_run)
                finally:
                    with _ACTIVE_OPS_LOCK:
                        _ACTIVE_OPS.discard(op_key)

            success, message = _run_with_timeout(_guarded_run, _MAX_EXECUTION_SECS, cancel_event=cancel_event)
        except Exception:
            with _ACTIVE_OPS_LOCK:
                _ACTIVE_OPS.discard(op_key)
            raise

        if not success and "timed out" in message.lower():
            return _finish(False, timeout_msg, "timeout")

        return _finish(bool(success), message, "success" if success else "failed")

    except Exception as exc:
        # Guarantee: Never crash or raise an unhandled exception
        logger.exception("Unexpected error in execute")
        lang = "en"
        if isinstance(command, dict) and command.get("lang"):
            lang = str(command["lang"])
        err_msg = f"Execution error: {exc}" if lang == "en" else f"خطأ في التنفيذ: {exc}"
        return _finish(False, err_msg, "failed")
    finally:
        elapsed = time.monotonic() - t0
        intent_label = command.get("intent", "?") if isinstance(command, dict) else "?"
        logger.debug("execute(%s) took %.3f s", intent_label, elapsed)
        if elapsed > _MAX_EXECUTION_SECS:
            logger.warning(
                "execute(%s) exceeded 1 s target: %.3f s",
                intent_label, elapsed,
            )
