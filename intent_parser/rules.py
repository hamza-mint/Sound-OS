"""Rule-based intent parser: Egyptian Arabic + English -> Sound OS JSON contract.

How it works:
  1. normalize()      folds Arabic spelling variants (see normalize.py).
  2. strip filler     "ممكن", "please", "can you" ...
  3. RULES run in a fixed order, first match wins. Dangerous intents are checked
     BEFORE harmless ones that share words (e.g. "اقفل الجهاز" vs "اقفل فايرفوكس").
To support a new phrasing: add the word to a list below. No regex skills needed.
NOTE: free-text params (name / query / folder) come from the normalized text,
so Arabic letters are folded (مدرسة -> مدرسه) and English is lowercase.
"""
import os
import re

from .normalize import normalize as N


# ------------------------------------------------------------------ helpers
_VOCAB = set()      # every word W() ever saw. fuzzy.py uses it to repair STT typos, so a word
                    # you add to a list below is automatically typo-tolerant too.
_VERBS = set()      # command verbs only (not fillers, not the thing being opened).
                    # fuzzy.py may repair a typo INTO these. It must not repair into
                    # shutdown/delete words: those stay exact-match only.


def W(*words):
    """Regex: any of `words` as whole words, spelling-normalized.
    Allows Egyptian imperative and dialect suffixes: افتح -> افتحي/افتحلي/افتحها."""
    norm = [N(w) for w in words]
    _VOCAB.update(norm)
    alts = sorted({re.escape(w) for w in norm}, key=len, reverse=True)
    return r"\b(?:" + "|".join(alts) + r")(?:ي|لي|ليا|لنا|ه|ها|هم)?\b"


def V(*words):
    """Same regex as W(), and the words are command verbs fuzzy.py is allowed to correct to."""
    for n in (N(w) for w in words):
        _VERBS.add(n)
        for tok in n.split():
            if len(tok) >= 3:
                _VERBS.add(tok)
    return W(*words)


def has(pattern, t):
    return re.search(pattern, t) is not None


def _alias_re(alias):
    return r"\b(?:ال)?" + re.escape(N(alias)) + r"\b"      # الكروم == كروم


# Generic words for "a web browser". When a specific app is also named ("انهي متصفح كروم", "open the
# browser chrome") the specific name wins; before this fix the earlier word "متصفح" silently picked firefox.
_GENERIC_APP_WORDS = {N(a) for a in ["متصفح", "متصف", "مبصف", "لما تصف", "browser", "web browser",
                                     "براوزر", "البراوزر"]}


def _find_alias(table, t):
    """Canonical key whose alias appears first in t (longest alias wins a tie).
    A specific app name beats a generic word such as "browser"."""
    best = None
    for key, aliases in table.items():
        for a in aliases:
            m = re.search(_alias_re(a), t)
            if not m:
                continue
            rank = (table is APPS and N(a) in _GENERIC_APP_WORDS, m.start(), -len(a))
            if best is None or rank < best[0]:
                best = (rank, key)
    return best[1] if best else None


def _strip_lead(text, stop):
    """Drop leading filler tokens (also matches them with the ال prefix removed)."""
    toks = text.split()
    while toks and (toks[0] in stop or toks[0].removeprefix("ال") in stop):
        toks.pop(0)
    return " ".join(toks).strip(" .")


def _standalone(m, t):
    """True if the match is a whole word, not part of a file name like search.txt."""
    before = t[m.start() - 1:m.start()]
    after = t[m.end():m.end() + 1]
    return before in ("", " ") and after in ("", " ")


# ------------------------------------------------------------ vocabulary
APPS = {   # canonical name (what the executor receives) -> spoken aliases
    # "متصف", "مبصف", "لما تصف" = what whisper tiny/base really wrote for "المتصفح" (seen in tests)
    "firefox":    ["فايرفوكس", "فيرفوكس", "فيرفكس", "فايرفكس", "فاير فوكس", "فاير فكس", "firefox", "mozilla", "موزيلا",
                   "متصفح", "متصف", "مبصف", "لما تصف", "browser", "web browser", "براوزر", "البراوزر"],
    "chrome":     ["كروم", "chrome", "chromium", "جوجل كروم", "جوجل", "google"],
    "terminal":   ["تيرمينال", "ترمينال", "تيرمنال", "تيرمينل", "ترمنال", "ترمنل", "طرفيه", "terminal", "console", "command line"],
    "files":      ["مدير الملفات", "مدير ملفات", "ملفات", "فايلات", "file manager", "files", "thunar", "explorer"],
    "calculator": ["حاسبه", "الاله الحاسبه", "اله حاسبه", "كالكيوليتر", "كالكولاتور", "كالكوليتر", "كالكوليتور", "calculator",
                   "calc", "كلكيوليتر", "كالكو ليتر", "بنكا لكو ليتر"],
    "editor":     ["محرر النصوص", "محرر نصوص", "محرر", "نوت باد", "نوتباد", "text editor", "editor", "notepad", "gedit", "mousepad"],
    "vlc":        ["vlc", "فلك", "في ال سي", "مشغل الفيديو", "مشغل الميديا", "media player"],
    "settings":   ["اعدادات", "اعدادات النظام", "سيتنجز", "سيتنغز", "settings", "preferences"],
    "code":       ["في اس كود", "فجوال ستوديو كود", "فيجوال ستوديو كود", "vs code", "vscode", "visual studio code", "code"],

}
FOLDERS = {
    "home":      ["بيت", "هوم", "home", "رئيسيه"],
    "downloads": ["تحميلات", "تنزيلات", "داونلودز", "داونلود", "downloads", "download", "down loads"],
    "documents": ["مستندات", "مستنداتي", "وثائق", "دوكيومنتس", "دوكيومنت", "documents", "document", "docs"],
    "desktop":   ["سطح المكتب", "ديسكتوب", "desktop"],
    "pictures":  ["صور", "pictures", "photos", "images"],
    "music":     ["موسيقي", "موسيقا", "music"],
    "videos":    ["فيديوهات", "فيديوهاتي", "videos"],
}
# Social media & popular websites -> canonical HTTPS URL (opened in Firefox)
WEBSITES = {
    "https://www.youtube.com":     ["يوتيوب", "اليوتيوب", "يوتوب", "اليوتوب", "youtube", "you tube"],
    "https://www.facebook.com":    ["فيسبوك", "الفيسبوك", "فيس بوك", "الفيس بوك", "الفيس", "فيس", "facebook", "face book"],
    "https://www.instagram.com":   ["انستجرام", "انستقرام", "انستغرام", "انستا", "الانستا", "instagram", "insta"],
    "https://web.whatsapp.com":    ["واتساب", "الواتساب", "واتس اب", "الواتس اب", "واتس", "الواتس", "whatsapp", "whats app"],
    "https://www.tiktok.com":      ["تيك توك", "التيك توك", "تيكتوك", "التيكتوك", "tiktok", "tik tok"],
    "https://x.com":               ["تويتر", "التويتر", "منصه اكس", "موقع اكس", "twitter"],
    "https://www.linkedin.com":    ["لينكدان", "لينكد ان", "linkedin", "linked in"],
    "https://web.telegram.org":    ["تليجرام", "التليجرام", "تيليجرام", "تلجرام", "التلجرام", "تليغرام", "telegram"],
    "https://www.snapchat.com":    ["سناب شات", "السناب شات", "سنابشات", "السنابشات", "سناب", "السناب", "snapchat", "snap chat"],
    "https://www.reddit.com":      ["ريديت", "ريدت", "الريديت", "reddit"],
    "https://www.threads.net":     ["ثريدز", "تريدز", "threads"],
    "https://www.pinterest.com":   ["بنترست", "بينترست", "pinterest"],
    "https://discord.com/app":     ["ديسكورد", "الديسكورد", "discord"],
    "https://github.com":          ["جيت هب", "جيتهب", "غيت هب", "github", "git hub"],
    "https://mail.google.com":     ["جيميل", "الجيميل", "gmail", "g mail"],
    "https://chatgpt.com":         ["شات جي بي تي", "تشات جي بي تي", "chatgpt", "chat gpt"],
}

