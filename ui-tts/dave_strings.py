"""Dave's own words, in every language he speaks, and a few language helpers.

Edit the texts below freely: this is the only place where Dave's greeting, his click lines
and his "done" / "oops" answers are written. (No windows, no libraries: just text.)

Adding a language: add a block to STRINGS, and a Piper voice for it in
dave_voice.py -> VOICES.
"""

import re

DEFAULT_LANG = "en"

STRINGS = {
    "en": {
        "greeting": "Hi, I'm Dave!\nHow can I help?",
        "done": "Done!",
        "oops": "Oops, that didn't work.",
        "click": ("Hi!", "Need something?", "I'm listening!", "Beep. Boop!"),
        "menu_hi": "Say hi",
        "menu_home": "Send Dave home",
    },
    "ar": {
        "greeting": "أهلاً! أنا ديف.\nكيف أقدر أساعدك؟",
        "done": "تمام!",
        "oops": "عذراً، لم أستطع تنفيذ الأمر.",
        "click": ("أهلاً!", "هل تحتاج شيئاً؟", "أنا أسمعك!", "بيب. بوب!"),
        "menu_hi": "قل مرحباً",
        "menu_home": "أرسل ديف إلى البيت",
    },
}

_ARABIC = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]")
_LATIN = re.compile(r"[A-Za-z]")


def normalize_lang(lang):
    """'ar-EG', 'AR', 'arabic' -> 'ar'; 'en_US' -> 'en'. Anything unknown -> None."""
    if not lang:
        return None
    code = str(lang).strip().lower().replace("_", "-").split("-")[0]
    if code == "arabic":
        code = "ar"
    if code == "english":
        code = "en"
    return code[:2] if code[:2] in STRINGS else None


def detect_language(text, default=DEFAULT_LANG):
    """Guess the language from the letters used: any Arabic script wins, else English.

    This is only a fallback for when the speech recognizer did not say which language it
    heard. Whisper's own language answer is better: pass it in as `lang`.
    """
    text = str(text or "")
    arabic = len(_ARABIC.findall(text))
    latin = len(_LATIN.findall(text))
    if arabic and arabic >= latin * 0.5:      # Arabic text with a few English words is still Arabic
        return "ar"
    if latin:
        return "en"
    return default


def resolve_lang(text, lang):
    """The language to use: the one given, or (for None / 'auto') guessed from the text.
    A language we have no words for is passed through as it is, so the caller can say so."""
    if not lang or str(lang).strip().lower() == "auto":
        return detect_language(text)
    return normalize_lang(lang) or str(lang).strip().lower().replace("_", "-")[:2]


def t(key, lang=None):
    """Dave's text for `key` in `lang` (falls back to English)."""
    block = STRINGS.get(normalize_lang(lang) or DEFAULT_LANG, STRINGS[DEFAULT_LANG])
    return block.get(key, STRINGS[DEFAULT_LANG].get(key, ""))


def is_rtl(text):
    """True if the text should be laid out right to left (it contains Arabic script)."""
    return bool(_ARABIC.search(str(text or "")))
