---
name: sound-os-pipeline-debug
description: >-
  Domain debugging workflow for Sound-OS voice, STT, Arabic/English intent
  parsing, safety blocking, executor failures, and PySide6/TTS issues in WSL
  or Linux.
---

# Sound-OS Pipeline Debugging

Isolate failures stage-by-stage without triggering real destructive OS actions.

## 1. Environment Sanity Check
```bash
SOUNDOS_DRY_RUN=1 .venv/bin/python scripts/doctor.py --no-mic
```
Verify Python packages (`faster-whisper`, `PySide6-Essentials`, `piper-tts`), Linux CLI tools (`pactl`/`wpctl`, `xdg-open`, `wmctrl`, `gio`, `xrandr`, `espeak-ng`), and `.env` settings.

## 2. Isolate the Failing Stage
1. **Parser / Safety / Executor only (no mic, no LLM)**:
   ```bash
   SOUNDOS_DRY_RUN=1 SOUNDOS_LLM=0 .venv/bin/python main.py --text "<phrase>" --no-ui
   ```
   - Wrong intent? Check `intent_parser/normalize.py`, `rules.py`, `fuzzy.py`, `verb_check.py`, and `compound.py`.
   - Blocked unexpectedly? Check `safety/allowlist.json` (`min_confidence=0.65`, `blocked_apps`, `safe_directories`) and `safety/security_audit.log`.
   - Executor failure? Check `executor/apps.json` binary fallbacks and `$XDG_SESSION_TYPE` (`x11` vs `wayland`).
2. **STT / Audio WAV reproduction**:
   ```bash
   SOUNDOS_DRY_RUN=1 .venv/bin/python main.py --wav <path/to/clip.wav> --no-ui
   ```
   Check `stt/stt.py` (`_recover_transcript`), `stt/textnorm.py`, and `audio/wakeword.py` (`get_pending_command`, `PENDING_TTL_SECONDS`).
3. **LLM fallback issues**:
   Re-run with `SOUNDOS_LLM=1` and check `OLLAMA_URL` or `SOUNDOS_LLM_API_URL` (never print `.env` keys).
4. **UI / TTS issues**:
   Confirm `QT_QPA_PLATFORM=xcb` on X11, check `ui_tts/dave_voice.py` (Piper `.onnx` in `piper-voices/` or `espeak-ng` fallback), and test `stop()` teardown on `exit_app`.

## 3. Lock in a Regression Test
Write a failing `pytest` test reproducing the exact input (`text`, `wav` mock, or `parsed` dict) before fixing, then run `.venv/bin/pytest -q`.