NOISE = W("ممكن", "لو سمحت", "من فضلك", "يا ريت", "بالله عليك", "لو تكرمت", "عايز", "عاوز", "عايزه",
          "نفسي", "اريد", "محتاج", "يا ساوند", "يا ديف", "يا عم ديف", "ياعم ديف", "بعد اذنك", "لو سمحتلي",
          "عايزك", "عاوزك", "محتاجك", "يا ريس", "يا باشا",
          "بقي", "طيب", "طب", "يلا", "دلوقتي", "حالا", "بسرعه", "كده", "خلاص", "كفايه", "لو مش مشغول",   # Egyptian fillers
          "هل يمكنك", "هل تستطيع", "ارجوك", "رجاء", "تفضل",
          "please", "can you", "could you", "would you",
          "hey sound", "ok sound", "sound os", "hey dave", "ok dave", "dave",
          "i want you to", "i want to", "i need you to",
          "i would like to", "i'd like to", "i wanna", "kindly", "now")

OPEN_ANY = V("افتح", "فتح", "تفتح", "افتحلي", "شغل", "تشغل", "شغللي", "وريني", "ودني", "وديني", "روح", "هات", "هاتلي", "طلعلي",
             "ابدا", "ادخل علي", "اعرض", "اظهر", "استخدم", "استخدام", "استعمل", "استعمال",
             "اشوف", "شوف", "رويه", "رؤيه", "اتفرج علي", "اشتغل علي",
             "open", "oven", "launch", "start", "run", "show", "bring up", "use", "wanna use", "want to use")
OPEN_NAV = V("افتح", "فتح", "تفتح", "افتحلي", "وريني", "ودني", "وديني", "روح", "هات", "هاتلي", "طلعلي", "ادخل علي", "اعرض", "اظهر",
             "اشوف", "شوف", "رويه", "رؤيه", "اتفرج علي",
             "open", "opening", "show", "go to", "take me to", "browse")          # no "شغل": that means play
CLOSE = V("اقفل", "اقفله", "قفل", "تقفل", "يقفل", "بيقفل", "يقفللي",
          "اغلق", "تغلق", "يغلق", "وقف", "اخرج من",
          "اطفي", "طفي", "تطفي", "يطفي", "انهي", "ينهي",
          "اغلاق", "انهاء", "اقفال",          # noun forms: "اغلاق المتصفح" used to OPEN the browser
          "close", "quit", "exit", "kill", "stop", "terminate", "shut")
PLAY = V("شغل", "تشغل", "شغللي", "اسمع", "سمعني", "تسمعني", "play", "put on", "listen to", "hear", "wanna hear", "want to hear")
SEARCH = V("ابحث", "تبحث", "ابحثلي", "دور", "تدور", "دورلي", "سيرش", "بحث", "شوفلي علي جوجل",
           "search", "google", "look up", "lookup", "find information", "find info")
SEND_MSG = W("ارسل", "ارسللي", "ابعت", "ابعتلي", "ابعث", "ابعثلي", "وصل", "send", "message", "text")
MAKE = W("اعمل", "اعملي", "اعمللي", "عمل", "تعمل", "انشي", "انشاء", "كريت", "كريد", "كرييت", "كريات",
         "قريد", "قريت", "قريط", "اصنع", "جهز", "create", "make", "new", "generate")
DEL = W("امسح", "احذف", "حذف", "مسح", "شيل", "ازل", "تمسح", "تحذف", "delete", "remove", "erase", "trash")
FILE = r"\b(?:ال)?(?:ملف|ملفات|فايل|file|files|document|مستند|وثيقه|sheet|شيت|spreadsheet|script|سكريبت)\b"

# Known file extensions for detecting bare filenames like "create hamza.txt"
_KNOWN_EXT = frozenset({
    "txt", "py", "md", "csv", "json", "xml", "html", "htm", "css", "js", "ts",
    "sh", "yml", "yaml", "toml", "cfg", "ini", "log", "sql", "rb", "rs", "go",
    "java", "c", "cpp", "h", "hpp", "docx", "xlsx", "pptx", "pdf", "doc",
    "xls", "ppt", "rtf",
})
_HAS_EXT = re.compile(r"\.(" + "|".join(sorted(_KNOWN_EXT, key=len, reverse=True)) + r")$", re.I)

# "create excel sheet data" / "create python file main" / "create txt file notes" → name.ext
_TYPE_EXT = {
    "excel": ".xlsx", "اكسل": ".xlsx", "spreadsheet": ".xlsx", "sheet": ".xlsx", "شيت": ".xlsx",
    "word": ".docx", "وورد": ".docx",
    "python": ".py", "بايثون": ".py",
    "text": ".txt", "txt": ".txt", "تيكست": ".txt", "تكست": ".txt", "نصي": ".txt", "نص": ".txt",
    "markdown": ".md", "md": ".md", "ماركداون": ".md",
    "powerpoint": ".pptx", "بوربوينت": ".pptx", "presentation": ".pptx",
    "json": ".json", "جيسون": ".json", "جيسن": ".json", "جيس": ".json", "جسون": ".json", "jason": ".json",
    "csv": ".csv",
    "html": ".html",
    "css": ".css",
    "javascript": ".js", "js": ".js",
    "bash": ".sh", "shell": ".sh",
    "yaml": ".yaml", "yml": ".yml",
    "pdf": ".pdf",
}
# Filler words stripped AFTER a type keyword is consumed
_TYPE_FILLER = {N(w) for w in [
    "file", "files", "ملف", "ملفات", "فايل", "document", "مستند", "وثيقه", "sheet", "شيت",
    "script", "سكريبت", "spreadsheet", "new", "جديد", "جديده", "empty", "فاضي", "فاضيه",
    "a", "an", "the", "named", "called", "اسمه", "اسمها", "باسم", "في",
]}
FOLDER_WORD = W("مجلد", "فولدر", "folder", "directory")
DEVICE = W("جهاز", "الجهاز", "كمبيوتر", "الكمبيوتر", "لابتوب", "اللابتوب", "حاسوب", "الحاسوب",
           "السيستم", "سيستم", "النظام", "computer", "pc", "laptop", "system", "machine")
MEDIA = ["اغنيه", "اغاني", "اغنيات", "موسيقي", "موسيقا", "ميوزك", "فيديو", "فيديوهات", "فيلم", "افلام",
         "مسلسل", "قران", "بلايليست", "song", "songs", "music", "video", "videos", "movie", "playlist",
         "track", "tracks", "podcast"]
MEDIA_NOUN = r"\b(?:ال)?(?:" + "|".join(sorted({re.escape(N(w)) for w in MEDIA}, key=len, reverse=True)) + r")\b"   # allows الاغاني / القران

VOL_OBJ = W("الصوت", "صوت", "صوتا", "فوليوم", "الفوليوم", "السماعات", "السماعه", "volume", "sound", "audio")
BRI_OBJ = W("السطوع", "سطوع", "الاضاءه", "اضاءه", "الشاشه", "شاشه", "النور", "brightness", "backlight",
            "screen", "display")
UP_WORDS = ["علي", "اعلي", "تعلي", "ارفع", "رفع", "زود", "تزود", "زيد", "زياده", "زد", "كبر", "اكتر", "اكثر", "عالي", "اعلا",
            "عليلي", "ارفعلي", "زودلي", "قوي", "كتر", "اكبر",
            "up", "raise", "increase", "louder", "higher", "more", "boost", "bump", "crank"]
