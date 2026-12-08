"""Dave's voice: text in, BMO-style speech out.

How it works
    1. Piper (offline) speaks each sentence.
    2. Dave's sound is added: pitched up, a light digital edge, a short pause between
       sentences, and a little silence at the start so speakers wake up in time.
    3. It plays in the background, so your program and Dave's animation never freeze.
    4. While it plays, the loudness of the speech is sent to Dave as a "mouth level"
       (0.0 - 1.0), so his mouth moves in time with the words, and what he says also
       appears in his speech bubble.

English is spoken by Piper as described above. ARABIC is spoken by SILMA (see the SILMA block
below): the approved voice, made by a background worker that keeps the model loaded. SILMA's
sound already includes its own effects, so Dave's effects below are not applied to it.

Needs:  pip install piper-tts numpy     and the Piper voice files (see find_voice below).
Playback: Windows uses winsound (built in); Linux uses paplay or aplay.

Public functions never raise (CONTRACT Rule 7). If something is missing (Piper, numpy,
the voice file, a sound player) Dave stays silent and one hint is printed, once.
"""

import atexit
import hashlib
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import wave
from collections import OrderedDict

from .dave_strings import normalize_lang, resolve_lang

try:
    import numpy as np
except Exception:                                  # speaking is switched off without numpy
    np = None

# ---------- Dave's voice (the settings you chose) ----------
VOICES = {                                         # language -> Piper voice
    "en": "en_US-lessac-medium",
    "ar": "ar_JO-kareem-medium",                   # Jordanian Arabic; python -m piper.download_voices ar_JO-kareem-medium
}
LANG_SETTINGS = {                                  # per-language changes to SETTINGS below, e.g.
    # "ar": dict(pitch=2.0),
}
SETTINGS = dict(
    pitch=3.0,         # semitones up (also a little faster)
    crush=2,           # keep every Nth sample: the "handheld console" edge
    bits=10,           # fewer volume steps = grittier
    smooth=2,          # softens the hiss
    wobble=0.15,       # volume flutter (0 = off)
    wobble_hz=9.0,
    pause=0.2,         # seconds of silence after each sentence
    lead=0.15,         # seconds of silence before the voice starts (fast response)
    tail=0.15,         # seconds of silence after the last word: prevents end clipping
)
HOP = 0.02             # the mouth level is measured every 20 ms
BUBBLE = True          # also show what he says in his speech bubble

# ---------- Arabic: SILMA (the approved voice) ----------
SILMA = True                       # Arabic is spoken by SILMA. False = back to the Piper Arabic voice in VOICES.
SILMA_DIR = None                   # the SILMA folder; None = $SILMA_DIR, else D:\work-work\silma-tts (see silma_client.py)
SILMA_CACHE_TAG = "silma-approved-2026-11-27"   # change it to throw away Arabic speech cached from earlier runs
SILMA_MATCH_LOUDNESS = True        # make Arabic as loud as English (Dave's English peaks at 30000 of 32767)
ARABIC_FALLBACK_TO_PIPER = True    # SILMA missing or failing -> use the Piper Arabic voice instead of staying silent

_q = queue.Queue()
_lock = threading.Lock()
_worker = None
_pending = 0           # utterances waiting or playing
_gen = 0               # bumps on stop_speaking(): anything older gets dropped
_current_audio = None  # active _Audio instance for clean shutdown
_tts_status = {"state": "idle", "gen": 0, "error": None}


def _set_tts_status(state: str, gen: int | None = None, error: str | None = None) -> None:
    with _lock:
        _tts_status["state"] = state
        if gen is not None:
            _tts_status["gen"] = gen
        _tts_status["error"] = error


def get_tts_status() -> dict:
    """Return current TTS generation/playback lifecycle state (F-14)."""
    with _lock:
        return dict(_tts_status)
_listeners = []        # extra functions that want the mouth level, e.g. a demo
_warned = set()
_warm_lock = threading.Lock()   # warm-up phrases are made one at a time
_last_level = [-1.0, 0.0]     # last mouth level sent, and when

