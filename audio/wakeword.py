"""
audio/wakeword.py - Lightweight wake-word detection for Sound OS.

Detection modes, tried in order:
    1. openwakeword  - if SOUNDOS_WAKEWORD_MODEL is set and the package works
    2. energy/Enter  - fallback: wakes on a sustained loud sound (voice/clap)
                       OR when the user presses Enter in the terminal
    3. Enter only    - if no microphone is usable

Optional environment variables:
    SOUNDOS_WAKEWORD_MODEL      openwakeword model name (e.g. "hey_jarvis")
                                or path to a .onnx/.tflite file. Unset -> fallback.
    SOUNDOS_WAKE_THRESHOLD      openwakeword score threshold   (default: 0.5)
    SOUNDOS_WAKE_ENERGY_RMS     fixed RMS threshold for energy fallback
                                (default: auto-calibrated from ambient noise)
    SOUNDOS_SPECTRAL_GATE       enable spectral gating for noise reduction (default: 1)

CONTRACT.md Rule 1: wait_for_wake_word() NEVER raises. (KeyboardInterrupt is
deliberately not swallowed so Ctrl+C can still stop the program.)
"""

import logging
import os
import re
import select
import sys
import tempfile
import threading
import time
from typing import Optional, List

import numpy as np

from .recorder import SAMPLE_WIDTH, MicStream, compute_threshold, rms, record_utterance, compute_spectral_threshold, spectral_gate

WAKE_BLOCK_SAMPLES = 1280        # 80 ms - frame size expected by openwakeword
ENERGY_TRIGGER_BLOCKS = 3        # ~240 ms of sustained loudness
CALIBRATION_BLOCKS = 8           # ~640 ms ambient measurement

# Spectral VAD parameters for wake word detection
WAKE_SPECTRAL_FLOOR_DB = -45.0   # slightly lower floor for wake detection (more sensitive)
WAKE_SPECTRAL_GATE_DB = -20.0    # gating threshold in dB

_oww_model = None                # cached openwakeword model
_oww_failed = False              # don't retry loading after a failure


# Configure module logger
_logger = logging.getLogger(__name__)
_logger.addHandler(logging.NullHandler())  # No output by default; apps configure handlers


def _log(msg: str, level: int = logging.DEBUG) -> None:
    """Log a message at the given level. Uses stderr fallback if no handlers configured."""
    try:
        _logger.log(level, msg)
    except Exception:
        # Fallback to stderr if logging fails
        try:
            print(f"[audio] {msg}", file=sys.stderr)
        except Exception:
            pass


# --------------------------------------------------------------------------- #
# Enter-key helper
# --------------------------------------------------------------------------- #
def _enter_pressed() -> bool:
    """Non-blocking check for Enter on stdin (only when stdin is a TTY)."""
    try:
        if not sys.stdin or not sys.stdin.isatty():
            return False
        ready, _, _ = select.select([sys.stdin], [], [], 0)
        if ready:
            sys.stdin.readline()
            return True
    except (OSError, ValueError, AttributeError):
        # OSError: select error, ValueError: invalid file descriptor
        # AttributeError: stdin missing isatty method
        pass
    return False


def _stdin_is_tty() -> bool:
    try:
        return bool(sys.stdin and sys.stdin.isatty())
    except (OSError, AttributeError, ValueError):
        # OSError: stdin error, AttributeError: missing isatty, ValueError: invalid stdin
        return False


# --------------------------------------------------------------------------- #
# openwakeword
# --------------------------------------------------------------------------- #
def _load_oww():
    """Load (and cache) the openwakeword model. Returns None if unavailable."""
    global _oww_model, _oww_failed
    if _oww_model is not None or _oww_failed:
        return _oww_model

    spec = os.environ.get("SOUNDOS_WAKEWORD_MODEL", "").strip()
    if not spec:
        _oww_failed = True
        return None

    try:
        import openwakeword  # noqa: F401
        from openwakeword.model import Model

        def build():
            try:
                return Model(wakeword_models=[spec], inference_framework="onnx")
            except TypeError:
                return Model(wakeword_models=[spec])

        try:
            _oww_model = build()
        except (ImportError, OSError, RuntimeError, ValueError, TypeError) as exc:
            # ImportError: model file not found, OSError: onnx runtime error
            # RuntimeError: inference error, ValueError/TypeError: invalid model config
            # Try downloading if spec is a named model and download helper is available
            try:
                from openwakeword.utils import download_models
                download_models([spec])
                _oww_model = build()
            except (ImportError, OSError, RuntimeError, ValueError, TypeError):
                _oww_model = None
        _log(f"openwakeword model loaded: {spec}")
    except (ImportError, OSError, RuntimeError) as exc:
        _log(f"openwakeword unavailable ({exc}); using fallback")
        _oww_model = None
        _oww_failed = True
    return _oww_model