DOWN_WORDS = ["وطي", "واطي", "اوطي", "توطي", "اخفض", "خفض", "قلل", "تقلل", "قلللي", "نزل", "انقص", "نقص", "اقل", "خفف", "خففلي", "هدي", "هديلي", "اخفضلي",
              "اهدا", "اهدأ", "اهدئ", "هادي", "هاديه",  # Egyptian/فصحى: أهدأ = quieter
              "down", "lower", "decrease", "reduce", "quieter", "softer", "less", "drop", "darker", "dimmer"]

# lead words dropped from free-text params
_COMMON = {"لي", "ليا", "for", "me", "the", "a", "an", "my", "some", "this", "that", "it", "شويه", "حاجه", "اي"}
NAME_LEAD = _COMMON | {N(w) for w in ["اسمه", "اسمها", "باسم", "اسم", "ده", "دا", "دي", "اللي", "جديد",
                                       "جديده", "فاضي", "فاضيه", "نصي", "نصيه", "named", "called", "name",
                                       "new", "empty", "text"]}
SEARCH_LEAD = _COMMON | {"عن", "علي", "في", "جوجل", "google", "انترنت", "نت", "ويب", "web", "internet",
                         "online", "for", "about", "on"}
PLAY_LEAD = _COMMON | {N(w) for w in MEDIA} | {"by", "of", "something"}


def _clean_name(rest):
    rest = re.sub(r"\s*\b(?:dot|نقطه)\b\s*", ".", rest)      # STT writes "notes dot txt"
    return _strip_lead(rest, NAME_LEAD)


# ------------------------------------------------------- volume / brightness
VOL = dict(
    obj=VOL_OBJ, up=V(*UP_WORDS), down=V(*DOWN_WORDS),
    too_high=W("عالي", "عاليه", "مرتفع", "جامد", "قوي"),
    too_low=W("واطي", "واطيه", "ضعيف", "خافت", "هادي", "هاديه"),
    stand_up=W("مش سامع", "مش سامعه") + r"|\blouder\b|\btoo (?:quiet|soft|low)\b|\bcan ?t hear\b|\bturn (?:it |the (?:volume|sound) )?up\b",
    stand_down=r"\bquieter\b|\bsofter\b|\btoo (?:loud|noisy|high)\b|\bturn (?:it |the (?:volume|sound) )?down\b",
)
BRI = dict(
    obj=BRI_OBJ, up=V(*UP_WORDS, "نور", "brighter"), down=V(*DOWN_WORDS, "ظلم", "عتم", "اعتم", "خفف", "dim", "dimmer"),
    too_high=W("منوره", "ساطعه", "مبهره", "عالي", "عاليه", "جامده"),
    too_low=W("ضلمه", "مضلمه", "معتمه", "ضعيفه", "خافته", "خافت"),
    stand_up=r"\bbrighter\b|\btoo (?:dark|dim)\b",
    stand_down=r"\bdimmer\b|\btoo bright\b",
)


def _adjust(t, c):
    """'up' / 'down' / None for one control (volume or brightness)."""
    if has(c["stand_up"], t):
        return "up"
    if has(c["stand_down"], t):
        return "down"
    if not has(c["obj"], t):
        return None
    # Egyptian complaints about state: "الصوت عالي" = "too loud" -> down. Not after "خلي" (make it).
    if not has(MAKE_IT, t):
        if has(c["obj"] + r"\s+(?:\S+\s+)?" + c["too_high"], t):
            return "down"
        if has(c["obj"] + r"\s+(?:\S+\s+)?" + c["too_low"], t):
            return "up"
    u, d = re.search(c["up"], t), re.search(c["down"], t)
    if u and d:
        return "up" if u.start() < d.start() else "down"       # ambiguous: first word wins
    return "up" if u else "down" if d else None


# ------------------------------------------------------------------- rules
# Each rule: text -> (intent, params) or None.
MAKE_IT = W("خلي", "يبقي", "خليه")
SHUTDOWN_NAME = W("شات داون", "shutdown", "shut down", "power off", "poweroff")
SHUTDOWN_VERB = W("اقفل", "قفل", "تقفل", "اطفي", "طفي", "تطفي", "اغلق", "اوقف",
                  "اطفاء", "اغلاق", "ايقاف تشغيل", "turn off", "switch off", "power down")
UNMUTE_NAME = W("فك الكتم", "فك كتم", "الغي الكتم", "الغاء الكتم", "شيل الكتم", "رجع الصوت",
                "افتح الصوت", "شغل الصوت", "فك الصامت", "الغي الصامت", "شيل الصامت",
                "الغاء كتم الصوت", "فك كتم الصوت",
                "unmute", "un mute", "sound on", "audio on", "turn on sound", "turn on the sound",
                "turn on audio", "turn sound back on", "restore sound", "unsilence")
MUTE_NAME = W("اكتم", "كتم", "تكتم", "mute", "silence", "من غير صوت", "بدون صوت")
MUTE_VERB = W("اقفل", "قفل", "تقفل", "طفي", "اطفي", "وقف", "stop", "turn off", "switch off")
DANGEROUS = {"shutdown", "delete_file", "restart", "logout", "empty_trash"}      # only an exact rule may return these, never the fuzzy pass

def r_web_search(t):
    for m in re.finditer(SEARCH, t):
        if _standalone(m, t):
            q = _strip_lead(t[m.end():], SEARCH_LEAD)
            return ("web_search", {"query": q}) if q else None
    return None


def r_shutdown(t):
    if (has(SHUTDOWN_NAME, t)
            or has(SHUTDOWN_VERB + r".*" + DEVICE, t)
            or has(r"\bturn (?:the )?(?:computer|pc|laptop|system|machine) off\b", t)):
        return ("shutdown", {})


def r_delete_file(t):
    m = re.search(DEL + r".*?" + FILE, t)
    if not m:
        return None
    name = _clean_name(t[m.end():])
    return ("delete_file", {"name": name}) if name else None     # no name -> unknown (safer)


def r_unmute(t):
    if has(UNMUTE_NAME, t):
        return ("unmute", {})


def r_mute(t):
    if has(MUTE_NAME, t) or has(MUTE_VERB + r"\s+(?:\S+\s+)?" + VOL_OBJ, t):
        return ("mute", {})


def r_brightness(t):
    d = _adjust(t, BRI)
    return (f"brightness_{d}", {}) if d else None


def r_volume(t):
    d = _adjust(t, VOL)
    return (f"volume_{d}", {}) if d else None


def r_create_file(t):
    m_make = re.search(MAKE, t)
    after = t[m_make.end():].strip() if m_make else t.strip()
    after = re.sub(
        r"\s*\b(?:dot|دوت|نقطه)\s+(" + "|".join(sorted(_KNOWN_EXT, key=len, reverse=True)) + r")\b",
        r".\1",
        after,
    )

    # Path 1: type keyword (excel/word/python/text/markdown…) → default extension
    for kw, ext in sorted(_TYPE_EXT.items(), key=lambda x: len(x[0]), reverse=True):
        pat_kw = r"(?<!\.)\b" + re.escape(kw) + r"\b"
        if re.search(pat_kw, after):
            if not m_make and not re.search(r"\b(?:sheet|شيت|file|ملف|فايل|document|مستند|جدول)\b", after):
                continue
            rest = re.sub(pat_kw, " ", after, count=1)
            rest = re.sub(r"\bفي\s+ال(?=\w)", " ", rest)     # Whisper hears "file <name>" as "في ال<name>"
            for fw in _TYPE_FILLER:
                rest = re.sub(r"\b" + re.escape(fw) + r"\b", " ", rest)
            name = _clean_name(re.sub(r"\s+", " ", rest).strip())
            if name and not _HAS_EXT.search(name):
                name += ext
            elif not name:
                name = "new_file" + ext
            return ("create_file", {"name": name})

    if not m_make:
        return None

    # Path 2: MAKE + FILE/document word + optional name
    m = re.search(FILE, after)
    if m:
        rest = after[m.end():]
        # Reattach spoken "dot <ext>" / "نقطه <ext>" / " .<ext>" (e.g. "create file dot py" -> "file.py")
        rest_dot = re.sub(r"^\s*(?:dot|دوت|نقطه|\.)\s*", ".", rest)
        # "file" consumed from "file.txt" → reconstruct the full filename
        if rest_dot.startswith("."):
            tok = rest_dot.split()[0]                       # ".txt" or ".py …"
            ext_part = tok[1:].lower()
            ext_part = {"pi": "py", "pie": "py", "dxt": "txt"}.get(ext_part, ext_part)
            if ext_part in _KNOWN_EXT:
                matched = after[m.start():m.end()]
                return ("create_file", {"name": matched + "." + ext_part})
        name = _clean_name(rest)
        if name and name.lower() in _KNOWN_EXT and m.start() == 0:
            matched = after[m.start():m.end()]
            return ("create_file", {"name": matched + "." + name.lower()})
        return ("create_file", {"name": name} if name else {})

    # Path 3: bare filename with known extension (e.g., "create hamza.txt")
    name = _clean_name(after)
    if name and _HAS_EXT.search(name):
        return ("create_file", {"name": name})

    return None


