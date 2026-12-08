"""Sound OS pipeline glue (owner: Kero).
Run with no microphone:  python main.py --text "افتح فايرفوكس"
Run the real loop:       python main.py
"""
import argparse
import os
import re
import sys
import threading
import time

from envfile import load_env_file

_ENV_LOADED = load_env_file()          # the .env that .env.example asks you to create; shell variables win
if _ENV_LOADED:
    print(f"[Sound OS] .env loaded: {', '.join(_ENV_LOADED)}", flush=True)

if sys.platform.startswith("linux") and "DISPLAY" in os.environ and "QT_QPA_PLATFORM" not in os.environ:
    os.environ["QT_QPA_PLATFORM"] = "xcb"

if __name__ == "__main__" and ("--text" in sys.argv or "--wav" in sys.argv):
    os.environ.setdefault("SOUNDOS_NO_WARMUP", "1")

from audio import wait_for_wake_word, record_utterance, get_pending_command, get_pending_audio, get_pending_meta
from stt import transcribe, transcribe_probe
from intent_parser import parse, parse_yes_no, split_compound
from safety import check, notify_confirmed, issue_approval_token
from executor import execute
from ui_tts import speak, notify, play_wake_ack, play_done_sound, wait_until_silent, strip_own_speech, stop
try:
    from ui_tts.dave_bridge import on_wake, on_heard, on_done, say as say_bubble, hush
except ImportError:
    from ui_tts.coucou_bridge import on_wake, on_heard, on_done, say as say_bubble, hush
try:
    from ui_tts.dave_bridge import set_llm_state
except ImportError:
    def set_llm_state(state):                 # no GUI available: terminal line only
        return None


def _llm_thinking(active):
    """Shown while the local LLM (Plan B) works: ~10 s on a CPU, so the user must see that Dave is not frozen."""
    if active:
        print("[Sound OS] \U0001F914 Asking the local LLM (Plan B)... this can take ~10 s", flush=True)
        try:
            say_bubble("Thinking... \U0001F914", seconds=25)
        except Exception:
            pass
    else:
        try:
            hush()
        except Exception:
            pass


def _llm_state_changed(state, detail):
    """Every LLM state change: one clear line in the terminal and the same state on Dave's screen."""
    from intent_parser.llm_fallback import STATE_TEXT
    icon = {"ready": "\U0001F9E0", "thinking": "\U0001F914", "starting": "\u23F3", "down": "\u26A0", "off": "\u26D4"}.get(state, "")
    line = f"[Sound OS] {icon} LLM {STATE_TEXT.get(state, state)}" + (f" - {detail}" if detail else "")
    print(line, flush=True)
    try:
        set_llm_state(state)
    except Exception:
        pass


def _setup_llm(block=True):
    """The local LLM (Plan B) is OFF by default so STT + NLP rules run at full speed; SOUNDOS_LLM=1 turns it on.
    Never raises: without it the NLP rules and fuzzy matching handle everything."""
    if os.environ.setdefault("SOUNDOS_LLM", "0") != "1":
        _llm_state_changed("off", "NLP+STT mode (SOUNDOS_LLM=0)")
        return
    from intent_parser import llm_fallback
    llm_fallback.set_thinking_callback(_llm_thinking)
    llm_fallback.set_state_callback(_llm_state_changed)

    def work():
        try:
            llm_fallback._set_state("starting")
            ok, msg = llm_fallback.ensure_running()
            if not ok:
                print(f"[Sound OS] \u26A0 {msg}. The rules keep working without it.", flush=True)
                llm_fallback.disable()
            else:
                llm_fallback.warm_up(wait=block)        # single-shot: finish loading first; live loop: in the background
                llm_fallback._set_state("ready", msg)
        except Exception as exc:
            print(f"[Sound OS] \u26A0 LLM fallback disabled: {exc!r}", flush=True)
            llm_fallback.disable()

    if block:
        work()
    else:
        threading.Thread(target=work, daemon=True).start()      # do not delay the microphone loop