def _wait_openwakeword(model) -> bool:
    """Block until the wake word fires. Returns False if mic/model failed."""
    import numpy as np

    try:
        threshold = float(os.environ.get("SOUNDOS_WAKE_THRESHOLD", "0.5"))
    except (ValueError, TypeError):
        # ValueError: invalid float format, TypeError: None or non-string
        threshold = 0.5

    mic = MicStream(WAKE_BLOCK_SAMPLES)
    if not mic.open():
        return False
    _log("Listening for wake word... (press Enter to skip)")
    try:
        try:
            model.reset()
        except (AttributeError, RuntimeError, OSError):
            # AttributeError: no reset method, RuntimeError/OSError: reset failed
            pass
        while True:
            block = mic.read()
            if block is None:
                return False
            frame = np.frombuffer(block, dtype=np.int16)
            scores = model.predict(frame)
            if any(float(v) >= threshold for v in scores.values()):
                return True
            if _enter_pressed():
                return True
    finally:
        mic.close()


_NOT_A_CALL_RE = re.compile(
    r"^(?:said|says|told|tells|asked|thinks|is|was|wants|did|does|do not|don t|dont|never|not|"
    r"قال|قالت|يقول|تقول|طلب|لا|مش|ما)\b"
)
_TALK_ABOUT_PREFIX_RE = re.compile(
    r"^(?:قال|قالت|يقول|تقول|طلب|سمعت|بيقول|بتقول)\s+(?:ديف|دايف|داف)\b"
)

# --------------------------------------------------------------------------- #
# Wake phrase detection via STT + Energy/Enter fallback
# --------------------------------------------------------------------------- #
_WEAK_NAME_WORDS = {"day", "they", "theyve", "date", "deaf"}      # only matched alone/<=2 words or with call prefix
_CALL_PREFIXES = {"hey", "hay", "hi", "ay", "ok", "okay", "ya", "yah", "hello"}
_last_wake_lang = "en"


def get_last_wake_lang() -> str:
    """Return language ('ar' or 'en') of the most recent wake phrase."""
    return _last_wake_lang


def _weak_wake_call(words) -> bool:
    """True for a clip that is plausibly "Dave" misheard as a common word: only that word (+ one more), or an
    explicit "hey/hi/ok <weak word>" opening. Never a weak word buried inside a sentence."""
    if not any(w in _WEAK_NAME_WORDS for w in words):
        return False
    if len(words) <= 2:
        return True
    return words[0] in _CALL_PREFIXES and words[1] in _WEAK_NAME_WORDS