def r_open_folder(t):
    if has(_TELEGRAM_DESKTOP, t):
        return None
    if not has(OPEN_NAV, t):
        # a folder name said ALONE ("downloads", "the documents", "المستندات") opens it, like a bare app name does.
        # Exact match only: "play music" must stay play_media, not "open the music folder".
        for key, names in FOLDERS.items():
            if key != "home" and any(re.fullmatch(r"(?:the |my |ال)?" + re.escape(N(a)), t) for a in names):
                return ("open_folder", {"folder": key})
        return None
    key = _find_alias(FOLDERS, t)
    if key:
        return ("open_folder", {"folder": key})
    m = re.search(FOLDER_WORD, t)                                # "open folder projects"
    if m:
        name = _strip_lead(t[m.end():], NAME_LEAD)
        if name:
            return ("open_folder", {"folder": name})


def r_play_media(t):
    m = re.search(PLAY, t)
    if not m:
        return None
    noun = has(MEDIA_NOUN, t)
    if _find_alias(APPS, t) and not noun:
        return None                                              # "شغل vlc" = open the app
    if _find_website(t) and not noun and _only_site_or_browser(re.sub(PLAY, " ", t, count=1)):
        return None                                              # "شغل يوتيوب" = open the site
    q = _strip_lead(t[m.end():], PLAY_LEAD)
    if not noun and not q:
        return None
    return ("play_media", {"query": q} if q else {})


# "close <this>": a noun that means the current program/window, or a pointing word (ده / it / اللي شغال).
# Pointing words count ONLY when nothing else is said: "اقفل ده" yes, "اقفل الباب ده" (a real door) no.
CURRENT_NOUN = (r"\b(?:تطبيق|التطبيق|البرنامج|برنامج|الابلكيشن|ابلكيشن|النافذه|نافذه|الويندو|ويندو|"
                r"الصفحه|صفحه|app|application|the app|the application|program|the program|current|this)\b"
                r"|(?<!\bthe )\bwindow\b")                      # "close window" yes, "close the window" (a real one) no
_CLOSE_VERB = r"(?:اقفل|اقفلي|اقفله|قفل|تقفل|يقفل|بيقفل|اغلق|اغلقي|تغلق|يغلق|انهي|ينهي|طفي|تطفي|يطفي|close|quit|exit|kill|terminate)(?:لي|ليا|لنا|ه|ها)?"
_POINTING = (r"(?:ده|دا|دي|ديه|هذا|هذه|الحالي|الحاليه|الشغال|المفتوح|المفتوحه|"
             r"(?:اللي|الي) (?:شغال|قدامي|فاتح|مفتوح|معايا)|it|that|this one|that one|this)")


def r_close_app(t):
    if not has(CLOSE, t):
        return None
    # Explicit close-app patterns: "اقفل المتصفح", "close browser", "قفل الفايرفوكس", etc.
    # Match close verb + app name (with optional "ال" prefix)
    explicit_close = re.search(
        _CLOSE_VERB + r"\s+(?:ال)?\s*(" + "|".join(sorted(_flatten_app_aliases(), key=len, reverse=True)) + r")\b",
        t
    )
    if explicit_close:
        # Find which app was matched
        matched = explicit_close.group(1)
        for key, aliases in APPS.items():
            if any(re.fullmatch(_alias_re(a), matched) for a in aliases):
                return ("close_app", {"app": _find_alias(APPS, t) or key})   # "انهي متصفح كروم" -> chrome
    # Generic app alias anywhere after close verb
    app = _find_alias(APPS, t)
    if app:
        return ("close_app", {"app": app})
    # "close this/that/current window" etc.
    if has(CURRENT_NOUN, t) or re.fullmatch(_CLOSE_VERB + r"(?:\s+" + _POINTING + r")?", t.strip()):
        return ("close_app", {"app": "current"})


def _flatten_app_aliases():
    """All app aliases as a flat list for regex."""
    out = []
    for aliases in APPS.values():
        out.extend(aliases)
    return out


def r_send_message(t):
    if not (has(SEND_MSG, t) and has(r"\b(?:رساله|رسائل|مسج|message|msg)\b", t)):
        return None

    params = {}
    # English extraction: "send message to <recipient> saying <body text>"
    m_en = re.search(r"\b(?:to)\s+([a-z0-9_-]+)(?:\s+(?:saying|with text|that)\s+(.+))?$", t, re.IGNORECASE)
    if m_en:
        recipient = m_en.group(1).strip()
        body = (m_en.group(2) or "").strip()
        if recipient:
            params["recipient"] = recipient
        if body:
            params["message"] = body
    else:
        m_en_body_only = re.search(r"\b(?:saying|with text)\s+(.+)$", t, re.IGNORECASE)
        if m_en_body_only:
            params["message"] = m_en_body_only.group(1).strip()

    # Arabic extraction: "ابعت رساله ل/الي <recipient> بتقول/نصها <body text>"
    if not params:
        m_ar = re.search(r"\b(?:ل|الي|لي)\s+([^\s]+)(?:\s+(?:بتقول|نصها|فيها|محتواها|ان|انو|انه)\s+(.+))?$", t)
        if m_ar:
            recipient = m_ar.group(1).strip()
            body = (m_ar.group(2) or "").strip()
            if recipient and recipient not in ("بتقول", "نصها", "فيها", "محتواها"):
                params["recipient"] = recipient
            if body:
                params["message"] = body
        else:
            # Prefixed lam e.g. "لاحمد"
            m_ar_prefix = re.search(r"\bل([^\s]{3,})(?:\s+(?:بتقول|نصها|فيها|محتواها|ان|انو|انه)\s+(.+))?$", t)
            if m_ar_prefix:
                cand = m_ar_prefix.group(1).strip()
                if cand not in ("ازم", "كن", "كل", "حد", "احد"):
                    params["recipient"] = cand
                    body = (m_ar_prefix.group(2) or "").strip()
                    if body:
                        params["message"] = body

        if "message" not in params:
            m_ar_body = re.search(r"\b(?:بتقول|نصها|فيها|محتواها)\s+(.+)$", t)
            if m_ar_body:
                params["message"] = m_ar_body.group(1).strip()

    return ("send_message", params)


_BARE_FILLER = {"the", "a", "an", "ya", "يا"}


def _only_entity(t, table):
    """Key when `t` is just that alias, optionally with the/a/يا.

    "firefox" and "the browser" open the app. "chrome is slow" and
    "browser history" do not: mentioning an app is not a command.
    """
    best = None
    for key, aliases in table.items():
        for a in aliases:
            m = re.search(_alias_re(a), t)
            if m and (best is None or (m.start(), -len(N(a))) < best[0]):
                best = ((m.start(), -len(N(a))), key, m)
    if not best:
        return None
    m = best[2]
    rest = f"{t[:m.start()]} {t[m.end():]}".split()
    if all(tok in _BARE_FILLER for tok in rest):
        return best[1]
    return None