_CREATE_NAME_PREFIX = re.compile(
    r"^(?:اسمه|اسمها|سميه|سميها|خليه|خليها|الملف\s+اسمه|"
    r"it\s+is\s+called|call\s+it|name\s+it|called|named)\s+",
    re.IGNORECASE,
)


def _call_with_timeout(ask_fn, timeout: float = 5.0):
    """Call `ask_fn(timeout=timeout)` when it accepts `timeout`, else `ask_fn()`."""
    try:
        import inspect
        sig = inspect.signature(ask_fn)
        accepts_timeout = "timeout" in sig.parameters or any(
            p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
        )
    except (TypeError, ValueError):
        accepts_timeout = False
    return ask_fn(timeout=timeout) if accepts_timeout else ask_fn()


def _prompt_create_filename(parsed, text, ask_yes_no):
    """If create_file has no custom filename yet, ask the user what to name it.
    Returns (parsed, cancelled_result).
    """
    if parsed.get("intent") != "create_file" or ask_yes_no is None:
        return parsed, None
    params = dict(parsed.get("params") or {})
    name = (params.get("name") or "").strip()
    raw = (parsed.get("raw_text") or text or "").lower()
    stem, ext = os.path.splitext(name)
    if name and (stem.lower() != "new_file" or "new_file" in raw or "new file" in raw):
        return parsed, None

    lang = parsed.get("lang", "en")
    prompt = "تحب تسمي الملف إيه؟" if lang == "ar" else "What would you like to name the file?"
    try:
        say_bubble(prompt, seconds=10)
    except Exception:
        pass
    speak(prompt, lang)
    wait_until_silent()
    resp = _call_with_timeout(ask_yes_no, timeout=8.0)
    resp_text = (resp if isinstance(resp, str) else (resp or {}).get("text", "")).strip()
    if not resp_text:
        return parsed, None
    if parse_yes_no(resp_text) is False:
        cancel_msg = "Cancelled." if lang == "en" else "تم الإلغاء."
        return parsed, {"success": False, "message": cancel_msg, "lang": lang}

    cleaned = _CREATE_NAME_PREFIX.sub("", resp_text).strip().strip("\"'`.,،؟?!")
    if not cleaned:
        return parsed, None

    from intent_parser.rules import _KNOWN_EXT, _TYPE_EXT
    cleaned = re.sub(
        r"\s*\b(?:dot|دوت|نقطة|نقطه)\s+(" + "|".join(sorted(_KNOWN_EXT, key=len, reverse=True)) + r")\b",
        r".\1",
        cleaned,
        flags=re.IGNORECASE,
    )
    if not os.path.splitext(cleaned)[1]:
        if not ext:
            for kw, kw_ext in sorted(_TYPE_EXT.items(), key=lambda x: len(x[0]), reverse=True):
                pat_kw = r"(?<!\.)\b" + re.escape(kw) + r"\b"
                if re.search(pat_kw, cleaned, flags=re.IGNORECASE):
                    stripped = re.sub(pat_kw, " ", cleaned, count=1, flags=re.IGNORECASE)
                    stripped = re.sub(r"\s+", " ", stripped).strip()
                    if stripped:
                        cleaned = stripped
                        ext = kw_ext
                        break
        cleaned = f"{cleaned}{ext or '.txt'}"
    params["name"] = cleaned
    parsed["params"] = params
    return parsed, None