def _is_wake_word(text: str) -> bool:
    """Check if recognized speech contains wake word trigger with robust phonetic & dialect support."""
    if not text:
        return False
    norm = text.lower().strip()
    clean = re.sub(r"[^\w\s\u0621-\u064A]", " ", norm)

    # 0. Conversation ABOUT Dave (reporting verbs like 'قال ديف', 'Dave said') -> not a wake call
    if _TALK_ABOUT_PREFIX_RE.search(clean):
        return False
    words = clean.split()

    # 1. Custom wake word from env
    custom = os.environ.get("SOUNDOS_WAKEWORD", "").lower().strip()
    if custom and custom in clean:
        return True

    # Check model name env (e.g. SOUNDOS_WAKEWORD_MODEL=hey_dave)
    model_env = os.environ.get("SOUNDOS_WAKEWORD_MODEL", "").lower().replace("_", " ").strip()
    if model_env and model_env in clean:
        return True

    # 2. Individual name tokens (English + Arabic speech variants of Dave)
    name_tokens = {
        "dave", "daves", "dev", "david", "dafe",
        "ديف", "دايف", "ديب", "ديفيد", "ضيف", "الديف", "ديڤ", "داف", "ديفز"
    }
    if any(w in name_tokens for w in words):
        return True

    # Whisper often writes "Dave" as day / they / date / deaf. Those are ordinary English words, so they only count
    # as a call when the clip is just that (<= 2 words: "day", "hey day") or it starts with "hey/hi/ok <weak word>"
    # ("hey day, volume up"). Inside a sentence ("have a nice day", "what day is it") they never wake Dave.
    if _weak_wake_call(words):
        return True

    # 3. Substring match for 'dav' or 'ديف'
    if any("dav" in w or "ديف" in w or "ديڤ" in w for w in words):
        return True

    # 4. Phrasal triggers
    triggers = [
        "dave", "hey dave", "hay dave", "hi dave", "hello dave", "ok dave", "ya dave",
        "hey day", "hay day", "hey deep", "hay deep", "hey they", "a dave",
        "hey diff", "hay diff", "hey deaf", "hay deaf", "hey dive", "hay dive",
        "hey def", "hay def", "hey deb", "hay deb", "hey babe", "hay babe",
        "dev", "hey dev", "hay dev", "hi dev",
        "david", "hey david", "hay david", "hi david",
        "jarvis", "hey jarvis", "hi jarvis",
        "sound os", "soundos",
        "ديف", "دايف", "هاي ديف", "هايديف", "هي ديف", "اي ديف", "ايه ديف", "هدايف",
        "يا ديف", "ياديف", "الو ديف", "ياعم ديف", "يا عم ديف", "هيديف", "اهلا ديف",
    ]
    # Latin triggers must be WHOLE words ("dev" must not fire inside "device" or "developer").
    if any((re.search(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])", clean) if t.isascii() else t in clean)
           for t in triggers):
        return True

    # 5. Regex pattern matching (prefix + name)
    if re.search(r"\b(hey|hay|hi|ay|hello|ok|okay|ya|yah|a)?\s*(dave|daves|dev|david|dafe)\b", clean):
        return True
    if re.search(r"\b(hey|hay|hi|ay|hello|ok|okay|ya|yah)\s+(day|deep|diff|def|deaf|dive|deb|babe)\b", clean):
        return True
    if re.search(r"\b(هاي|هي|اي|ايه|يا|الو|ياعم|يا عم|اهلا)?\s*(ديف|دايف|ديب|ضيف|ديڤ)\b", clean):
        return True

    return False


DEFAULT_MAX_SECONDS = 2.2
DEFAULT_WAKE_SILENCE_BLOCKS = 7
MIN_WAKE_SILENCE_BLOCKS, MAX_WAKE_SILENCE_BLOCKS = 1, 100


def get_wake_silence_blocks() -> int:
    """Read SOUNDOS_WAKE_SILENCE_BLOCKS safely; invalid or <= 0 values fall back to 7, clamped to [1, 100]."""
    raw = os.environ.get("SOUNDOS_WAKE_SILENCE_BLOCKS")
    if raw is None or raw.strip() == "":
        return DEFAULT_WAKE_SILENCE_BLOCKS
    try:
        val = int(raw.strip())
    except (ValueError, TypeError):
        return DEFAULT_WAKE_SILENCE_BLOCKS
    if val < MIN_WAKE_SILENCE_BLOCKS:
        return DEFAULT_WAKE_SILENCE_BLOCKS
    return min(val, MAX_WAKE_SILENCE_BLOCKS)
MIN_MAX_SECONDS, MAX_MAX_SECONDS = 0.8, 5.0


def get_wake_max_seconds() -> float:
    """Read SOUNDOS_WAKE_MAX_SECONDS on every call; invalid values fall back to 2.2."""
    raw = os.environ.get("SOUNDOS_WAKE_MAX_SECONDS")
    if raw is None or raw.strip() == "":
        return DEFAULT_MAX_SECONDS
    try:
        val = float(raw)
        if val != val or not (MIN_MAX_SECONDS <= val <= MAX_MAX_SECONDS):
            return DEFAULT_MAX_SECONDS
        return val
    except (ValueError, TypeError):
        return DEFAULT_MAX_SECONDS


PENDING_TTL_SECONDS = 5.0
_pending_command = None      # (command_str, timestamp) | None
_pending_audio = None        # (audio_arr, timestamp) | None
_pending_meta = None         # (dict, timestamp) | None
_pending_lock = threading.Lock()