def _only_app_words(t):
    """True if, once every known app name is removed, nothing is left except fillers ("the", "my"...).
    So "متصفح كروم" or "my browser" may open an app without a verb, but "firefox keeps crashing" and
    "المتصفح بطيء جدا" (statements that merely mention an app) must not."""
    rest = t
    for aliases in APPS.values():
        for a in aliases:
            rest = re.sub(_alias_re(a), " ", rest)
    return all(tok in _BARE_FILLER or tok in {"my", "our", "this", "that", "your"} for tok in rest.split())


_SITE_FILLER = _BARE_FILLER | {
    "my", "our", "this", "that", "your", "in", "on", "from", "with", "using", "via",
    "website", "site", "page", "app", "في", "علي", "من", "موقع", "صفحه", "تطبيق", "برنامج", "ابلكيشن",
}


def _only_site_or_browser(t):
    """True when `t` contains only website / browser aliases plus benign fillers (never statements)."""
    rest = t
    for table in (WEBSITES, {"firefox": APPS["firefox"], "chrome": APPS["chrome"]}):
        for aliases in table.values():
            for a in aliases:
                rest = re.sub(_alias_re(a), " ", rest)
    return all(tok in _SITE_FILLER for tok in rest.split())


def _find_website(t):
    url = _find_alias(WEBSITES, t)
    if url:
        return url
    # Only treat bare "x" / "اكس" as X.com when paired with an open verb ("open x", "افتح اكس")
    if has(OPEN_ANY, t) and re.search(r"\b(?:x|اكس)\b", t):
        return "https://x.com"
    return None


def r_open_website(t):
    if has(CLOSE, t) or has(_TELEGRAM_DESKTOP, t):
        return None
    url = _find_website(t)
    if not url:
        return None
    if has(OPEN_ANY, t) or _only_site_or_browser(t):
        return ("web_search", {"query": url})
    return None


EXIT_PHRASES = W(
    "goodbye", "good bye", "bye bye", "see ya", "see you",
    "سلام", "سلامو", "سلام عليكم", "مع السلامة", "مع السلامه",
    "باي باي",
)
_EXIT_EXTRA = re.compile(r"^(?:exit sound ?os|quit sound ?os|اقفل البرنامج)$")




# ---- Dave OS Group 1 & 2: Power/Session + Device Info/Connectivity ----
_RESTART_EXACT = W(
    "اعاده تشغيل الجهاز", "اعاده تشغيل الكمبيوتر", "اعاده تشغيل اللاب", "اعاده تشغيل النظام",
    "رستر الجهاز", "رستر الكمبيوتر", "اعمل ريستارت", "ريستارت للجهاز", "ريستارت للكمبيوتر",
    "restart computer", "restart the computer", "restart pc", "restart the pc",
    "restart system", "restart the system", "reboot", "reboot computer", "reboot system",
)
_SLEEP_EXACT = W(
    "وضع السكون", "نيم الجهاز", "نيم الكمبيوتر", "حط الجهاز في السكون", "سكون",
    "sleep mode", "put computer to sleep", "put the computer to sleep", "suspend computer", "suspend system",
)
_LOCK_EXACT = W(
    "اقفل الشاشه", "قفل الشاشه", "لووك سكرين", "لوك سكرين", "اقفل القفل",
    "lock screen", "lock the screen", "lock computer", "lock the computer", "lock pc",
)
_LOGOUT_EXACT = W(
    "تسجيل الخروج", "سجل خروج", "اخرج من الحساب", "اقفل الجلسه",
    "log out", "logout", "sign out",
)
_SCREENSHOT_EXACT = W(
    "لقطه شاشه", "خد لقطه شاشه", "صور الشاشه", "سكرين شوت", "خد سكرين شوت", "التقط الشاشه",
    "take a screenshot", "take screenshot", "screenshot", "capture screen", "capture the screen",
)
_TIME_EXACT = W(
    "الساعه كام", "كام الساعه", "الوقت كام", "الساعه الان", "التاريخ كام", "تاريخ النهارده", "النهارده كام",
    "النهارده ايه", "الساعه والتاريخ",
    "what time is it", "what is the time", "whats the time", "current time", "tell me the time",
    "what is the date", "whats the date", "what date is it", "todays date", "today date",
)
_BATTERY_EXACT = W(
    "نسبه البطاريه", "البطاريه كام", "الشاحن واصل", "حاله البطاريه", "شحن البطاريه", "البطاريه فيها كام",
    "battery level", "battery status", "battery percentage", "how much battery", "is it charging", "check battery",
)
_SYS_STATUS_EXACT = W(
    "حاله الجهاز", "حاله النظام", "استهلاك الرامات", "استهلاك الرام", "استهلاك المعالج",
    "المساحه الفاضيه", "معلومات الجهاز", "مواصفات الجهاز", "اداء الجهاز",
    "system status", "device status", "cpu usage", "ram usage", "memory usage", "disk space", "free space",
)
_WIFI_OBJ = W("واي فاي", "الواي فاي", "وايفاي", "الوايفاي", "wifi", "wi fi", "wi-fi")
_BT_OBJ = W("بلوتوث", "البلوتوث", "bluetooth")
_NET_ON = W("شغل", "افتح", "فعل", "turn on", "enable", "switch on", "open")
_NET_OFF = W("اقفل", "طفي", "اطفي", "عطل", "turn off", "disable", "switch off", "close")
_NET_STATUS = W("حاله", "status", "check", "is")


def r_restart(t):
    if has(_RESTART_EXACT, t):
        return ("restart", {})
    return None


def r_logout(t):
    if has(_LOGOUT_EXACT, t):
        return ("logout", {})
    return None


_INFO_QUESTION = re.compile(
    r"^\s*(?:what|how|why|when|where|which|who|explain|tell me about)\b|"
    r"^\s*(?:ايه|ما\s+هو|ما\s+هي|ما\s+معني|ليه|ازاي|كيف|اشرح|وضح|يعني\s+ايه)\b|"
    r"\b(?:what\s+is|what\s+are|what\s+does|how\s+to|how\s+do|why\s+does|explain|ايه\s+هو|ما\s+هو|ما\s+معني|يعني\s+ايه|اشرح)\b"
)


def r_sleep(t):
    if _INFO_QUESTION.search(t):
        return None
    if has(_SLEEP_EXACT, t):
        return ("sleep", {})
    return None


def r_lock_screen(t):
    if has(_LOCK_EXACT, t):
        return ("lock_screen", {})
    return None


def r_screenshot(t):
    if has(_SCREENSHOT_EXACT, t):
        return ("screenshot", {})
    return None


def r_get_time(t):
    if has(_TIME_EXACT, t):
        return ("get_time", {})
    return None


def r_get_battery(t):
    if has(_BATTERY_EXACT, t):
        return ("get_battery", {})
    return None


def r_system_status(t):
    if has(_SYS_STATUS_EXACT, t):
        return ("system_status", {})
    return None


def _r_toggle(t, obj_pat, intent_name):
    if not has(obj_pat, t):
        return None
    if has(_NET_OFF, t):
        return (intent_name, {"state": "off"})
    if has(_NET_ON, t):
        return (intent_name, {"state": "on"})
    if has(_NET_STATUS, t):
        return (intent_name, {"state": "status"})
    return None


def r_wifi_toggle(t):
    return _r_toggle(t, _WIFI_OBJ, "wifi_toggle")


def r_bluetooth_toggle(t):
    return _r_toggle(t, _BT_OBJ, "bluetooth_toggle")


