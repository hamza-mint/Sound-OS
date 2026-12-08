---
name: sound-os-pre-commit
description: >-
  Pre-commit verification checklist for Sound-OS. Run before committing or
  opening a PR to validate syntax, full pytest suite, dry-run smoke tests,
  CONTRACT.md parity, and secret/binary hygiene.
---

# Sound-OS Pre-Commit Verification Checklist

Run these checks from `~/Sound-OS/Sound-OS` before committing or pushing.

## 1. Secret & Repo Hygiene
```bash
git status -s
git diff --cached --stat
```
Confirm:
- `.env`, API keys, tokens, `.wav` captures, and `.onnx` models are NOT staged.
- Only intended files are modified; `CONTRACT.md` is untouched unless cross-owner approved (`contract` PR label + version bump).

## 2. Syntax & Python 3.12 Compatibility Check
```bash
.venv/bin/python -m compileall -q audio stt intent_parser safety executor ui_tts main.py
```
Note: CI (`.github/workflows/ci.yml`) and the Xubuntu VM run Python 3.12; avoid 3.13/3.14-only stdlib or syntax features.

## 3. Full Test Suite
```bash
.venv/bin/pytest -q
```
All tests in `tests/` and `stt/tests/` must pass (never relax assertions to pass).

## 4. Dry-Run End-to-End Smoke Checks
```bash
SOUNDOS_DRY_RUN=1 .venv/bin/python scripts/doctor.py --no-mic
SOUNDOS_DRY_RUN=1 .venv/bin/python main.py --text "افتح المتصفح" --no-ui
SOUNDOS_DRY_RUN=1 .venv/bin/python main.py --text "blah blah" --no-ui
printf "no
" | SOUNDOS_DRY_RUN=1 .venv/bin/python main.py --text "shut down" --no-ui
```
Verify:
- Safe Arabic/English command succeeds.
- Unknown input is blocked cleanly.
- Dangerous command prompts `Yes or no` and cancels cleanly on `no`.