def _execute_single(text, ask_yes_no, lang_hint=None, confidence=None, parsed=None):
    """Execute a single atomic command through safety and executor with metadata persistence.
    `parsed` lets the caller reuse a parse it already did (the fuzzy pass makes a 2nd parse not free)."""
    parsed = dict(parsed) if parsed else parse(text, lang=lang_hint)
    parsed["confidence"] = confidence

    # Bilingual voice selection (Slide 8 & 9):
    # SOUNDOS_TTS_LANG overrides ONLY the spoken voice language, never the command/result language.
    if not parsed.get("lang"):
        parsed["lang"] = lang_hint or "en"
    env_tts_lang = os.environ.get("SOUNDOS_TTS_LANG", "").lower().strip()
    tts_lang = env_tts_lang if env_tts_lang in ("en", "ar") else parsed["lang"]

    parsed, cancelled = _prompt_create_filename(parsed, text, ask_yes_no)
    if cancelled is not None:
        return cancelled

    verdict = check(parsed)                       # {"decision": allow|confirm|block, "message": str}
    lang = parsed.get("lang", "en")
    if verdict["decision"] == "block":
        status = "unknown" if parsed.get("intent") == "unknown" else "failed"
        return {"success": False, "status": status, "message": verdict["message"], "lang": lang, "tts_lang": tts_lang}
    if verdict["decision"] == "confirm":
        if ask_yes_no is None:
            cancel_msg = "Cancelled (no confirmation handler)." if lang == "en" else "تم الإلغاء (لا يوجد معالج تأكيد)."
            return {"success": False, "status": "cancelled", "message": cancel_msg, "lang": lang, "tts_lang": tts_lang}
        try:
            from safety import get_safety_layer
            confirm_timeout = float(get_safety_layer().confirmation_timeout)
        except Exception:
            confirm_timeout = 5.0
        speak(verdict["message"], tts_lang)        # e.g. "Delete file? Say yes or no."
        wait_until_silent()                        # do not count Dave's own speech against the user's timeout
        global _last_stt_seconds
        _last_stt_seconds = 0.0
        t_confirm = time.monotonic()
        resp = _call_with_timeout(ask_yes_no, timeout=confirm_timeout)
        elapsed_confirm = max(0.0, (time.monotonic() - t_confirm) - _last_stt_seconds)
        if elapsed_confirm > confirm_timeout:
            to_msg = "Confirmation timed out. Cancelled." if lang == "en" else "انتهت مهلة التأكيد. تم الإلغاء."
            return {"success": False, "status": "cancelled", "message": to_msg, "lang": lang, "tts_lang": tts_lang}
        resp_text = resp if isinstance(resp, str) else (resp or {}).get("text", "")
        if parse_yes_no(resp_text) is not True:
            cancel_msg = "Cancelled." if lang == "en" else "تم الإلغاء."
            return {"success": False, "status": "cancelled", "message": cancel_msg, "lang": lang, "tts_lang": tts_lang}

        # Confirmation granted: issue single-use bound approval token and activate cooldown
        parsed["approved"] = True
        parsed["approval_token"] = issue_approval_token(parsed.get("intent", ""), parsed.get("params") or {})
        notify_confirmed(parsed.get("intent", ""))

    result = execute(parsed)                      # {"success": bool, "message": str}
    try:
        from executor import get_last_result_meta
        meta = get_last_result_meta()
        result.setdefault("status", meta.get("status") or ("success" if result.get("success") else "failed"))
        if meta.get("operation_id"):
            result["operation_id"] = meta["operation_id"]
    except Exception:
        result.setdefault("status", "success" if result.get("success") else "failed")
    result["lang"] = lang
    result["tts_lang"] = tts_lang
    return result


# ---- "I said CLOSE but it OPENED again" -------------------------------------------------------------
# Whisper (especially tiny/base) often hears "اقفل المتصفح" as "افتح المتصفح": same letters, similar sound.
# Opening an app that we opened a moment ago is almost always that mistake (or a retry of it), so instead of
# opening a 2nd window we ask once. yes -> close it, no -> open it again as asked, silence -> do nothing.
# SOUNDOS_REPEAT_CHECK=0 turns it off.
def _env_int(name: str, default: int, min_val: int = 0, max_val: int = 300) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        val = int(raw.strip())
    except (ValueError, TypeError):
        return default
    return max(min_val, min(max_val, val))


REPEAT_WINDOW_SEC = _env_int("SOUNDOS_REPEAT_WINDOW", 15, min_val=0, max_val=300)
_RECENT_OPEN = {}                      # app -> time.monotonic() of the last successful open_app
_RECENT_OPEN_LOCK = threading.Lock()