# ---- Dave OS Group 3 & 4: Set Volume/Brightness %, Media, Windows, Notes, Timer, Trash, Find, Desktop Apps ----
_AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
_AR_NUM_WORDS = {
    "واحد": 1, "واحده": 1, "دقيقه": 1, "ثانيه": 1, "ساعه": 1,
    "اتنين": 2, "اثنين": 2, "دقيقتين": 2, "ثانيتين": 2, "ساعتين": 2,
    "تلاته": 3, "ثلاثه": 3, "تلات": 3, "ثلاث": 3,
    "اربعه": 4, "اربع": 4, "خمسه": 5, "خمس": 5, "سته": 6, "ست": 6,
    "سبعه": 7, "سبع": 7, "تمانيه": 8, "ثمانيه": 8, "تسعه": 9, "تسع": 9, "عشره": 10, "عشر": 10,
    "نص": 30, "ربع": 15,
}
_EMPTY_TRASH_EXACT = W(
    "فرغ سله المهملات", "فضي سله المهملات", "امسح سله المهملات", "فرغ السله", "فضي السله",
    "نظف سله المهملات", "empty trash", "empty the trash", "empty recycle bin", "clear trash",
)
_MEDIA_PAUSE = W("وقف الاغنيه", "كمل الاغنيه", "ايقاف مؤقت", "استئناف", "وقف الموسيقي", "كمل الموسيقي",
                 "pause music", "pause media", "pause video", "resume music", "resume media", "play pause")
_MEDIA_NEXT = W("الاغنيه اللي بعدها", "الفيديو اللي بعده", "التراك اللي بعده", "هات اللي بعده",
                "next song", "next track", "next video", "skip track", "skip song")
_MEDIA_PREV = W("الاغنيه اللي قبلها", "الفيديو اللي قبله", "التراك اللي قبله", "هات اللي قبله", "رجع الاغنيه",
                "previous song", "previous track", "previous video", "prev track")
_MEDIA_STOP = W("وقف الميديا", "اقفل الميديا", "stop media", "stop playback")
_WIN_MIN = W("صغر النافذه", "نزل النافذه", "صغر الشباك", "minimize window", "minimize the window", "minimize")
_WIN_MAX = W("كبر النافذه", "وسع النافذه", "كبر الشباك", "maximize window", "maximize the window", "maximize")
_WIN_SWITCH = W("النافذه اللي بعدها", "بدل النافذه", "غير النافذه", "switch window", "next window", "alt tab")
_WIN_DESKTOP = W("انزل لسطح المكتب", "صغر كل النوافذ", "صغر كل الشاشات", "show desktop", "minimize all windows")
_TELEGRAM_DESKTOP = W("تليجرام ديسكتوب", "تليغرام ديسكتوب", "تطبيق تليجرام", "telegram desktop", "desktop telegram")


def _extract_percent(t):
    s = t.translate(_AR_DIGITS)
    m = re.search(r"\b(\d{1,3})\s*(?:%|في الميه|بالمائه|percent)?", s)
    if not m:
        return None
    val = int(m.group(1))
    return val if 0 <= val <= 100 else None


def r_set_volume(t):
    if not has(VOL_OBJ, t):
        return None
    pct = _extract_percent(t)
    if pct is None:
        return None
    return ("set_volume", {"level": pct})


def r_set_brightness(t):
    if not has(BRI_OBJ, t):
        return None
    pct = _extract_percent(t)
    if pct is None:
        return None
    return ("set_brightness", {"level": pct})


def r_empty_trash(t):
    if has(_EMPTY_TRASH_EXACT, t):
        return ("empty_trash", {})
    return None


def r_media_control(t):
    if has(_MEDIA_NEXT, t):
        return ("media_control", {"action": "next"})
    if has(_MEDIA_PREV, t):
        return ("media_control", {"action": "previous"})
    if has(_MEDIA_STOP, t):
        return ("media_control", {"action": "stop"})
    if has(_MEDIA_PAUSE, t):
        return ("media_control", {"action": "play_pause"})
    return None


def r_window_control(t):
    if has(_WIN_DESKTOP, t):
        return ("window_control", {"action": "show_desktop"})
    if has(_WIN_MIN, t):
        return ("window_control", {"action": "minimize"})
    if has(_WIN_MAX, t):
        return ("window_control", {"action": "maximize"})
    if has(_WIN_SWITCH, t):
        return ("window_control", {"action": "switch"})
    return None


def r_take_note(t):
    m = re.search(
        r"^(?:سجل ملاحظه|اكتب ملاحظه|خد ملاحظه|احفظ ملاحظه|ملاحظه جديده|take a note|save a note|add note|note that)\s+(.+)$",
        t,
    )
    if not m:
        return None
    txt = m.group(1).strip(" .")
    return ("take_note", {"text": txt}) if txt else None


_UNIT_SECS = {
    "ثانيه": 1, "ثواني": 1, "second": 1, "seconds": 1, "sec": 1, "secs": 1, "s": 1,
    "دقيقه": 60, "دقايق": 60, "دقائق": 60, "minute": 60, "minutes": 60, "min": 60, "mins": 60, "m": 60,
    "ساعه": 3600, "ساعات": 3600, "hour": 3600, "hours": 3600, "hr": 3600, "hrs": 3600, "h": 3600,
}
_FRACTIONS = {
    "نص": 0.5, "نصف": 0.5, "half": 0.5,
    "ربع": 0.25, "quarter": 0.25,
    "تلت": 1.0 / 3.0, "ثلث": 1.0 / 3.0,
}
_DUAL_UNITS = {"ثانيتين": 2, "دقيقتين": 120, "ساعتين": 7200}
_WHOLE_WORDS = {
    "واحد": 1, "واحده": 1, "تلاته": 3, "ثلاثه": 3, "تلات": 3, "ثلاث": 3,
    "اربعه": 4, "اربع": 4, "خمسه": 5, "خمس": 5, "سته": 6, "ست": 6,
    "سبعه": 7, "سبع": 7, "تمانيه": 8, "ثمانيه": 8, "تسعه": 9, "تسع": 9, "عشره": 10, "عشر": 10,
}


def _parse_duration_seconds(s: str):
    total = 0.0
    matched = False

    # 1. Explicit "<num> <unit>" pairs (e.g. "30 minutes", "5 دقايق", "10 seconds")
    for m in re.finditer(r"\b(\d{1,4})\s*(ثانيه|ثواني|second|seconds|sec|secs|s|دقيقه|دقايق|دقائق|minute|minutes|min|mins|m|ساعه|ساعات|hour|hours|hr|hrs|h)\b", s):
        total += int(m.group(1)) * _UNIT_SECS[m.group(2)]
        matched = True

    # 2. Compound "<unit> و <fraction>" (e.g. "ساعه ونص", "دقيقتين ونصف", "ساعه وربع")
    for m in re.finditer(r"\b(ثانيه|ثانيتين|دقيقه|دقيقتين|ساعه|ساعتين)\s+و\s*(نص|نصف|ربع|تلت|ثلث)\b", s):
        base = _DUAL_UNITS.get(m.group(1)) or _UNIT_SECS[m.group(1)]
        unit_base = 3600 if "ساع" in m.group(1) else (60 if "دق" in m.group(1) else 1)
        total += base + unit_base * _FRACTIONS[m.group(2)]
        matched = True

    if matched:
        return int(round(total))

    # 3. Fractional unit ("نص ساعه" -> 1800, "ربع ساعه" -> 900, "نص دقيقه" -> 30, "half an hour" -> 1800)
    m_frac = re.search(r"\b(نص|نصف|ربع|تلت|ثلث|half|quarter)\s+(?:an?\s+)?(ثانيه|دقيقه|ساعه|second|minute|hour)\b", s)
    if m_frac:
        unit_sec = _UNIT_SECS[m_frac.group(2)]
        return int(round(unit_sec * _FRACTIONS[m_frac.group(1)]))

    # 4. Dual or bare unit ("دقيقتين" -> 120, "ساعه" -> 3600)
    for dual_w, dual_s in _DUAL_UNITS.items():
        if re.search(r"\b" + dual_w + r"\b", s):
            return dual_s

    # 5. Word number + unit ("خمس دقايق" -> 300)
    for w, val in _WHOLE_WORDS.items():
        m_wu = re.search(r"\b" + re.escape(w) + r"\s+(ثانيه|ثواني|دقيقه|دقايق|دقائق|ساعه|ساعات)\b", s)
        if m_wu:
            return val * _UNIT_SECS[m_wu.group(1)]

    return None


