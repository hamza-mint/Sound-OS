import json
import logging
import logging.handlers
import math
import os
import threading
import time
from typing import Dict, Any, Callable, Optional

# إعداد سجل الأمان (Security Audit Log) مع Log Rotation
LOG_FILE = os.path.join(os.path.dirname(__file__), "security_audit.log")
MAX_LOG_BYTES = 5 * 1024 * 1024  # 5 MB
BACKUP_COUNT = 3

# إعداد RotatingFileHandler لتدوير الملفات تلقائياً
def _setup_logging():
    """Configure security audit log with rotation (5MB max, 3 backups)."""
    logger = logging.getLogger("soundos.safety")
    logger.setLevel(logging.INFO)

    # Avoid duplicate handlers on re-import
    if logger.handlers:
        return logger

    try:
        handler = logging.handlers.RotatingFileHandler(
            LOG_FILE,
            maxBytes=MAX_LOG_BYTES,
            backupCount=BACKUP_COUNT,
            encoding="utf-8",
        )
        handler.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(message)s"))
        logger.addHandler(handler)
    except OSError:  # read-only install folder: log to stderr instead of crashing at import
        logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
        return logging.getLogger("soundos.safety.fallback")

    return logger

logger = _setup_logging()

# كلمات التأكيد والرفض المدعومة بالعامية المصرية والعربية والإنجليزية
YES_WORDS = {
    "نعم", "ايوه", "أيوة", "ايوا", "اه", "آه", "طبعا", "اكيد", "أكيد",
    "موافق", "نفذ", "تمام", "yes", "yeah", "yep", "sure", "confirm", "ok"
}
NO_WORDS = {
    "لا", "لأ", "لأه", "لاء", "مش", "ما", "الغاء", "إلغاء", "كنسل", "وقف", "بلاش",
    "no", "nope", "not", "never", "don't", "dont", "cancel", "stop", "abort"
}

CANONICAL_FOLDERS = {
    "home", "downloads", "documents", "desktop", "pictures", "music", "videos",
    "الرئيسية", "التنزيلات", "التحميلات", "المستندات", "سطح المكتب", "الصور", "الموسيقى", "الفيديوهات"
}