# =====================================================================
#  In-memory TTS waveform cache (bypasses disk I/O for frequent phrases)
# =====================================================================
try:
    _MAX_IN_MEMORY_CACHE = max(64, int(os.environ.get("SOUNDOS_TTS_CACHE_MAX", "256") or "256"))
except (TypeError, ValueError):
    _MAX_IN_MEMORY_CACHE = 256         # max cached waveforms (LRU)
_IN_MEMORY_AUDIO_CACHE = OrderedDict()   # key -> (samples, rate)
_IN_MEMORY_CACHE_LOCK = threading.Lock()


def _warn(key, message):
    """Print a hint once, never raise."""
    try:
        if key not in _warned:
            _warned.add(key)
            print("[ui_tts voice] " + message, flush=True)
    except Exception:
        pass


# =====================================================================
#  Finding the voice files
# =====================================================================
def find_voice(name):
    """Path of <name>.onnx (its .onnx.json must sit next to it), or None.

    Looked for, in this order:
      $SOUNDOS_VOICE_DIR, <repo>/piper-voices, <repo>/models/piper,
      <repo>/../piper-voices, ~/piper-voices, and the current folder.
    """
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    folders = []
    env = os.environ.get("SOUNDOS_VOICE_DIR")
    if env:
        folders.append(env)
    folders += [os.path.join(root, "piper-voices"),
                os.path.join(root, "models", "piper"),
                os.path.join(os.path.dirname(root), "piper-voices"),
                os.path.join(os.path.expanduser("~"), "piper-voices"),
                os.getcwd()]
    for folder in folders:
        model = os.path.join(folder, name + ".onnx")
        if os.path.isfile(model) and os.path.isfile(model + ".json"):
            return model
    return None


COMMON_PHRASES = (
    "Done!",
    "Opened chrome",
    "Opened firefox",
    "Opened terminal",
    "Opened files",
    "Closed current window",
    "Closed application.",
    "Volume increased.",
    "Volume decreased.",
    "Sound muted.",
    "Brightness increased.",
    "Brightness decreased.",
    "File created.",
    "File deleted.",
    "Searching for",
    "Playing media",
    "Cancelled.",
    "Shut down computer? Say yes or no.",
    "Command blocked for safety.",
    "Sorry, I did not understand that.",
    "Oops, that didn't work.",
)

_loaded_voices = {}
_voice_lock = threading.Lock()


def get_piper_voice(model_path):
    """Load and cache PiperVoice in-memory for ultra-fast, zero-overhead synthesis."""
    if not model_path:
        return None
    with _voice_lock:
        if model_path not in _loaded_voices:
            try:
                from piper import PiperVoice
                _loaded_voices[model_path] = PiperVoice.load(model_path)
            except Exception as e:
                _warn("piper_load", f"Could not load Piper in-memory ({e}); using CLI fallback.")
                return None
        return _loaded_voices.get(model_path)


def has_arabic_voice() -> bool:
    """True when either SILMA or the Piper Arabic voice is available on this machine."""
    try:
        if SILMA and _silma_client() is not None:
            return True
    except Exception:
        pass
    ar_voice = VOICES.get("ar")
    return bool(ar_voice and find_voice(ar_voice) is not None)


# =====================================================================
#  Making the speech
# =====================================================================
def _synth_in_memory(sentence, model):
    """Synthesize one sentence directly in RAM using loaded PiperVoice -> (float32 samples, rate) or None."""
    voice = get_piper_voice(model)
    if voice is None:
        return None
    try:
        try:
            from piper.config import SynthesisConfig
            cfg = SynthesisConfig(length_scale=0.9)
            chunks = voice.synthesize(sentence, syn_config=cfg)
        except Exception:
            chunks = voice.synthesize(sentence)
        parts = [np.frombuffer(c.audio_int16_bytes, dtype=np.int16) for c in chunks]
        if not parts:
            return None
        rate = int(getattr(getattr(voice, "config", None), "sample_rate", 22050) or 22050)
        return np.concatenate(parts).astype(np.float32), rate
    except Exception:
        return None