def r_set_timer(t):
    s = t.translate(_AR_DIGITS)
    has_cue = bool(re.search(r"\b(?:فكرني|نبهني|مؤقت|تايمر|timer|remind me|alarm)\b", s))
    has_standalone_frac = bool(re.fullmatch(
        r"(?:نص|نصف|ربع|تلت|ثلث)\s+(?:ساعه|دقيقه)|(?:ساعه|دقيقه)\s+و(?:نص|نصف|ربع|تلت|ثلث)",
        s.strip(),
    ))
    if not (has_cue or has_standalone_frac):
        return None
    secs = _parse_duration_seconds(s)
    if not secs or secs <= 0:
        return None
    return ("set_timer", {"seconds": int(secs), "label": ""})


def r_find_file(t):
    m = re.search(
        r"^(?:دور علي ملف|دورلي علي ملف|ابحث عن ملف|فين ملف|لاقي ملف|find file|find the file|search for file|locate file)\s+(.+)$",
        t,
    )
    if not m:
        return None
    q = _clean_name(m.group(1))
    return ("find_file", {"query": q}) if q else None


def r_exit_app(t):
    s = t.strip()
    if re.fullmatch(EXIT_PHRASES, s) or _EXIT_EXTRA.fullmatch(s):
        return ("exit_app", {})
    return None


def r_open_app(t):
    if has(CLOSE, t):
        return None
    if has(_TELEGRAM_DESKTOP, t):
        return ("open_app", {"app": "telegram"})
    app = _find_alias(APPS, t)
    if app and (has(OPEN_ANY, t) or (len(t.split()) <= 3 and _only_app_words(t))):
        return ("open_app", {"app": app})
    app = _only_entity(t, APPS)                                 # bare "firefox" / "the browser"
    if app:
        return ("open_app", {"app": app})
    # Fallback: explicit open <app> for an actually installed .desktop application
    m_open = re.match(r"^(?:" + OPEN_ANY + r")\s+(.+)$", t)
    if m_open:
        cand = _strip_lead(m_open.group(1), {"the", "a", "an", "app", "application", "program", "برنامج", "تطبيق"})
        if cand:
            try:
                from executor.actions import discover_desktop_app
                if discover_desktop_app(cand) is not None:
                    return ("open_app", {"app": cand})
            except Exception:
                pass


RULES = [r_find_file,        # explicit file-search cue ("دور علي ملف" / "find file") before generic web_search
         r_web_search,       # strong, anchored verb; checked before delete_file so "search how to delete a file" is safe
         r_shutdown, r_restart, r_logout, r_empty_trash, r_delete_file,  # dangerous before harmless
         r_take_note, r_set_timer,
         r_media_control, r_window_control,
         r_set_volume, r_set_brightness,
         r_lock_screen, r_sleep, r_screenshot,
         r_wifi_toggle, r_bluetooth_toggle,
         r_get_time, r_get_battery, r_system_status,
         r_unmute, r_mute, r_brightness, r_volume,
         r_create_file, r_open_folder, r_play_media,
         r_send_message, r_open_website, r_close_app, r_open_app,
         r_exit_app]


# --------------------------------------------------------------- public API
# Extra words that hint at a computer command in phrasings the rules do not know ("it is too bright").
# Plain regex on purpose: W() would also feed fuzzy.py's vocabulary and change typo repair.
_CUE_EXTRA = (r"\b(?:bright|brighter|dark|darker|dim|dimmer|loud|louder|quiet|quieter|silence|silent|unmute|"
              r"speakers?|headphones?|folder|window|app|application|program|"
              r"كتم|ساكت|مظلم|منور|عالي|واطي|برنامج|تطبيق|نافذه|شباك)\b")


def command_cue(t):
    """True if the normalized text looks like a computer command (a command verb, a volume/brightness/file/media
    word, or a known app/folder name). Speech with none of these ("what is the capital of France", noise,
    Whisper hallucinations) never wakes the LLM: that call costs ~9 s on a CPU and could only answer unknown."""
    if not t or len(t.split()) > 12:
        return False
    for pat in (OPEN_ANY, CLOSE, PLAY, SEARCH, MAKE, DEL, VOL_OBJ, BRI_OBJ, FOLDER_WORD, FILE, MEDIA_NOUN, _CUE_EXTRA):
        if has(pat, t):
            return True
    return bool(_find_alias(APPS, t) or _find_alias(FOLDERS, t) or _find_alias(WEBSITES, t))