def _remember_result(parsed, ok):
    intent, app = parsed.get("intent"), (parsed.get("params") or {}).get("app")
    if not app:
        return
    with _RECENT_OPEN_LOCK:
        if intent == "open_app" and ok:
            _RECENT_OPEN[app] = time.monotonic()
        elif intent == "close_app":
            _RECENT_OPEN.pop(app, None)


def _check_repeat_open(parsed, ask_yes_no):
    """Returns (parsed_to_run, skip). May turn an open_app into close_app after the user says yes."""
    if os.environ.get("SOUNDOS_REPEAT_CHECK", "1") == "0" or parsed.get("intent") != "open_app" or ask_yes_no is None:
        return parsed, False
    # Only suspect افتح/اقفل confusion on Arabic commands, never clear English ("Open the browser")
    raw = parsed.get("raw_text") or ""
    if parsed.get("lang") == "en" or (raw and not _ARABIC.search(raw)):
        return parsed, False
    app = (parsed.get("params") or {}).get("app")
    if not app:
        return parsed, False
    with _RECENT_OPEN_LOCK:
        last = _RECENT_OPEN.get(app)
    if last is None or time.monotonic() - last > REPEAT_WINDOW_SEC:
        return parsed, False
    print(f"[Sound OS] ❓ {app} was opened {int(time.monotonic() - last)}s ago: did you mean CLOSE it?")
    answer = _ask_close(app, ask_yes_no)
    if answer is True:
        return dict(parsed, intent="close_app"), False
    if answer is False:
        with _RECENT_OPEN_LOCK:
            _RECENT_OPEN[app] = time.monotonic()
        return parsed, False                                      # really wants a second one
    print("[Sound OS] ❓ No clear answer: doing nothing.")
    return parsed, True


# ---- "open" or "close"? -------------------------------------------------------------------------------
# Whisper copies the FIRST verb of its prompt when the audio is unclear, so "اقفل المتصفح" comes out as "افتح المتصفح".
# The clip is decoded again WITHOUT a prompt (garbled but honest); if that text gives no evidence for the heard verb
# (intent_parser/verb_check.py) we ask ONE short yes/no question (yes/no sound nothing like افتح/اقفل).
# SOUNDOS_PROBE=0 turns it off. Costs one extra (prompt-free) decode, only for Arabic open/close of a known app.
_ARABIC = re.compile("[\u0600-\u06FF]")


def _ask_close(app, ask_yes_no, lang: str = "en"):
    """One short question. True = close, False = open, None = unclear."""
    tts_env = os.environ.get("SOUNDOS_TTS_LANG", "").lower().strip()
    if tts_env == "ar" or (tts_env != "en" and lang == "ar"):
        speak(f"تقصد تقفل {app}؟ أيوه ولا لأ.", "ar")
    else:
        speak(f"Close {app}? Yes or no.", "en")
    wait_until_silent()
    resp = _call_with_timeout(ask_yes_no, timeout=5.0)
    return parse_yes_no(resp if isinstance(resp, str) else (resp or {}).get("text", ""))


def _resolve_open_close(text, audio, ask_yes_no, probe=None, lang=None):
    """Returns the text to run ("" = do nothing)."""
    if (os.environ.get("SOUNDOS_PROBE", "1") == "0" or ask_yes_no is None or audio is None
            or not text or not _ARABIC.search(text)):
        return text
    from intent_parser.verb_check import verb_doubt, command_text, APP_NOUN
    first = parse(text)
    app = first["params"].get("app")
    if first["intent"] not in ("open_app", "close_app") or app not in APP_NOUN:
        return text
    try:
        probe_text = (probe or transcribe_probe)(audio)
    except Exception:
        return text
    if not verb_doubt(first["intent"], app, probe_text):
        return text                                               # the audio backs the heard verb
    print(f"[Sound OS] \u2753 Not sure if you said OPEN or CLOSE {app} (heard {text!r}, prompt-free: {probe_text!r}).")
    # Respect explicit lang if passed; otherwise preserve short EN prompt unless SOUNDOS_TTS_LANG=ar
    answer = _ask_close(app, ask_yes_no, lang=lang or "en")
    if answer is True:
        return command_text("close_app", app)
    if answer is False:
        return command_text("open_app", app)
    print("[Sound OS] \u2753 No clear answer: doing nothing.")
    return ""