def _synth_sentence(sentence, model, out_path):
    """Ask Piper to speak one sentence into a WAV file (in-memory first, CLI fallback)."""
    voice = get_piper_voice(model)
    if voice is not None:
        try:
            with wave.open(out_path, "wb") as wav_file:
                if hasattr(voice, "synthesize_wav"):
                    voice.synthesize_wav(sentence, wav_file)
                else:
                    voice.synthesize(sentence, wav_file)
            return
        except Exception:
            pass
    # Piper is hungry for CPU: run it at low priority so Dave's animation and your program stay smooth.
    if sys.platform == "win32":
        extra = dict(creationflags=0x08000000 | 0x00004000)         # no console flash + below-normal priority
    else:
        extra = dict(preexec_fn=lambda: os.nice(10))
    subprocess.run([sys.executable, "-m", "piper", "-m", model, "-f", out_path, "--", sentence],
                   check=True, capture_output=True, timeout=90, **extra)


def _read_wav(path):
    with wave.open(path, "rb") as w:
        rate, channels = w.getframerate(), w.getnchannels()
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32)
    if channels > 1:
        x = x.reshape(-1, channels).mean(axis=1)
    return x, rate


def _write_wav(path, samples, rate):
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(samples.tobytes())


def _settings(lang):
    return dict(SETTINGS, **LANG_SETTINGS.get(lang, {}))


def _dave_sound(x, rate, s):
    """Pitch up, crunch, smooth and wobble one sentence (float samples in, int16 out)."""
    n = max(2, int(len(x) / (2 ** (s["pitch"] / 12))))             # pitch up = read faster
    x = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x)
    crush = max(1, int(s["crush"]))
    if crush > 1:
        x = np.repeat(x[::crush], crush)[:n]                       # hold every Nth sample
    step = 2 ** (16 - int(min(16, max(2, s["bits"]))))
    x = np.round(x / step) * step                                  # fewer volume steps
    if s["smooth"] > 1:
        k = int(s["smooth"])
        x = np.convolve(x, np.ones(k) / k, mode="same")            # takes the hiss off
    if s["wobble"] > 0:
        t = np.arange(len(x)) / rate
        x = x * (1 - s["wobble"] * (0.5 + 0.5 * np.sin(2 * np.pi * s["wobble_hz"] * t)))
    peak = np.max(np.abs(x)) or 1.0
    return np.clip(x / peak * 30000, -32768, 32767).astype(np.int16)


def split_sentences(text):
    """'Hi. I am Dave! Ok?' -> ['Hi.', 'I am Dave!', 'Ok?']  (Piper only pauses at . ! ?)"""
    parts = [p.strip() for p in re.split(r"(?<=[.!?\u061F])\s+", text.strip())]   # \u061F = Arabic ?
    return [p for p in parts if p]


def _cache_path(text, voice_name, settings):
    key = hashlib.sha1(f"{voice_name}|{sorted(settings.items())}|{text}".encode("utf-8")).hexdigest()
    folder = os.path.join(tempfile.gettempdir(), "soundos_dave_voice")
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, key + ".wav")


_key_locks = {}
_key_guard = threading.Lock()


def _key_lock(path):
    with _key_guard:
        return _key_locks.setdefault(path, threading.Lock())


_silma_voice = None
_silma_lock = threading.Lock()


def _silma_client():
    """The one SILMA worker (started on first use), or None when SILMA is not installed here."""
    global _silma_voice
    with _silma_lock:
        if _silma_voice is None:
            try:
                from .silma_client import SilmaVoice
                voice = SilmaVoice(SILMA_DIR, request_timeout=600, startup_timeout=600)
            except Exception as e:
                _warn("silma-import", f"SILMA client could not be loaded ({type(e).__name__}: {e}).")
                return None
            if not voice.available():
                if SILMA_DIR or os.environ.get("SILMA_DIR"):
                    _warn("silma-missing", f"SILMA is not installed here (looked for {voice.python} and {voice.worker}). "
                                           "Check SILMA_DIR or install it.")
                return None                    # not remembered: installing it later is noticed without a restart
            voice.start()                      # loads the model in the background, once
            atexit.register(voice.stop)
            _silma_voice = voice
        return _silma_voice