def set_pending(
    command: Optional[str],
    audio=None,
    lang: Optional[str] = None,
    confidence: Optional[float] = None,
) -> None:
    """Store pre-captured command, audio, and STT metadata with timestamp."""
    global _pending_command, _pending_audio, _pending_meta
    with _pending_lock:
        now = time.monotonic()
        _pending_command = (command, now) if command else None
        _pending_audio = (audio, now) if audio is not None else None
        if command:
            _pending_meta = ({"lang": lang, "confidence": confidence}, now)
        else:
            _pending_meta = None


set_pending_command = set_pending


def consume_pending(ttl: float = PENDING_TTL_SECONDS) -> Optional[str]:
    """Retrieve and clear any command pre-captured during wake detection in a thread-safe way.
    Expires if older than ttl seconds."""
    global _pending_command
    with _pending_lock:
        if _pending_command is None:
            return None
        if isinstance(_pending_command, tuple) and len(_pending_command) == 2:
            cmd, ts = _pending_command
            _pending_command = None
            if time.monotonic() - ts > ttl:
                return None
            return cmd
        cmd = _pending_command
        _pending_command = None
        return cmd


get_pending_command = consume_pending


def get_pending_audio(ttl: float = PENDING_TTL_SECONDS):
    """The audio (float32 array) behind the command returned by get_pending_command(), or None."""
    global _pending_audio
    with _pending_lock:
        if _pending_audio is None:
            return None
        if isinstance(_pending_audio, tuple) and len(_pending_audio) == 2:
            audio, ts = _pending_audio
            _pending_audio = None
            if time.monotonic() - ts > ttl:
                return None
            return audio
        audio = _pending_audio
        _pending_audio = None
        return audio


def get_pending_meta(ttl: float = PENDING_TTL_SECONDS) -> Optional[dict]:
    """Retrieve and clear STT metadata (lang, confidence) for the pending command, or None."""
    global _pending_meta
    with _pending_lock:
        if _pending_meta is None:
            return None
        if isinstance(_pending_meta, tuple) and len(_pending_meta) == 2:
            meta, ts = _pending_meta
            _pending_meta = None
            if time.monotonic() - ts > ttl:
                return None
            return dict(meta)
        meta = _pending_meta
        _pending_meta = None
        return dict(meta) if isinstance(meta, dict) else None


def _extract_stt_text(res) -> str:
    """Safely extract transcript text whether STT returns dict, tuple, or string."""
    if isinstance(res, dict):
        return str(res.get("text", "") or "")
    if isinstance(res, (tuple, list)) and len(res) > 0:
        return str(res[0] or "")
    return str(res or "")


def _strip_wake_word(text: str) -> str:
    """Remove leading/trailing wake word phrases from text (e.g. 'Hey Dave open browser' -> 'open browser')."""
    norm = text.strip()
    patterns = [
        r"^(?:hey|hay|hi|ay|hello|ok|okay)?\s*(?:dave|dev|david|dafe|day)\s*[،,.:\-]?\s*",
        r"^(?:هاي|هي|يا|الو)?\s*(?:ديف|دايف|ديب)\s*[،,.:\-]?\s*",
        r"\s*[،,.:\-]?\s*(?:hey|hay|hi|ay|hello|ok|okay)?\s*(?:dave|dev|david|dafe|day)$",
        r"\s*[،,.:\-]?\s*(?:هاي|هي|يا|الو)?\s*(?:ديف|دايف|ديب)$",
    ]
    for p in patterns:
        norm = re.sub(p, "", norm, flags=re.IGNORECASE).strip()
    return norm


# Commands that must NEVER start from ambient speech (TV, a conversation, a hallucination): the user has to
# say "Hey Dave" first. Real log: 'Send the message.' was executed as a "direct command" with no wake word.
DIRECT_BLOCKED = {"shutdown", "delete_file", "restart", "logout", "empty_trash", "sleep", "lock_screen", "send_message", "close_app"}
# close_app is only blocked when it would close "the current window" ("اقفل" alone is a very common Arabic word
# in conversation). Closing a NAMED app ("اقفل المتصفح") works without the wake word.
# SOUNDOS_DIRECT_ALLOW=close_app (comma list) lets you allow more yourself.


