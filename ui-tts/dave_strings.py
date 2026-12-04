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
        "color_set": "{name} Dave!",
        "color_names": {"white": "White", "black": "Black", "green": "Green", "purple": "Purple", "grey": "Grey"},
    },
    "ar": {
        "greeting": "أهلاً! أنا ديف.\nكيف أقدر أساعدك؟",
        "done": "تمام!",
        "oops": "عذراً، لم أستطع تنفيذ الأمر.",
        "click": ("أهلاً!", "هل تحتاج شيئاً؟", "أنا أسمعك!", "بيب. بوب!"),
        "menu_hi": "قل مرحباً",
        "menu_home": "أرسل ديف إلى البيت",
        "color_set": "ديف {name}!",
        "color_names": {"white": "الأبيض", "black": "الأسود", "green": "الأخضر", "purple": "البنفسجي", "grey": "الرمادي"},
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


# ---------- colors ----------
# Words people say for each color (English and Arabic). Add more words here freely.
COLOR_WORDS = {
    "white": ("white", "default", "original", "أبيض", "ابيض", "الأبيض", "الابيض", "الأصلي", "الاصلي"),
    "black": ("black", "أسود", "اسود", "الأسود", "الاسود"),
    "green": ("green", "أخضر", "اخضر", "الأخضر", "الاخضر"),
    "purple": ("purple", "violet", "بنفسجي", "البنفسجي", "موف", "ارجواني", "أرجواني"),
    "grey": ("grey", "gray", "silver", "bmo", "رمادي", "الرمادي", "رصاصي", "الرصاصي"),
}


def detect_color(text):
    """Which of Dave's colors a sentence asks for, or None. 'turn black', 'be green please',
    'غير لونك الى الاسود' ... If several colors are named, the last one wins ('from black to green')."""
    text = str(text or "").lower()
    best, best_at = None, -1
    for color, words in COLOR_WORDS.items():
        for w in words:
            for m in re.finditer(r"(?<![\w])" + re.escape(w) + r"(?![\w])", text):
                if m.start() > best_at:
                    best, best_at = color, m.start()
    return best


def color_label(color, lang=None):
    """The color's name in Dave's language, e.g. 'Black' / 'الأسود'."""
    names = t("color_names", lang)
    return names.get(color, color) if isinstance(names, dict) else color