def _render_silma(text, lang, gen):
    """Dave's Arabic through SILMA: (path, samples, rate) or None.

    SILMA gets the WHOLE text (it splits long text itself) and returns the approved voice with the
    approved effects and padding already in it, so _dave_sound() is NOT applied here. Only two things
    are done to match Dave's other voice: the same loudness, and the same silence before the first word
    (his speakers need it to wake up before the voice starts).
    """
    settings = dict(tag=SILMA_CACHE_TAG, lead=_settings(lang)["lead"], loud=SILMA_MATCH_LOUDNESS)
    if gen is not None and gen != _gen:
        _set_tts_status("cancelled", gen)
        return None
    path = _cache_path(text, "silma", settings)
    with _key_lock(path):
        if gen is not None and gen != _gen:
            _set_tts_status("cancelled", gen)
            return None
        if os.path.isfile(path):
            x, rate = _read_wav(path)
            return path, x.astype(np.int16), rate
        client = _silma_client()
        if client is None:
            return None
        req = client.synthesize(text)
        while not req.done.wait(0.1):
            if gen is not None and gen != _gen:
                if hasattr(req, "cancel"):
                    try:
                        req.cancel()
                    except Exception:
                        pass
                _set_tts_status("cancelled", gen)
                return None
        if gen is not None and gen != _gen:
            _set_tts_status("cancelled", gen)
            return None
        if not req.ok:
            _warn("silma-fail-" + str(req.error)[:40], f"SILMA could not speak ({req.error}).")
            return None
        x, rate = _read_wav(req.path)
        if SILMA_MATCH_LOUDNESS:
            x = x / (np.max(np.abs(x)) or 1.0) * 30000
        first = int(np.argmax(np.abs(x) > 0)) if np.any(x) else 0       # silence SILMA already put before the voice
        missing = int(rate * settings["lead"]) - first
        if missing > 0:
            x = np.concatenate((np.zeros(missing, dtype=x.dtype), x))
        samples = np.clip(x, -32768, 32767).astype(np.int16)
        tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"      # write whole, then swap in: no half files
        _write_wav(tmp, samples, rate)
        os.replace(tmp, path)
        return path, samples, rate


def _in_memory_cache_get(key):
    """Get waveform from in-memory LRU cache. Returns (samples, rate) or None."""
    with _IN_MEMORY_CACHE_LOCK:
        if key in _IN_MEMORY_AUDIO_CACHE:
            # Move to end (most recently used)
            value = _IN_MEMORY_AUDIO_CACHE.pop(key)
            _IN_MEMORY_AUDIO_CACHE[key] = value
            return value
    return None


def _in_memory_cache_put(key, samples, rate):
    """Put waveform into in-memory LRU cache."""
    with _IN_MEMORY_CACHE_LOCK:
        if key in _IN_MEMORY_AUDIO_CACHE:
            _IN_MEMORY_AUDIO_CACHE.pop(key)
        elif len(_IN_MEMORY_AUDIO_CACHE) >= _MAX_IN_MEMORY_CACHE:
            _IN_MEMORY_AUDIO_CACHE.popitem(last=False)  # Remove least recently used
        _IN_MEMORY_AUDIO_CACHE[key] = (samples, rate)


def _render_cache_key(text, voice_name, settings):
    """Generate cache key for in-memory cache (same as disk cache)."""
    return hashlib.sha1(f"{voice_name}|{sorted(settings.items())}|{text}".encode("utf-8")).hexdigest()