def _classify(text: str, full_decode=None):
    """Decide what a wake-listening clip is. Returns (kind, payload):
         ("wake", command_or_None)   "Hey Dave" (+ an optional command said in the same breath)
         ("direct", text)            a safe command said without the wake word
         ("needs_wake", (intent, text))  a risky command said without the wake word -> ignored
         ("heard", text)             nothing usable

    The first decode is the fast English-prompted wake decode. An Arabic command comes out of it as Latin
    gibberish ('Hoping down loads' for 'افتح التحميلات'), so if it is not a wake word we decode the same audio
    again with the full, language-aware decoder (`full_decode`) before giving up. SOUNDOS_NO_DIRECT=1 turns the
    no-wake-word mode off completely."""
    from intent_parser import parse
    if _is_wake_word(text):
        cmd = _strip_wake_word(text)
        if cmd and _NOT_A_CALL_RE.match(cmd):
            return ("needs_wake", ("talk_about_dave", text))
        return ("wake", cmd if cmd and parse(cmd, allow_llm=False)["intent"] != "unknown" else None)
    def verdict(cand):
        res = parse(cand, allow_llm=False)
        intent = res["intent"]
        if intent == "unknown":
            return None
        allowed = {x.strip() for x in os.environ.get("SOUNDOS_DIRECT_ALLOW", "").split(",") if x.strip()}
        risky = intent in DIRECT_BLOCKED - allowed
        if intent == "close_app" and res["params"].get("app") != "current":
            risky = False
        if risky or os.environ.get("SOUNDOS_NO_DIRECT") == "1":
            return ("needs_wake", (intent, cand))
        return ("direct", cand)

    first = verdict(text)
    if first:
        return first
    if full_decode is None:
        return ("heard", text)
    try:                                           # only now: the slower second decode
        second = full_decode()
    except (RuntimeError, OSError, ValueError, ImportError, AttributeError) as exc:
        # RuntimeError/OSError: STT backend error, ValueError: invalid audio
        # ImportError: missing module, AttributeError: missing method
        _log(f"full_decode failed: {exc}")
        second = ""
    if second and second != text:
        return verdict(second) or ("heard", second)
    return ("heard", text)



def _tts_is_speaking() -> bool:
    """True while Dave's TTS is actively playing, so wakeword drains the mic instead of recording echo."""
    try:
        from ui_tts.dave_voice import is_speaking
        return bool(is_speaking())
    except Exception:
        return False