def _speakable(msg):
    """Text for the voice: the [DRY-RUN] / [تجربة] tag is for the screen, read aloud it was 'D-R-Y R-U-N'."""
    return re.sub(r"\[(?:DRY-RUN|تجربة)\]\s*", "", str(msg or "")).strip()


def handle(text, ask_yes_no, lang_hint=None, confidence=None):
    """text -> split_compound -> parse -> safety -> (confirm) -> execute -> feedback.
    Provides clear visibility on understanding, execution progress, and timing.
    """
    t_start = time.perf_counter()
    on_heard(text)
    commands = split_compound(text)

    print(f"\n[Sound OS] ──────────────────────────────────────────────")
    print(f"[Sound OS] 🎤 Heard Input: {text!r} (lang={lang_hint or 'auto'}, conf={'n/a' if confidence is None else format(confidence, '.2f')})")
    if len(commands) > 1:
        print(f"[Sound OS] 🔗 Multi-action: Split into {len(commands)} commands: {commands}")

    results = []
    all_success = True
    should_exit = False
    lang = "ar" if _ARABIC.search(text) else (lang_hint or "en")

    for i, cmd in enumerate(commands, 1):
        t_cmd_start = time.perf_counter()
        parsed = parse(cmd, lang=lang)
        intent = parsed.get("intent", "unknown")
        params = parsed.get("params", {})

        prefix = f"[{i}/{len(commands)}]" if len(commands) > 1 else ""
        print(f"[Sound OS] 🧠 Understood Action {prefix}:")
        print(f"   • Command:  {cmd!r}")
        print(f"   • Intent:   {intent}")
        if params:
            print(f"   • Params:   {params}")
        print(f"   • Status:   Executing...")

        parsed, skip = _check_repeat_open(parsed, ask_yes_no)
        if skip:
            skip_lang = parsed.get("lang", lang)
            skip_msg = "Skipped (unclear response)." if skip_lang == "en" else "تم التخطي (الرد غير واضح)."
            all_success = False
            results.append({"success": False, "status": "skipped", "message": skip_msg, "lang": skip_lang})
            print(f"   • Result:   ⏭ {skip_msg}")
            continue
        if parsed.get("intent") == "close_app":
            intent, params = "close_app", parsed.get("params", params)
        res = _execute_single(cmd, ask_yes_no, lang_hint=lang_hint, confidence=confidence, parsed=parsed)
        _remember_result(parsed, res.get("success", False))
        cmd_time = time.perf_counter() - t_cmd_start
        results.append(res)
        lang = res.get("lang", lang)
        ok = res.get("success", False)
        msg = res.get("message", "")

        if ok:
            print(f"   • Result:   ✅ {msg} (completed in {cmd_time:.2f}s)")
            if intent == "exit_app":
                should_exit = True
                break
        else:
            all_success = False
            print(f"   • Result:   ❌ {msg} (failed in {cmd_time:.2f}s)")

    messages = [r.get("message", "").strip().rstrip(".") for r in results if r.get("message", "").strip()]
    success_count = sum(1 for r in results if r.get("success"))
    partial_success = len(results) > 1 and 0 < success_count < len(results)

    if partial_success:
        status_parts = []
        for r in results:
            m = r.get("message", "").strip().rstrip(".")
            if not m:
                continue
            tag = ("Succeeded" if r.get("success") else "Failed") if lang == "en" else ("نجح" if r.get("success") else "فشل")
            status_parts.append(f"{tag}: {m}")
        connector = "; " if lang == "en" else "؛ "
        combined_msg = connector.join(status_parts)
        print(f"[Sound OS] ⚠ Partial success ({success_count}/{len(results)} actions succeeded)")
    else:
        connector = " and " if lang == "en" else " و "
        combined_msg = connector.join(messages)

    tts_lang = results[-1].get("tts_lang", lang) if results else lang
    if all_success:
        if combined_msg:
            speak(_speakable(combined_msg), tts_lang)
    else:
        speak(_speakable(combined_msg) or ("Failed." if lang == "en" else "فشل."), tts_lang)

    notify("Sound OS", combined_msg or "Done")
    on_done(all_success)
    total_elapsed = time.perf_counter() - t_start
    print(f"[Sound OS] ⏱ Total Duration: {total_elapsed:.2f}s")
    print(f"[Sound OS] ──────────────────────────────────────────────\n")
    overall_status = (
        "success" if all_success
        else (results[0].get("status", "failed") if len(results) == 1 else "failed")
    )
    return {"success": all_success, "status": overall_status, "message": combined_msg, "results": results, "exit": should_exit}