def render(text, lang="en", gen=None):
    """Dave saying `text`: returns (path of a WAV file, samples, sample rate), or None.

    Finished speech is kept in a cache folder, so a phrase he has said before is instant.
    `gen` is only used by the speech worker so that stop_speaking() can end a long wait for SILMA.
    """
    lang = resolve_lang(text, lang)
    if lang == "ar" and SILMA:
        made = _render_silma(text, lang, gen)
        if made is not None or not ARABIC_FALLBACK_TO_PIPER or (gen is not None and gen != _gen):
            return made
        # SILMA is missing or failed: carry on with the Piper Arabic voice below
    voice_name = VOICES.get(lang)
    if voice_name is None:
        _warn("lang-" + str(lang), f"No voice for language '{lang}' yet.")
        return None
    settings = _settings(lang)

    path = _cache_path(text, voice_name, settings)
    # Try in-memory cache first (fastest - bypasses synthesis), always returning a valid WAV path
    cache_key = _render_cache_key(text, voice_name, settings)
    cached = _in_memory_cache_get(cache_key)
    if cached is not None:
        samples, rate = cached
        if not os.path.isfile(path):
            tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
            _write_wav(tmp, samples, rate)
            os.replace(tmp, path)
        return path, samples, rate

    with _key_lock(path):                       # the same phrase is only ever made once at a time
        if os.path.isfile(path):
            x, rate = _read_wav(path)
            # Populate in-memory cache on disk cache hit
            _in_memory_cache_put(cache_key, x.astype(np.int16), rate)
            return path, x.astype(np.int16), rate
        made = _make(text, voice_name, path, settings)
        if made is not None:
            # Populate in-memory cache on new synthesis
            _in_memory_cache_put(cache_key, made[1], made[2])
        return made


def _make(text, voice_name, path, settings):
    model = find_voice(voice_name)
    if model is None:
        _warn("nofile-" + voice_name,
              f"Voice file {voice_name}.onnx not found. Download it:  python -m piper.download_voices "
              f"{voice_name}   and put it (with its .onnx.json) in a 'piper-voices' folder next to the "
              "repo, or set SOUNDOS_VOICE_DIR.")
        return None
    pieces, rate = [], None
    tmp_dir = None
    try:
        for i, sentence in enumerate(split_sentences(text)):
            mem = _synth_in_memory(sentence, model)
            if mem is not None:
                x, rate = mem
            else:
                if tmp_dir is None:
                    tmp_dir = tempfile.TemporaryDirectory()
                raw = os.path.join(tmp_dir.name, f"s{i}.wav")
                _synth_sentence(sentence, model, raw)
                x, rate = _read_wav(raw)
            if pieces:
                pieces.append(np.zeros(int(rate * settings["pause"]), dtype=np.int16))
            pieces.append(_dave_sound(x, rate, settings))
    finally:
        if tmp_dir is not None:
            tmp_dir.cleanup()
    if rate is None:
        return None
    pieces.insert(0, np.zeros(int(rate * settings["lead"]), dtype=np.int16))
    pieces.append(np.zeros(int(rate * settings.get("tail", 0.0)), dtype=np.int16))
    samples = np.concatenate(pieces)
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"     # write whole, then swap in: no half files
    _write_wav(tmp, samples, rate)
    os.replace(tmp, path)
    return path, samples, rate


def mouth_envelope(samples, rate):
    """How wide the mouth should be, 0.0 - 1.0, for every 20 ms of the speech."""
    n = max(1, int(rate * HOP))
    m = len(samples) // n
    if m == 0:
        return []
    x = samples[:m * n].astype(np.float32).reshape(m, n)
    rms = np.sqrt((x ** 2).mean(axis=1))
    top = float(np.percentile(rms, 95)) or 1.0
    env = np.clip(rms / top, 0.0, 1.0)
    return list(np.convolve(env, [0.25, 0.5, 0.25], mode="same"))   # a little smoothing: no flicker


# =====================================================================
#  Playing it, and telling the Daves how wide to open their mouths
# =====================================================================
class _Audio:
    """One WAV file playing in the background."""

    def __init__(self, path, seconds):
        self.proc, self.end, self.win = None, time.perf_counter() + seconds + 0.15, False
        if sys.platform == "win32":
            import winsound
            winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC)
            self.win = True
            return
        for cmd in (["paplay", path], ["aplay", "-q", path]):
            if shutil.which(cmd[0]):
                self.proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return
        _warn("player", "No sound player found. Install one:  sudo apt install pulseaudio-utils alsa-utils")

    def alive(self):
        if self.proc is not None:
            return self.proc.poll() is None
        return self.win and time.perf_counter() < self.end

    def stop(self):
        try:
            if self.win:
                import winsound
                winsound.PlaySound(None, winsound.SND_PURGE)
            if self.proc is not None and self.proc.poll() is None:
                self.proc.terminate()
        except Exception:
            pass