def _wait_phrase_or_enter() -> bool:
    """Wake on 'Hey Dave' / 'Hi Dave', combined wake+command, or direct command using continuous stream VAD.
    Enhanced with spectral noise threshold and spectral gating for better noise immunity."""
    global _pending_command, _pending_audio
    try:
        from stt import transcribe_wake, transcribe
    except (ImportError, ModuleNotFoundError):
        transcribe_wake, transcribe = None, None

    # Fallback to pure energy mode if requested or if stt unavailable
    if transcribe is None or os.environ.get("SOUNDOS_WAKE_ENERGY_ONLY") == "1":
        return _wait_energy_or_enter()

    _log("Listening... Say 'Hey Dave' or speak a direct command (or press Enter)")
    from collections import deque
    from .recorder import MicStream, BLOCK_SAMPLES, BLOCK_MS, rms, compute_threshold, compute_spectral_threshold, spectral_gate
    import numpy as np

    mic = MicStream(BLOCK_SAMPLES)
    if not mic.open():
        return _wait_energy_or_enter()

    preroll = deque(maxlen=14)      # ~420 ms preroll buffer (never clip initial consonants)
    speech_frames = []
    started = False
    loud_run = 0
    silent_run = 0
    noise_samples = []
    noise_frames = []  # For spectral threshold
    threshold = 300.0
    calibrated = False
    blocks_read = 0
    try:
        echo_tail = max(0.0, min(2.0, float(os.environ.get("SOUNDOS_ECHO_TAIL", "0.35"))))
    except (TypeError, ValueError):
        echo_tail = 0.35
    echo_block_until = 0.0

    try:
        while True:
            if _enter_pressed():
                _log("Wake bypassed via Enter key.")
                return True

            block = mic.read()
            if block is None:
                return False

            blocks_read += 1
            if blocks_read <= 2:
                # Discard the very first 2 blocks (60 ms) to let hardware settle without pops
                continue

            if _tts_is_speaking():
                echo_block_until = time.monotonic() + echo_tail
                started = False
                loud_run = 0
                silent_run = 0
                speech_frames = []
                preroll.clear()
                continue
            if time.monotonic() < echo_block_until:
                started = False
                loud_run = 0
                silent_run = 0
                speech_frames = []
                preroll.clear()
                continue

            level = rms(block)
            block_np = np.frombuffer(block[: len(block) - (len(block) % 2)], dtype=np.int16).astype(np.float64)

            # Quick initial calibration (first 6 blocks = ~180 ms)
            if not calibrated:
                noise_samples.append(level)
                noise_frames.append(block_np)
                preroll.append(block)
                if len(noise_samples) >= 6:
                    # Use spectral threshold for better noise immunity
                    if len(noise_frames) >= 4:
                        spectral_thresh = compute_spectral_threshold(noise_frames)
                        rms_thresh = compute_threshold(noise_samples)
                        threshold = max(spectral_thresh, rms_thresh)
                    else:
                        threshold = compute_threshold(noise_samples)
                    calibrated = True
                continue

            # Continuously adapt background noise floor while idle, bounded to safe range [200.0, 800.0]
            if not started and level < threshold * 1.5:
                threshold = min(500.0, max(180.0, 0.98 * threshold + 0.02 * max(level * 1.5, 180.0)))
                # Also collect noise frames for ongoing noise profile
                if len(noise_frames) < 50:
                    noise_frames.append(block_np)

            loud = level > threshold

            if not started:
                preroll.append(block)
                loud_run = loud_run + 1 if loud else 0
                if loud_run >= 2:
                    started = True
                    speech_frames = list(preroll)
                    silent_run = 0
                    loud_run = 0
                continue

            # Speech in progress: accumulate audio
            speech_frames.append(block)
            if not loud:
                silent_run += 1
            else:
                silent_run = 0

            # Utterance finished on trailing silence (~360 ms, configurable) or max duration (~2.2 s)
            wake_max_sec = get_wake_max_seconds()
            max_frames = int(wake_max_sec * 1000 / BLOCK_MS)
            wake_silence_blocks = get_wake_silence_blocks()
            if silent_run >= wake_silence_blocks or len(speech_frames) >= max_frames:
                # Discard ultra-short click/noise spikes (< 240 ms = 8 blocks)
                if len(speech_frames) >= 8:
                    pcm = b"".join(speech_frames)
                    # Apply spectral gating to reduce noise before STT
                    pcm = spectral_gate(pcm)
                    audio_arr = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
                    try:
                        _log("Heard audio, thinking...")
                        res = transcribe_wake(audio_arr) if transcribe_wake else transcribe(audio_arr)
                        text = _extract_stt_text(res)
                        try:
                            from .debug_clips import save_clip
                            save_clip(audio_arr, text, "wake")      # only if SOUNDOS_SAVE_AUDIO is set
                        except (ImportError, OSError, ValueError):
                            pass
                        if text:
                            global _last_wake_lang
                            meta = {
                                "lang": res.get("lang") if isinstance(res, dict) else None,
                                "confidence": res.get("confidence") if isinstance(res, dict) else None,
                            }

                            def _full_decode():
                                full_res = transcribe(audio_arr)
                                if isinstance(full_res, dict):
                                    meta["lang"] = full_res.get("lang")
                                    meta["confidence"] = full_res.get("confidence")
                                return _extract_stt_text(full_res)

                            kind, payload = _classify(text, _full_decode)
                            if kind == "wake":
                                _last_wake_lang = "ar" if re.search(r"[\u0600-\u06FF]", text) else (meta["lang"] or "en")
                                if payload:
                                    _log(f"Wake word + Command captured: '{text}' -> '{payload}' \U0001F680")
                                    set_pending(
                                        payload,
                                        audio_arr,
                                        lang=meta.get("lang") or _last_wake_lang,
                                        confidence=meta.get("confidence"),
                                    )
                                else:
                                    _log(f"Wake word matched: '{text}' \u2705")
                                return True
                            if kind == "direct":
                                _log(f"Direct command captured: '{payload}' \U0001F680")
                                detected_lang = meta.get("lang") or ("ar" if re.search(r"[\u0600-\u06FF]", str(payload)) else "en")
                                set_pending(
                                    payload,
                                    audio_arr,
                                    lang=detected_lang,
                                    confidence=meta.get("confidence"),
                                )
                                return True
                            if kind == "needs_wake":
                                _log(f"Heard '{payload[1]}' ({payload[0]}) - say 'Hey Dave' first for this one.")
                            else:
                                _log(f"Heard: '{payload}' (waiting for 'Hey Dave' or command)...")
                    except (RuntimeError, OSError, ValueError, ImportError, AttributeError) as exc:
                        _log(f"STT check error: {exc}")

                # Reset to resume continuous listening without reopening the mic
                started = False
                loud_run = 0
                speech_frames = []
                silent_run = 0
                preroll.clear()
    finally:
        mic.close()