_last_stt_seconds = 0.0


def listen_utterance(resolve_open_close: bool = True, prompt_user: bool = False, max_seconds: float = None):
    """Real microphone path: record one utterance and return full STT metadata dict."""
    wait_until_silent()            # never record Dave's own "Yes?" / answer (the mic hears the speakers)
    if prompt_user:
        print("[Sound OS] 🎙 Listening for command... Speak now.", flush=True)
    wav_path = record_utterance(max_seconds=max_seconds) if max_seconds is not None else record_utterance()
    if not wav_path:
        return {"text": "", "lang": "en", "confidence": 0.0}
    print("[Sound OS] 👂 Heard you, thinking...", flush=True)
    try:
        say_bubble("Heard you, thinking...", seconds=10)
    except Exception:
        pass
    try:
        global _last_stt_seconds
        t_stt = time.monotonic()
        res = transcribe(wav_path)
        _last_stt_seconds = max(0.0, time.monotonic() - t_stt)
        if resolve_open_close and res.get("text"):
            res = dict(res, text=_resolve_open_close(
                res["text"],
                wav_path,
                lambda: listen_utterance(resolve_open_close=False).get("text", ""),
                lang=res.get("lang"),
            ))
        try:
            from audio.debug_clips import save_clip
            save_clip(wav_path, res.get("text", ""), "cmd")        # only if SOUNDOS_SAVE_AUDIO is set
        except Exception:
            pass
        cleaned = strip_own_speech(res.get("text", ""))
        if cleaned != res.get("text", ""):
            print(f"[Sound OS] 🔇 Ignored Dave's own voice: {res.get('text', '')!r} -> {cleaned!r}")
            res = dict(res, text=cleaned)
        return res
    finally:
        if wav_path and os.path.isfile(wav_path):
            try:
                os.unlink(wav_path)
            except OSError:
                pass


def listen_text(timeout: float = None):
    """Legacy helper returning just the text (skips open/close re-prompting to avoid recursion)."""
    res = listen_utterance(resolve_open_close=False, max_seconds=timeout)
    return res.get("text", "")