def _dave_desktop():
    """The desktop Dave module, if the program has loaded it (else None)."""
    return sys.modules.get((__package__ or "ui_tts") + ".dave_desktop")


def _mouth(level):
    """Tell Dave (and any listener) how open his mouth is."""
    level = round(float(level), 2)
    now = time.perf_counter()
    last, last_t = _last_level
    changed = abs(level - last) >= 0.02 or (level == 0.0) != (last == 0.0)
    if not changed and now - last_t < 0.15:
        return                                           # nothing new (he still gets a sign of life every 0.15 s)
    _last_level[0], _last_level[1] = level, now
    for fn in [getattr(_dave_desktop(), "set_mouth", None)] + list(_listeners):
        if callable(fn):
            try:
                fn(level)
            except Exception:
                pass


def _tell_language(lang):
    """Dave's words (bubbles, click lines, menu) follow the language he is speaking."""
    try:
        fn = getattr(_dave_desktop(), "set_language", None)
        if callable(fn):
            fn(lang)
    except Exception:
        pass


def _bubble(text, seconds):
    """Show `text` in Dave's speech bubble."""
    if not BUBBLE:
        return
    try:
        fn = getattr(_dave_desktop(), "say", None)
        if callable(fn):
            fn(text, seconds)
    except Exception:
        pass


def _play(samples_path, samples, rate, gen, text=""):
    global _current_audio
    seconds = len(samples) / rate
    env = mouth_envelope(samples, rate)
    audio = _Audio(samples_path, seconds)
    if not audio.alive():
        _set_tts_status("playback_failed", gen, "Audio player failed to start")
        return
    _set_tts_status("playback_started", gen)
    with _lock:
        _current_audio = audio
    _bubble(text, seconds + 0.3)
    t0 = time.perf_counter()
    try:
        while audio.alive() and gen == _gen:
            i = int((time.perf_counter() - t0) / HOP)
            _mouth(env[i] if 0 <= i < len(env) else 0.0)
            time.sleep(0.016)
    finally:
        with _lock:
            if _current_audio is audio:
                _current_audio = None
        if gen != _gen:
            audio.stop()                                 # interrupted by stop_speaking()
            _set_tts_status("cancelled", gen)
        else:
            _set_tts_status("playback_completed", gen)
        _mouth(0.0)


def preload_common_phrases() -> None:
    """Pre-warm in-memory cache with frequent bilingual phrases for instant playback.
    Called during startup to eliminate first-use latency for common responses."""
    if np is None:
        return

    # Essential bilingual phrases that should be instant
    phrases = {
        "en": [
            "Yes?",
            "Done.",
            "Cancelled.",
            "Failed.",
            "Sorry, I did not understand that.",
            "Goodbye!",
        ],
        "ar": [
            "نعم؟",
            "تم.",
            "تم الإلغاء.",
            "فشل.",
            "مفهمتش.",
            "مع السلامة!",
        ],
    }

    for lang, texts in phrases.items():
        for text in texts:
            try:
                warm(text, lang)
            except Exception:
                pass


def _run_worker():
    global _pending
    while True:
        text, lang, gen, deadline = _q.get()
        try:
            if gen == _gen:
                _set_tts_status("generation_started", gen)
                t_start = time.perf_counter()
                made = render(text, lang, gen)
                if gen != _gen:
                    _set_tts_status("cancelled", gen)
                elif made is None:
                    _set_tts_status("generation_failed", gen, "No rendered audio")
                else:
                    _set_tts_status("generation_completed", gen)
                if os.environ.get("DAVE_DEBUG"):
                    print(f"[voice] {lang}: made in {time.perf_counter() - t_start:.1f} s: {text[:40]!r}", flush=True)
                if deadline is not None and time.perf_counter() > deadline:
                    pass                                     # a greeting or click line that came too late: skip it
                elif made is not None and gen == _gen:
                    _play(made[0], made[1], made[2], gen, text)
                elif made is None and gen == _gen:        # no sound possible: at least show the words
                    seconds = max(2.0, 0.07 * len(text))
                    _bubble(text, seconds)
                    end = time.perf_counter() + seconds
                    while time.perf_counter() < end and gen == _gen:
                        time.sleep(0.05)
        except Exception as e:
            hint = "  Is piper-tts installed?  python -m pip install piper-tts" if (
                isinstance(e, (ImportError, ModuleNotFoundError)) or "piper" in str(e).lower()
            ) else ""
            _set_tts_status("generation_failed", gen, f"{type(e).__name__}: {e}")
            _warn("fail", f"Could not speak ({type(e).__name__}: {e}).{hint}")
        finally:
            with _lock:
                _pending -= 1