def _wait_energy_or_enter() -> bool:
    """Wake on sustained loud audio or Enter. Returns False if mic unavailable.
    Enhanced with spectral noise threshold for better noise immunity."""
    from .recorder import compute_spectral_threshold
    import numpy as np

    mic = MicStream(WAKE_BLOCK_SAMPLES)
    if not mic.open():
        return False
    _log("Wake word waiting (make a loud sound or press Enter)...")
    try:
        threshold: Optional[float] = None
        fixed = os.environ.get("SOUNDOS_WAKE_ENERGY_RMS")
        if fixed:
            try:
                threshold = float(fixed)
            except (ValueError, TypeError):
                threshold = None

        noise = []
        noise_frames = []  # For spectral threshold
        loud_run = 0
        calibrated = False
        try:
            echo_tail = max(0.0, float(os.environ.get("SOUNDOS_ECHO_TAIL", "0.35")))
        except ValueError:
            echo_tail = 0.35
        echo_block_until = 0.0
        while True:
            block = mic.read()
            if block is None:
                return False
            if _enter_pressed():
                return True
            if _tts_is_speaking():
                echo_block_until = time.monotonic() + echo_tail
                loud_run = 0
                continue
            if time.monotonic() < echo_block_until:
                loud_run = 0
                continue
            level = rms(block)
            block_np = np.frombuffer(block[: len(block) - (len(block) % 2)], dtype=np.int16).astype(np.float64)

            if threshold is None:                       # calibrate first
                noise.append(level)
                noise_frames.append(block_np)
                if len(noise) >= CALIBRATION_BLOCKS:
                    # Use spectral threshold for better noise immunity
                    if len(noise_frames) >= 4:
                        spectral_thresh = compute_spectral_threshold(noise_frames)
                        rms_thresh = compute_threshold(noise)
                        threshold = max(max(spectral_thresh, rms_thresh) * 2.0, 600.0)
                    else:
                        threshold = max(compute_threshold(noise) * 2.0, 600.0)
                    calibrated = True
                continue

            loud_run = loud_run + 1 if level > threshold else 0
            if loud_run >= ENERGY_TRIGGER_BLOCKS:
                return True
    finally:
        mic.close()


def _wait_enter_only() -> bool:
    """Last resort when there is no microphone. Returns True only if Enter was actually pressed."""
    if _stdin_is_tty():
        _log("No microphone available - press Enter to continue...")
        try:
            line = sys.stdin.readline()
            return bool(line)
        except (OSError, ValueError):
            pass
    time.sleep(1.0)      # no mic and no TTY: avoid a busy loop in callers
    return False


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #
def wait_for_wake_word() -> bool:
    """Block until the wake word (or fallback trigger) is detected. Never raises.

    Returns True when an activation was really confirmed (wake word, direct command or Enter) and False when the
    listener FAILED (microphone/model error): the caller must not treat a failure as "Dave was called"."""
    try:
        model = _load_oww()
        if model is not None:
            try:
                if _wait_openwakeword(model):
                    return True
            except Exception as exc:
                _log(f"openwakeword loop failed: {exc}")
        if _wait_phrase_or_enter():
            return True
        return bool(_wait_enter_only())
    except Exception as exc:
        _log(f"wait_for_wake_word error: {exc}")
        try:
            time.sleep(0.5)
        except Exception:
            pass
        return False