def _cli_ask_yes_no(timeout: float = None) -> str:
    """Read CLI confirmation with optional deadline so --text/--wav does not block past confirm_timeout."""
    if timeout is None:
        return input("yes/no> ")
    try:
        import select
        print("yes/no> ", end="", flush=True)
        ready, _, _ = select.select([sys.stdin], [], [], max(0.05, float(timeout)))
        if not ready:
            print("", flush=True)
            return ""
        return sys.stdin.readline().rstrip("\r\n")
    except Exception:
        try:
            return sys.stdin.readline().rstrip("\r\n") if sys.stdin else ""
        except Exception:
            return ""


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(line_buffering=True)
        except Exception:
            pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--text", help="skip mic + STT and parse this text")
    ap.add_argument("--wav", help="skip mic and transcribe this WAV file")
    ap.add_argument("--no-ui", "--headless", dest="no_ui", action="store_true", help="run in background/headless mode without GUI window")
    args = ap.parse_args()
    if args.no_ui:
        os.environ["SOUNDOS_NO_UI"] = "1"
    _setup_llm(block=bool(args.text or args.wav))     # single-shot modes wait for it; the live loop does not
    if not args.text:
        try:
            import threading as _th
            from stt import get_model as _preload_stt
            _th.Thread(target=_preload_stt, daemon=True).start()
        except Exception:
            pass
    if args.text:
        on_wake()
        handle(args.text, ask_yes_no=_cli_ask_yes_no)
        wait_until_silent(timeout=4.0)
        stop()
    elif args.wav:
        on_wake()
        stt_res = transcribe(args.wav)
        print(f"[STT Recognized]: text={stt_res['text']!r} lang={stt_res['lang']} (confidence={'n/a' if stt_res.get('confidence') is None else format(stt_res['confidence'], '.2f')})")
        handle(stt_res["text"], ask_yes_no=_cli_ask_yes_no, lang_hint=stt_res["lang"], confidence=stt_res.get("confidence"))
        wait_until_silent(timeout=4.0)
        stop()
    else:
        print("[Sound OS] Ready and listening for wake word or direct command...")
        while True:
            wait_until_silent()        # finish speaking first, so the wake word listener doesn't hear Dave
            if wait_for_wake_word() is False:     # listener failed: do NOT behave as if Dave was called
                print("[Sound OS] \u26A0 Wake-word listener failed (see the message above); retrying in 1 s.", flush=True)
                time.sleep(1.0)
                continue
            pending_meta = get_pending_meta() or {}
            pending_cmd = get_pending_command()
            pending_audio = get_pending_audio()
            if pending_cmd:
                cleaned_pending = strip_own_speech(pending_cmd)
                if cleaned_pending != pending_cmd:
                    print(f"[Sound OS] 🔇 Ignored Dave's own voice: {pending_cmd!r} -> {cleaned_pending!r}")
                    pending_cmd = cleaned_pending
                if not pending_cmd:
                    continue
                pending_lang = pending_meta.get("lang")
                pending_conf = pending_meta.get("confidence")
                pending_cmd = _resolve_open_close(
                    pending_cmd, pending_audio, listen_text, lang=pending_lang
                )
                if not pending_cmd:
                    continue
                print(f"\n[Sound OS] 🚀 Command captured directly: {pending_cmd!r}")
                print("[Sound OS] 👂 Heard you, thinking...", flush=True)
                on_wake()
                try:
                    say_bubble("Heard you, thinking...", seconds=6)
                except Exception:
                    pass
                res = handle(
                    pending_cmd,
                    ask_yes_no=listen_text,
                    lang_hint=pending_lang,
                    confidence=pending_conf,
                )
                if res.get("exit"):
                    wait_until_silent(timeout=4.0)
                    try:
                        stop()
                    except Exception:
                        pass
                    break
            else:
                print("\n[Sound OS] 🔔 Wake word detected!")
                on_wake()
                # TTS speaks wake response naturally (matches wake language when SOUNDOS_TTS_LANG=auto)
                tts_lang = os.environ.get("SOUNDOS_TTS_LANG", "auto").lower().strip()
                if tts_lang in ("en", "ar"):
                    reply_lang = tts_lang
                else:
                    try:
                        from audio.wakeword import get_last_wake_lang
                        reply_lang = get_last_wake_lang()
                    except Exception:
                        reply_lang = "en"
                wake_prompt = "نعم؟" if reply_lang == "ar" else "Yes?"
                try:
                    say_bubble(wake_prompt, seconds=1.5)
                except Exception:
                    pass
                if os.environ.get("SOUNDOS_WAKE_SPEAK", "1") != "0":
                    speak(wake_prompt, reply_lang)
                stt_data = listen_utterance(prompt_user=True)
                raw_text = stt_data.get("text", "")
                if raw_text:
                    res = handle(
                        raw_text,
                        ask_yes_no=listen_text,
                        lang_hint=stt_data.get("lang"),
                        confidence=stt_data.get("confidence"),
                    )
                    if res.get("exit"):
                        wait_until_silent(timeout=4.0)
                        try:
                            stop()
                        except Exception:
                            pass
                        break
                else:
                    print("[Sound OS] 🔇 No speech detected.", flush=True)
                    on_done(False)

