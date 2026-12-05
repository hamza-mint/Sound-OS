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
        "menu_outfit": "Change outfit",
        "outfit_names": {"none": "No outfit", "mariachi": "Mariachi", "pharaoh": "Pharaoh", "clown": "Clown", "santa": "Santa", "noir": "Noir", "suit": "Suit", "legend": "The Legend"},
        "outfit_set": {"none": "Back to normal.", "mariachi": "¡Ándale!", "pharaoh": "Behold, a pharaoh!",
                       "clown": "Honk honk!", "santa": "Ho ho ho!", "noir": "The city never sleeps.",
                       "suit": "Let's take a meeting.", "legend": "Legends never rush."},
        "color_set": "{name} Dave!",
        "color_names": {"white": "White", "black": "Black", "green": "Green", "purple": "Purple", "grey": "Grey", "pink": "Pink", "graphite": "Graphite"},
    },
    "ar": {
        "greeting": "أهلاً! أنا ديف.\nكيف أقدر أساعدك؟",
        "done": "تمام!",
        "oops": "عذراً، لم أستطع تنفيذ الأمر.",
        "click": ("أهلاً!", "هل تحتاج شيئاً؟", "أنا أسمعك!", "بيب. بوب!"),
        "menu_hi": "قل مرحباً",
        "menu_home": "أرسل ديف إلى البيت",
        "menu_outfit": "تغيير الزي",
        "outfit_names": {"none": "بدون زي", "mariachi": "ماريتشي", "pharaoh": "فرعون", "clown": "مهرج", "santa": "بابا نويل", "noir": "نوار", "suit": "بدلة", "legend": "الأسطورة"},
        "outfit_set": {"none": "رجعت لطبيعتي.", "mariachi": "¡Ándale!", "pharaoh": "أنا فرعون!",
                       "clown": "بوق بوق!", "santa": "هو هو هو!", "noir": "المدينة لا تنام.",
                       "suit": "هيا نعقد اجتماعاً.", "legend": "الأساطير لا تتعجل."},
        "color_set": "ديف {name}!",
        "color_names": {"white": "الأبيض", "black": "الأسود", "green": "الأخضر", "purple": "البنفسجي", "grey": "الرمادي", "pink": "الوردي", "graphite": "الفحمي"},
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
    "graphite": ("graphite", "charcoal", "gunmetal", "فحمي", "الفحمي", "جرافيت", "الجرافيت"),
    "pink": ("pink", "بينك", "وردي", "الوردي", "زهري", "الزهري"),
    "grey": ("grey", "gray", "silver", "bmo", "رمادي", "الرمادي", "رصاصي", "الرصاصي"),
}


def _variants(word):
    """A word as people really say it: Arabic glues little words on the front (للأسود = to the black)."""
    out = [word]
    if word.startswith("ال"):
        out += ["لل" + word[2:], "ب" + word, "و" + word]       # للأسود, بالأسود, والأسود
    return out


def _find_last(text, table):
    """The key of `table` whose words appear last in the text, or None."""
    text = str(text or "").lower()
    best, best_at = None, -1
    for key, words in table.items():
        for w in words:
            for v in _variants(w):
                for m in re.finditer(r"(?<![\w])" + re.escape(v) + r"(?![\w])", text):
                    if m.start() > best_at:
                        best, best_at = key, m.start()
    return best


def detect_color(text):
    """Which of Dave's colors a sentence asks for, or None. 'turn black', 'be green please',
    'غير لونك الى الاسود' ... If several colors are named, the last one wins ('from black to green')."""
    return _find_last(text, COLOR_WORDS)


def color_label(color, lang=None):
    """The color's name in Dave's language, e.g. 'Black' / 'الأسود'."""
    names = t("color_names", lang)
    return names.get(color, color) if isinstance(names, dict) else color


# ---------- outfits ----------
OUTFIT_WORDS = {
    "mariachi": ("mariachi", "sombrero", "poncho", "mexican", "ماريتشي", "مارياتشي", "ماريشي", "سومبريرو", "مكسيكي"),
    "pharaoh": ("pharaoh", "pharoh", "pharaon", "egyptian", "فرعون", "فرعوني"),
    "clown": ("clown", "مهرج", "المهرج"),
    "santa": ("santa", "claus", "christmas", "xmas", "بابا نويل", "سانتا", "كريسماس", "كريسمس"),
    "noir": ("noir", "trench", "trenchcoat", "detective", "fedora", "نوار", "محقق", "ترينش"),
    "legend": ("the legend", "legend outfit", "legend look", "الاسطورة", "الأسطورة"),
    "suit": ("suit", "business", "بدلة", "بذلة", "الاعمال", "الأعمال"),
    "none": ("no outfit", "normal outfit", "remove outfit", "outfit off", "take it off", "take that off",
             "without outfit", "بدون زي", "بدون ملابس", "اخلع", "انزع"),
}


def detect_outfit(text):
    """Which outfit a sentence asks for ('put on the sombrero', 'be a clown', 'لبس فرعون' ...), or None.
    If several are named, the last one wins."""
    return _find_last(text, OUTFIT_WORDS)


def outfit_label(outfit, lang=None):
    """The outfit's name in Dave's language, e.g. 'Mariachi' / 'فرعون'."""
    names = t("outfit_names", lang)
    return names.get(outfit, outfit) if isinstance(names, dict) else outfit


def outfit_line(outfit, lang=None):
    """What Dave says in his bubble when he puts the outfit on."""
    lines = t("outfit_set", lang)
    return lines.get(outfit, "") if isinstance(lines, dict) else ""