class SafetyLayer:
    """
    Safety Layer (Stage 4 in Sound OS Pipeline):
    Owner: Antonius
    Enforces allowlist, confidence threshold, sandboxing, cooldown, and confirmation.
    Complies with CONTRACT.md v1.0.
    """

    def __init__(self, config_path: Optional[str] = None):
        if config_path is None:
            config_path = os.path.join(os.path.dirname(__file__), "allowlist.json")

        self.config = self._load_config(config_path)
        # STT confidence = Whisper's own probability for the transcript (0..1) or None when unknown.
        # Measured on real clips of a CORRECT "افتح المتصفح": 0.78, 0.68, 0.52 - so a 0.65 gate on every command would
        # reject right commands. The gate therefore applies to DANGEROUS intents only (the user repeats the sentence
        # if it is refused); ordinary commands use `min_confidence_safe` (0 = off until it is calibrated on more clips).
        self.min_confidence: float = float(self.config.get("min_confidence", 0.65))
        self.min_confidence_safe: float = float(self.config.get("min_confidence_safe", 0.0))
        self.confirmation_timeout: float = float(self.config.get("confirmation_timeout_sec", 5.0))
        self.cooldown_seconds: float = float(self.config.get("dangerous_cooldown_sec", 30.0))

        self.safe_intents = set(self.config.get("safe_intents", []))
        self.dangerous_intents = set(self.config.get("dangerous_intents", []))
        self.blocked_intents = set(self.config.get("blocked_intents", []))
        self.allowed_intents = self.safe_intents.union(self.dangerous_intents) - self.blocked_intents
        self.allowed_apps = set(app.lower() for app in self.config.get("allowed_apps", []))
        self.blocked_apps = set(app.lower() for app in self.config.get("blocked_apps", []))

        raw_dirs = self.config.get(
            "safe_directories",
            ["~", "~/Desktop", "~/Documents", "~/Downloads", "~/SoundOS_Files"]
        )
        self.safe_directories = [os.path.realpath(os.path.expanduser(d)) for d in raw_dirs]

        # قاموس لحفظ وقت آخر تنفيذ لكل أمر خطير لتطبيق الـ Cooldown
        self._cooldown_lock = threading.Lock()
        self.last_dangerous_time: Dict[str, float] = {}

    def notify_confirmed(self, intent: str) -> None:
        """Record dangerous command confirmation timestamp to enforce cooldown."""
        if intent in self.dangerous_intents:
            with self._cooldown_lock:
                self.last_dangerous_time[intent] = time.monotonic()
            logger.info(f"COOLDOWN_ACTIVATED | intent={intent} | duration={self.cooldown_seconds}s")

    @staticmethod
    def _load_config(path: str) -> Dict[str, Any]:
        """تحميل إعدادات الأمان من ملف allowlist.json أو استخدام قيم افتراضية آمنة."""
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    return data
            except Exception:
                pass
        return {
            "min_confidence": 0.65,
            "min_confidence_safe": 0.0,
            "confirmation_timeout_sec": 5.0,
            "dangerous_cooldown_sec": 30.0,
            "safe_intents": [
                "open_app", "close_app", "volume_up", "volume_down", "mute", "unmute",
                "brightness_up", "brightness_down", "create_file", "open_folder",
                "web_search", "play_media", "send_message", "exit_app",
                "sleep", "lock_screen", "screenshot", "get_time", "get_battery",
                "wifi_toggle", "bluetooth_toggle",
                "set_volume", "set_brightness", "media_control", "window_control",
                "take_note", "set_timer", "find_file"
            ],
            "dangerous_intents": ["delete_file", "shutdown", "restart", "logout", "empty_trash"],
            "blocked_intents": [],
            "blocked_apps": [
                "rm", "dd", "mkfs", "sudo", "su", "bash", "sh", "chmod",
                "chown", "kill", "pkill", "reboot", "poweroff", "shutdown", "format"
            ],
            "allowed_apps": [
                "firefox", "chrome", "terminal", "files", "calculator", "editor", "vlc", "settings",
                "google-chrome", "gnome-calculator", "kcalc", "nautilus", "thunar", "gedit",
                "mousepad", "code", "gnome-terminal", "xfce4-terminal", "x-terminal-emulator",
                "konsole", "mpv", "xfce4-settings-manager"
            ],
            "safe_directories": [
                "~/Desktop", "~/Documents", "~/Downloads", "~/Music", "~/Pictures", "~/Videos",
                "~/SoundOS_Files", "/tmp/sound_os_workspace"
            ]
        }

    @staticmethod
    def _delete_sandbox_dirs() -> list[str]:
        """Strict sandbox directories allowed for explicit delete_file paths."""
        return [
            os.path.realpath(os.path.expanduser("~/SoundOS_Files")),
            os.path.realpath("/tmp/sound_os_workspace"),
        ]

    @staticmethod
    def _in_created_registry(real_target: str) -> bool:
        base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
        reg_path = os.path.join(base, "soundos", "created_files.json")
        try:
            with open(reg_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, list):
                return False
            created = {os.path.realpath(p) for p in data if isinstance(p, str) and p}
            return real_target in created
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            return False

    def _is_safe_path(self, target_path: str, intent: Optional[str] = None) -> bool:
        """منع ثغرات Path Traversal (مثل ../../etc) وحصر التعامل داخل المجلدات والملفات الآمنة فقط.
        Also resolves symlinks to prevent symlink-based escape attacks."""
        if not target_path or "\x00" in target_path or ".." in target_path or "\\" in target_path:
            return False

        stripped = target_path.strip()
        # 1. الأسماء البسيطة للملفات (تتحقق طبقة التنفيذ من الـ sandbox أو سجل الإنشاء)
        clean_name = os.path.basename(stripped)
        if clean_name == stripped and not os.path.isabs(stripped) and "/" not in stripped and "~" not in stripped:
            return True

        # 2. المجلدات القياسية (canonical folder names)
        if intent != "delete_file" and stripped.lower() in CANONICAL_FOLDERS:
            return True

        # 3. المسارات الكاملة داخل المجلدات الآمنة - resolve symlinks first
        abs_target = os.path.abspath(os.path.expanduser(stripped))
        real_target = os.path.realpath(abs_target)
        if intent == "delete_file":
            if self._in_created_registry(real_target):
                return True
            return any(
                real_target == d or real_target.startswith(d + os.sep)
                for d in self._delete_sandbox_dirs()
            )
        return any(
            real_target == safe_dir or real_target.startswith(safe_dir + os.sep)
            for safe_dir in self.safe_directories
        )

    def _validate_params(self, intent: str, params: Dict[str, Any]) -> tuple[bool, str]:
        """فحص الـ params الخاصة بكل أمر للتأكد من مطابقتها للـ Allowlist."""
        if not isinstance(params, dict):
            return False, "Invalid params structure (must be a JSON object)."

        # 1. فحص اسم البرنامج في أوامر الفتح والإغلاق
        if intent in {"open_app", "close_app"}:
            app = str(params.get("app", "")).strip().lower()
            if not app:
                return False, f"Missing 'app' parameter for intent '{intent}'."
            if app in self.blocked_apps:
                return False, "App is blacklisted/not allowed."
            if app not in self.allowed_apps:
                from executor.actions import discover_desktop_app
                if intent != "open_app" or discover_desktop_app(app) is None:
                    return False, "App is blacklisted/not allowed."

        # 2. فحص المسارات في أوامر الملفات والمجلدات
        elif intent in {"create_file", "delete_file", "open_folder"}:
            raw_path = str(
                params.get("name") or params.get("path") or params.get("folder") or params.get("filename") or ""
            ).strip()

            # create_file قد لا يحتوي على اسم ويأخذ اسماً افتراضياً طبقاً لـ CONTRACT.md
            if not raw_path and intent == "create_file":
                raw_path = "new_file.txt"

            if not raw_path:
                return False, f"Missing name/path parameter for intent '{intent}'."

            if not self._is_safe_path(raw_path, intent=intent):
                return False, "Security violation: Path is outside safe directories."

        elif intent in {"wifi_toggle", "bluetooth_toggle"}:
            state = str(params.get("state", "status")).strip().lower()
            if state not in {"on", "off", "status"}:
                return False, f"Invalid state for '{intent}'."

        elif intent in {"set_volume", "set_brightness"}:
            try:
                lvl = int(params.get("level"))
            except (TypeError, ValueError):
                return False, f"Missing or invalid 'level' parameter for '{intent}'."
            if lvl < 0 or lvl > 100:
                return False, "Level out of range (0..100)."

        elif intent == "media_control":
            if str(params.get("action", "")).strip().lower() not in {"play_pause", "next", "previous", "stop"}:
                return False, "Invalid 'action' for media_control."

        elif intent == "window_control":
            if str(params.get("action", "")).strip().lower() not in {"minimize", "maximize", "switch", "show_desktop"}:
                return False, "Invalid 'action' for window_control."

        elif intent == "take_note":
            note = str(params.get("text", "")).strip()
            if not note or len(note) > 1000:
                return False, "Missing or invalid 'text' for take_note."

        elif intent == "set_timer":
            try:
                secs = int(params.get("seconds"))
            except (TypeError, ValueError):
                return False, "Missing or invalid 'seconds' for set_timer."
            if secs <= 0 or secs > 86400:
                return False, "Timer seconds out of range (1..86400)."

        elif intent == "find_file":
            q = str(params.get("query", "")).strip()
            if not q or ".." in q or "/" in q or "\\" in q:
                return False, "Invalid or unsafe 'query' for find_file."

        return True, "Parameters are valid and safe."

    def _ask_confirmation(
        self,
        intent: str,
        lang: str,
        speak_fn: Optional[Callable[[str, str], None]] = None,
        update_state_fn: Optional[Callable[[str, Optional[str]], None]] = None,
        listen_yes_no_fn: Optional[Callable[[float], Optional[str]]] = None,
    ) -> tuple[bool, str]:
        """طلب تأكيد صوتي من المستخدم خلال 5 ثوانٍ قبل تنفيذ الأوامر الخطيرة."""
        if listen_yes_no_fn is None:
            return False, "Dangerous command blocked: No confirmation handler provided."

        prompt_msg = (
            "You are about to execute a dangerous command. Are you sure?"
            if lang == "en"
            else "أنت على وشك تنفيذ أمر خطير. هل أنت متأكد؟"
        )

        if update_state_fn:
            update_state_fn("waiting_confirmation", prompt_msg)
        if speak_fn:
            speak_fn(prompt_msg, lang)

        t0 = time.monotonic()
        try:
            user_response = listen_yes_no_fn(self.confirmation_timeout)
        except Exception as exc:
            return False, f"Confirmation failed due to listener error: {exc}"

        elapsed = time.monotonic() - t0
        if elapsed > self.confirmation_timeout:
            return False, f"Confirmation timed out ({elapsed:.1f}s > {self.confirmation_timeout:.1f}s)."

        if not user_response:
            return False, "No confirmation heard within 5 seconds. Command cancelled."

        reply = str(user_response).strip().lower()
        import re as _re
        clean_reply = _re.sub(r"[^\w\s\u0621-\u064A']", " ", reply)
        tokens = set(clean_reply.split())

        # رد طويل = ضوضاء أو نص متسرب من الـ STT وليس جواباً: لا يكفي أبداً للموافقة على أمر خطير
        if len(clean_reply.split()) > 4:
            return False, f"Ambiguous confirmation response (too long). Command cancelled for safety."

        # أسبقية لكلمات الرفض والنفي (لو قال: "لأ مش موافق" أو "مش موافق" يرفض فوراً)
        if tokens.intersection(NO_WORDS):
            return False, f"User explicitly rejected dangerous command '{intent}'."

        if tokens.intersection(YES_WORDS):
            return True, f"User confirmed dangerous command '{intent}' within {elapsed:.1f}s."

        return False, "Ambiguous confirmation response. Command cancelled for safety."

    def check(
        self,
        parsed_command: Dict[str, Any],
        speak_fn: Optional[Callable[[str, str], None]] = None,
        update_state_fn: Optional[Callable[[str, Optional[str]], None]] = None,
        listen_yes_no_fn: Optional[Callable[[float], Optional[str]]] = None,
    ) -> Dict[str, Any]:
        """
        الدالة الأساسية لفحص الأمان:
        تستقبل JSON الأمر المفسر وترجع قرار الاعتماد أو الرفض أو طلب التأكيد.
        متوافقة تماماً مع CONTRACT.md v1.0.
        """
        if not isinstance(parsed_command, dict):
            return self._reject({}, "Invalid input: Expected a JSON dictionary.", "block")

        intent = str(parsed_command.get("intent", "")).strip()
        raw_params = parsed_command.get("params")
        if raw_params is None:
            params = {}
        elif not isinstance(raw_params, dict):
            return self._reject(parsed_command, "Invalid parameters: Expected a dictionary.", "block")
        else:
            params = raw_params
        lang = str(parsed_command.get("lang", "en")).strip()
        raw_text = str(parsed_command.get("raw_text", "")).strip()
        raw_conf = parsed_command.get("confidence")
        if raw_conf is None:
            confidence = None
        else:
            try:
                confidence = float(raw_conf)
            except (TypeError, ValueError):
                confidence = None                      # unreadable score = unknown, never "perfect"
            if confidence is not None and (not math.isfinite(confidence) or confidence < 0.0 or confidence > 1.0):
                return self._reject(parsed_command, "Invalid confidence score.", "block")

        # الفلتر 1: حماية من تفعيل كلمة التنشيط بالخطأ (Accidental Wake Word Trigger)
        if "raw_text" in parsed_command and len(raw_text.strip()) < 2:
            msg = "Accidental wake word trigger (empty or noise input)."
            return self._reject(parsed_command, msg, "block")

        # الفلتر 2: حماية من الأوامر المسموعة خطأ (Confidence قليل)
        floor = self.min_confidence if intent in self.dangerous_intents else self.min_confidence_safe
        if confidence is not None and confidence < floor:
            msg = f"Low confidence score ({confidence:.2f} < {floor}). Possible misheard speech."
            return self._reject(parsed_command, msg, "block")

        # الفلتر 3: فحص الـ Intent (unknown أو أمر غير مسجل)
        if intent == "unknown":
            msg = "I did not understand." if lang == "en" else "مفهمتش."
            return self._reject(parsed_command, msg, "block")

        if intent in self.blocked_intents or intent not in self.allowed_intents:
            msg = "مش مسموح." if lang == "ar" else "Not allowed."
            return self._reject(parsed_command, msg, "block")

        # الفلتر 4: فحص سلامة البراميترز والمسارات الآمنة
        valid_params, param_msg = self._validate_params(intent, params)
        if not valid_params:
            if intent in {"open_app", "close_app"} and "blacklisted/not allowed" in param_msg:
                user_msg = "مش مسموح." if lang == "ar" else "Not allowed."
                return self._reject(parsed_command, user_msg, "block")
            return self._reject(parsed_command, param_msg, "block")

        # الفلتر 5 و 6: إجراءات الأوامر الخطيرة (shutdown, delete_file)
        if intent in self.dangerous_intents:
            with self._cooldown_lock:
                now = time.monotonic()
                last_exec = self.last_dangerous_time.get(intent)

                # الفلتر 5: فحص الـ Cooldown
                if last_exec is not None and (now - last_exec) < self.cooldown_seconds:
                    wait_left = int(self.cooldown_seconds - (now - last_exec))
                    msg = f"Cooldown active for dangerous intent '{intent}'. Try again in {wait_left}s."
                    return self._reject(parsed_command, msg, "block")

                # الفلتر 6: التحقق من التأكيد
                # أ) لو تم تمرير listen_yes_no_fn -> تأكيد تفاعلي فوري
                if listen_yes_no_fn is not None:
                    confirmed, confirm_msg = self._ask_confirmation(
                        intent=intent,
                        lang=lang,
                        speak_fn=speak_fn,
                        update_state_fn=update_state_fn,
                        listen_yes_no_fn=listen_yes_no_fn,
                    )
                    if not confirmed:
                        return self._reject(parsed_command, confirm_msg, "block")

                    self.last_dangerous_time[intent] = time.monotonic()
                else:
                    # ب) معيار CONTRACT.md: إرجاع decision="confirm" لـ main.py ليسأل المستخدم
                    if intent == "shutdown":
                        confirm_prompt = "Shut down computer? Yes or no." if lang == "en" else "هل تريد إيقاف تشغيل الكمبيوتر؟"
                    elif intent == "restart":
                        confirm_prompt = "Restart computer? Yes or no." if lang == "en" else "هل تريد إعادة تشغيل الكمبيوتر؟"
                    elif intent == "logout":
                        confirm_prompt = "Log out of your session? Yes or no." if lang == "en" else "هل تريد تسجيل الخروج من الجلسة؟"
                    elif intent == "empty_trash":
                        confirm_prompt = "Empty the trash permanently? Yes or no." if lang == "en" else "هل تريد تفريغ سلة المهملات نهائياً؟"
                    else:
                        confirm_prompt = "Are you sure?" if lang == "en" else "متأكد؟"
                    logger.info(f"CONFIRM_REQUIRED | intent={intent} | prompt='{confirm_prompt}'")
                    return {
                        "decision": "confirm",
                        "message": confirm_prompt,
                        "approved": False,
                        "reason": "Requires confirmation for dangerous command.",
                        "command": parsed_command,
                    }

        # اعتماد الأمر وتجهيز الـ JSON النهائي
        approved_payload = {
            "intent": intent,
            "params": params,
            "lang": lang,
            "raw_text": raw_text,
        }
        logger.info(f"APPROVED | intent={intent} | param_keys={sorted(params.keys())}")

        return {
            "decision": "allow",
            "message": "",
            "approved": True,
            "reason": "Command passed all safety checks.",
            "command": approved_payload,
        }

    @staticmethod
    def _reject(cmd: Dict[str, Any], reason: str, decision: str = "block") -> Dict[str, Any]:
        """تسجيل سبب الرفض في سجل الأمان وإرجاع كائن الرفض بدون تسريب بيانات المستخدم."""
        import re as _re
        intent = cmd.get("intent", "unknown") if isinstance(cmd, dict) else "malformed"
        safe_reason = _re.sub(r"'[^']*'|\"[^\"]*\"|/[^\s]+", "<redacted>", str(reason or ""))
        logger.warning(f"REJECTED | intent={intent} | reason={safe_reason}")
        return {
            "decision": decision,
            "message": reason,
            "approved": False,
            "reason": reason,
            "command": cmd if isinstance(cmd, dict) else {},
        }
