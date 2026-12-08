# Sound-OS Agent Guide

Bilingual (Egyptian Arabic & English) offline-first Linux (X11/Wayland) voice assistant with a PySide6 desktop avatar ("Dave") and Piper/espeak-ng TTS. Not a web app.

## Architecture & Module Boundaries
`main.py` runs the pipeline strictly through package `__init__.py` exports (never import internal submodules across packages):
1. `audio/` -> `wait_for_wake_word() -> bool`, `record_utterance(max_seconds=6.0) -> str` (16 kHz mono WAV).
2. `stt/` -> `transcribe(wav_path, lang_hint=None) -> {"text", "lang", "confidence"}` (`faster-whisper`).
3. `intent_parser/` -> `parse(text, lang=None)`, `parse_yes_no(text)`, `split_compound(text)`. Rules + fuzzy + optional LLM (`SOUNDOS_LLM=0` default in `main.py`).
4. `safety/` -> `check(parsed) -> {"decision": "allow"|"confirm"|"block", "message"}`. Enforces `safety/allowlist.json` (`min_confidence=0.65` for dangerous intents) and cooldown.
5. `executor/` -> `execute(parsed) -> {"success": bool, "message"}` via 34-intent `DISPATCH_TABLE` + `executor/apps.json`. Re-checks allowlist even when called directly.
6. `ui_tts/` -> `speak(text, lang)`, `notify(title, body)`, `dave_bridge` (`QT_QPA_PLATFORM=xcb` on X11).

## Verified Commands (WSL: `~/Sound-OS/Sound-OS`)
- **Tests** (`tests/` + `stt/tests/`): `.venv/bin/pytest -q` (CI runs `python -m pytest -q` on Python 3.12).
- **Syntax / import check** (no linter configured in repo/CI):
  `.venv/bin/python -m compileall -q audio stt intent_parser safety executor ui_tts main.py`
- **Diagnostics**: `SOUNDOS_DRY_RUN=1 .venv/bin/python scripts/doctor.py --no-mic`
- **Desktop install**: `./install.sh`
- **Safe CLI smoke checks** (always dry-run):
  - `SOUNDOS_DRY_RUN=1 .venv/bin/python main.py --text "افتح المتصفح" --no-ui`
  - `SOUNDOS_DRY_RUN=1 .venv/bin/python main.py --text "shut down" --no-ui`
  - `SOUNDOS_DRY_RUN=1 .venv/bin/python main.py --text "blah blah" --no-ui`

## Non-Negotiable Rules & Coding Standards
- **Dry-run safety**: Always set `SOUNDOS_DRY_RUN=1` when testing `shutdown`, `restart`, `logout`, `delete_file`, or `empty_trash`.
- **Never raise**: Public module functions (`transcribe`, `parse`, `check`, `execute`) return contract failure dicts instead of raising.
- **UTF-8 & language parity**: Return `message` in `parsed["lang"]` (`"ar"` or `"en"`).
- **Dangerous intents (`shutdown`, `delete_file`)**: Safety returns `"confirm"`; `main.py` requires `parse_yes_no(...) is True` + approval token. `delete_file` only trashes (`gio trash`, never `rm`) regular files in `~/SoundOS_Files/` or `~/.local/share/soundos/created_files.json`, rejecting `/`, `..`, symlinks, and dirs.
- **LLM isolation**: `intent_parser/llm_fallback.py` must never return dangerous intents.
- **Registry parity**: Sync intents/apps/folders across `intent_parser/rules.py`, `safety/allowlist.json`, `executor/__init__.py` (`DISPATCH_TABLE`), `executor/apps.json`, and `CONTRACT.md` (contract edits require cross-owner review + version bump).
- **Environment**: Active repo & `.venv` (Python 3.14 locally; CI/VM uses Python 3.12) live in WSL `~/Sound-OS/Sound-OS`. Never commit `.env`, keys, or `.wav`/`.onnx` binaries.

## Skill Workflow Guide
- **`gravitas`**: Start multi-file edits, bugfixes, refactors, or reviews here (ground before editing, stay in scope, verify after final edit).
- **Plan & build**: `spec-driven-development` + `planning-and-task-breakdown` -> `incremental-implementation` -> `sound-os-add-command`.
- **Debug & TDD**: `test-driven-development` (failing test first) + `debugging-and-error-recovery` + `sound-os-pipeline-debug`.
- **Harden & ship**: `security-and-hardening`, `performance-optimization` (`<50 ms` parser, `<1 s` executor, `<3 s` wake-to-action), `code-review-and-quality`, `sound-os-pre-commit`.