# =====================================================================
#  Public functions
# =====================================================================
def speak(text, lang=None, patience=None) -> bool:
    """Dave says `text` in `lang` ('en', 'ar', 'ar-EG'... or None / 'auto' to guess it from the
    letters). Returns at once; the speech plays in the background and also appears in his
    speech bubble. Several calls play one after the other. His own words (bubbles, menu)
    switch to the same language.

    Returns False only if nothing at all can be done (numpy missing), so that the caller
    can fall back to printing. A language with no voice yet (e.g. Arabic) still shows the
    words in his bubble, silently.

    `patience` (seconds) is for small talk such as his greeting and click lines: if he is already
    busy talking, the line is skipped, and if it is not ready to play within `patience` seconds
    it is skipped too (a "hi" that arrives ten seconds late is worse than none). Leave it out
    for real answers: those always wait their turn."""
    global _pending, _worker
    try:
        if text is None:
            return True
        text = str(text).strip()
        if not text:
            return True
        if np is None:
            _warn("numpy", "numpy is missing, so Dave can't speak:  python -m pip install numpy")
            return False
        lang = resolve_lang(text, lang)
        _tell_language(lang)
        with _lock:
            if patience is not None and _pending > 0:
                return True                      # small talk never queues up behind something else
            _pending += 1
            if _worker is None or not _worker.is_alive():
                _worker = threading.Thread(target=_run_worker, daemon=True)
                _worker.start()
        _q.put((text, lang, _gen, None if patience is None else time.perf_counter() + float(patience)))
        return True
    except Exception:
        return False


def preload_arabic() -> None:
    """Start loading the Arabic voice (SILMA or Piper ar_JO) in the background NOW."""
    try:
        if np is None:
            return
        if SILMA and _silma_client() is not None:
            return
        ar_voice = VOICES.get("ar")
        if ar_voice:
            threading.Thread(target=lambda: get_piper_voice(find_voice(ar_voice)), daemon=True).start()
    except Exception:
        pass


def _warm_one(text, lang):
    try:
        with _warm_lock:
            render(text, lang)
    except Exception:
        pass


def warm(text, lang=None) -> None:
    """Get a phrase ready in the background (without playing it), so Dave can say it
    instantly later. Never raises."""
    try:
        text = str(text).strip()
        if text and np is not None:
            threading.Thread(target=_warm_one, args=(text, lang), daemon=True).start()
    except Exception:
        pass


def is_speaking() -> bool:
    """True from the moment speak() is called until the last word has played.
    The microphone code can use this to avoid listening to Dave himself."""
    try:
        return _pending > 0
    except Exception:
        return False


def stop_speaking() -> None:
    """Cut Dave off, close his speech bubble, and forget everything that was waiting."""
    global _gen
    try:
        _gen += 1
        with _lock:
            cur = _current_audio
        if cur is not None:
            cur.stop()
        fn = getattr(_dave_desktop(), "hush", None)
        if callable(fn):
            fn()
    except Exception:
        pass


def shutdown(timeout: float = 0.5) -> None:
    """Gracefully stop active playback and wait briefly for the worker to go idle before exit."""
    try:
        stop_speaking()
        deadline = time.monotonic() + max(0.0, float(timeout))
        while time.monotonic() < deadline:
            with _lock:
                if _pending <= 0:
                    break
            time.sleep(0.02)
    except Exception:
        pass


def add_listener(fn) -> None:
    """Optional: fn(level) is called with the mouth level (0.0 - 1.0) while Dave speaks."""
    try:
        _listeners.append(fn)
    except Exception:
        pass