def _prepare(raw):
    t = N(raw)
    t = re.sub(r"\bا\s+(فتح|قفل|عمل|مسح|بحث|رفع)\b", r"ا\1", t)  # repair Whisper split alef prefix
    t = re.sub(r"\bgoogle chrome\b", "chrome", t)                # not a web search
    t = re.sub(r"\bجوجل كروم\b", "كروم", t)
    # Common speech transliterations from English spoken in Arabic context
    t = re.sub(r"\b(?:او\s*بنكا|او\s*بن|اوبن)\b", "open", t)
    t = re.sub(r"\b(?:لكو\s*ليتر|كالكو\s*ليتر|كلكوليتر|كالكيوليتر)\b", "calculator", t)
    t = re.sub(r"\b(?:براوزر|البراوزر)\b", "browser", t)

    # Acoustic Whisper mishearings: "dot txt" -> ".dxt", "dot py" -> ".pi" / ".pie"
    t = re.sub(r"\s*\b(?:dot|\.)\s*(?:dxt|txt)\b", ".txt", t)
    t = re.sub(r"\.(?:dxt|d\s*xt)\b", ".txt", t)
    t = re.sub(r"(?:\s*\b(?:dot|نقطه)\s*|\s*\.\s*)(?:pi|pie)\b", ".py", t)
    # Spoken English "create python/word/json file" misheard by Whisper in Arabic/English
    t = re.sub(r"\b(?:bison|by\s*some|pyson|pysan)\s*files?\b", "python file", t)
    t = re.sub(r"\b(?:bison|by\s*some|pyson|pysan)\b", "python", t)
    t = re.sub(r"\b(?:باي\s*سنفايل|سنفايل|بايز\s*ونفعل|بايزون\s*فعل|بايز\s*فعل)\b", "python file", t)
    t = re.sub(r"\b(?:بلسن|باي\s*سن|بيسون|بايسون|بيشن|بيثون|بايزون)\b", "python", t)
    t = re.sub(r"\b(?:وردفايي|وردفاي|وردفايل)\b", "word file", t)
    t = re.sub(r"\bjason\s+fail\b", "json file", t)
    t = re.sub(r"(?<!واي\s)(?<!الواي\s)\b(?:فايل|فايي|فاي)\b", "file", t)
    t = re.sub(
        r"\b(?:كريات|قريه|تريد)\s+(?=(?:python|json|جيس|جيسن|جيسون|file|ملف|ملفات|وورد|ورد|اكسل|تيكست|تكست|word|excel|text)\b)",
        "create ",
        t,
    )
    # Egyptian Arabic spoken mishearings for excel/sheet & volume commands
    t = re.sub(r"\b(?:ام\s*اللي|املي|ملي|امل)\b", "اعملي", t)
    t = re.sub(r"\b(?:الشيط|شيط|شيث|شد)\b", "شيت", t)
    t = re.sub(r"\b(?:اكسال|اكسيل|إكسيل|إكسال)\b", "اكسل", t)
    t = re.sub(r"\b(?:حالي|هالي)\s+(?:سو|سوت|صو)\b", "علي الصوت", t)
    t = re.sub(r"\bهل\s+(?:يصد|يسد|يست)\b", "علي الصوت", t)
    t = re.sub(r"\b(?:عبن|وبين|ابين)\s+في\s+صبق\b", "open facebook", t)
    # English Whisper mishearings from real session logs (e.g. "Oben brałser", "Hope in YouTube")
    t = t.replace("ł", "l")
    t = re.sub(r"\boben\b", "open", t)
    t = re.sub(r"\bbra[lw]ser\b", "browser", t)
    t = re.sub(
        r"\b(?:hope\s+in|hoping)\s+(?=(?:youtube|google|facebook|twitter|github|gmail|browser|chrome|firefox|files?|terminal|calculator|settings|music|downloads?|documents?|desktop)\b)",
        "open ",
        t,
    )

    # NOTE: We previously had a _repair_whisper_close_open_mishearing() function here
    # that tried to convert "افتح المتصفح" -> "اقفل المتصفح" assuming Whisper mishears
    # "اقفل" as "افتح". However, test data shows "افتح المتصفح" (clean spelling) is a
    # LEGITIMATE open command (user said "open browser" and Whisper got it right).
    # The fuzzy pass already handles typos like "المبصف" -> "المتصفح".
    # Removing the mishearing repair to avoid false positives on legitimate open commands.

    t = re.sub(NOISE, " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _detect_lang(raw, hint=None):
    words = re.findall(r"[A-Za-z]+|[\u0600-\u06FF]+", raw)
    if not words:
        return hint or "en"
    ar = sum(1 for w in words if "\u0600" <= w[0] <= "\u06FF")
    la = len(words) - ar
    if ar != la:
        return "ar" if ar > la else "en"
    return "ar" if "\u0600" <= words[0][0] <= "\u06FF" else "en"  # tie: first word decides


def _out(intent, params, lang, raw):
    return {"intent": intent, "params": params, "lang": lang, "raw_text": raw}


# A NEGATED command must never run: "متفتحش الكروم" (don't open chrome) used to OPEN chrome.
# Egyptian ما/م + ت... + ش,  "لا تفتح", "بلاش", "مش عايز ...", English don't / do not / never.
NEGATED = re.compile(r"\bما ?ت\w+ش\b|\bمت\w+ش\b|\bلا ?ت\w+\b|\bبلاش\b|\bمش (?:عايز|عاوز|محتاج)\b|"
                     r"\b(?:don ?t|do not|never|no need to)\b")          # N() turns don't into "don t"


def parse(text, lang=None, allow_llm=True):
    """text -> {"intent", "params", "lang", "raw_text"}. Never raises.
    No rule matches -> a typo-tolerant second pass (fuzzy.py), then optional LLM,
    then intent "unknown" (safety layer must block it)."""
    raw = text if isinstance(text, str) else ""
    lang = _detect_lang(raw, lang)
    if NEGATED.search(N(raw)):
        return _out("unknown", {}, lang, raw)
    t = _prepare(raw)
    if _INFO_QUESTION.search(t):
        for q_rule in (r_web_search, r_get_time, r_get_battery, r_system_status):
            hit = q_rule(t)
            if hit:
                return _out(hit[0], hit[1], lang, raw)
        return _out("unknown", {}, lang, raw)
    for rule in RULES:
        hit = rule(t)
        if hit:
            return _out(hit[0], hit[1], lang, raw)
    _fuzzy_hit.last_alt = None
    hit = _fuzzy_hit(t)
    if hit:
        if allow_llm and os.getenv("SOUNDOS_LLM") == "1":       # OPTIONAL second opinion on shaky fuzzy hits
            from .llm_fallback import verify_fuzzy
            hit = verify_fuzzy(raw, t, hit, _fuzzy_hit.last_alt)
        if hit:
            return _out(hit[0], hit[1], lang, raw)
        return _out("unknown", {}, lang, raw)                    # LLM disagreed -> fail safe
    hit = _first_clause_hit(raw, allow_llm=allow_llm)
    if hit:
        return _out(hit[0], hit[1], lang, raw)
    if allow_llm and os.getenv("SOUNDOS_LLM") == "1" and command_cue(t):       # OPTIONAL, see llm_fallback.py
        from .llm_fallback import ask_llm
        hit = ask_llm(raw)
        if hit:
            return _out(hit[0], hit[1], lang, raw)
    return _out("unknown", {}, lang, raw)


_fuzzy_warned = False
_CLAUSE_SPLIT = re.compile(r"[\u060c,.\u061f?!;\u061b]+")


def _first_clause_hit(raw, allow_llm=True):
    """Whisper often says the real command and then keeps going with junk ("اقفل، ابح عاماج." / "افتح المتصفح، افضح،").
    When the whole sentence is unknown, the FIRST clause alone is tried. Never for a dangerous intent."""
    clauses = [c.strip() for c in _CLAUSE_SPLIT.split(raw) if c.strip()]
    if len(clauses) < 2:
        return None
    first = parse(clauses[0], allow_llm=allow_llm)
    if first["intent"] == "unknown" or first["intent"] in DANGEROUS:
        return None
    return first["intent"], first["params"]


def _fuzzy_hit(t):
    """Second pass for STT spelling mistakes (المتصفح -> المبصف). Off with SOUNDOS_FUZZY=0.
    A dangerous intent is NEVER accepted from here: a misheard word must not shut the PC down."""
    if os.getenv("SOUNDOS_FUZZY", "1") == "0":
        return None
    try:
        from .fuzzy import variants, repair_open_verb
        for alt in variants(t):
            for rule in RULES:
                hit = rule(alt)
                if hit:
                    if hit[0] not in DANGEROUS:
                        _fuzzy_hit.last_alt = alt                # for the optional LLM second opinion
                        return hit
                    break                                        # dangerous -> try the next variant
        # "hoping down loads" / "oben documents": the English verb "open" came out as gibberish. Only OPENING
        # something may be guessed this way (never close / shutdown / send ...).
        fixed = repair_open_verb(t)
        if fixed:
            for alt in [fixed] + variants(fixed):
                for rule in RULES:
                    hit = rule(alt)
                    if hit:
                        if hit[0] in ("open_app", "open_folder"):
                            _fuzzy_hit.last_alt = alt
                            return hit
                        break
    except Exception as exc:                                     # parser must never raise ...
        global _fuzzy_warned
        if not _fuzzy_warned:                                    # ... but a broken fuzzy.py must not be silent
            _fuzzy_warned = True
            import sys
            print(f"[parser] fuzzy pass disabled by error: {exc!r}", file=sys.stderr)
    return None


YES = W("ايوه", "ايوا", "اه", "اكيد", "تمام", "ماشي", "موافق", "اوكي", "نعم",
        "طبعا", "نفذ", "كمل", "اوكيه", "صح", "ايوه متاكد",
        "عيوه", "عيوا", "ياس", "يس", "yas", "yass", "yus",          # real STT output for "ايوه / yes": 'عيوة، ياس'
        "yes", "yeah", "yep", "sure", "ok", "okay", "confirm", "go ahead")
NO = W("لا", "لاء", "الغي", "الغاء", "بلاش", "مش عايز", "مش عاوز", "متعملش", "ماتعملش", "مش دلوقتي",
       "cancel", "no", "nope", "stop", "don't", "abort", "never mind")


MAX_ANSWER_WORDS = 4      # "yes", "ايوه اكيد", "yes go ahead". A long transcript is noise or leaked prompt, not an answer
_NEG_CONFIRM = re.compile(r"\b(?:مش|ما)\b|\b(?:not|never|don ?t)\b")


def parse_yes_no(text):
    """Answer to a confirmation question: True (yes), False (no), None (unclear).
    Guards the shutdown/delete confirmation: only a SHORT answer counts, so a long garbled
    transcript that happens to contain "صح" or "ok" can never confirm a dangerous action."""
    t = N(text if isinstance(text, str) else "")
    if len(t.split()) > MAX_ANSWER_WORDS:
        return None
    if _NEG_CONFIRM.search(t):
        return False
    y, n = has(YES, t), has(NO, t)
    return True if y and not n else False if n and not y else None
