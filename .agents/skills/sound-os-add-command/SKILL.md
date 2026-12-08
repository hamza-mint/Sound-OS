---
name: sound-os-add-command
description: >-
  Step-by-step workflow for adding or updating a voice command, intent, app,
  or folder in Sound-OS across intent_parser, safety, executor, CONTRACT.md,
  and tests without breaking registry parity.
---

# Add or Update a Sound-OS Command

Sound-OS intents and targets span 4 coupled layers. Always keep all layers synchronized.

## 1. Check Contract & Risk Class
1. Read `CONTRACT.md` to decide if `intent`, `params`, or safety rules change.
   - If `CONTRACT.md` schema changes, bump its version header and flag for cross-owner review.
2. Classify risk:
   - **Safe**: goes in `safe_intents` (`safety/allowlist.json`) and may have LLM fallback support.
   - **Dangerous** (`shutdown`, `delete_file`): goes in `dangerous_intents`, MUST trigger `"confirm"`, and MUST NEVER be emitted by `intent_parser/llm_fallback.py` or `intent_parser/fuzzy.py`.

## 2. Update All 4 Layers Together
1. **Intent Parser (`intent_parser/`)**:
   - Add bilingual Egyptian Arabic + MSA + English patterns/aliases in `intent_parser/rules.py` (`APPS`, `FOLDERS`, `WEBSITES`, or `r_<intent>`).
   - Call `clear_fuzzy_cache()` in tests if modifying dynamic targets; ensure compound splitting (`intent_parser/compound.py`) still works.
   - Only expose safe intents in `intent_parser/llm_fallback.py` if LLM fallback applies.
2. **Safety (`safety/`)**:
   - Register new intent or canonical app in `safety/allowlist.json` (`safe_intents` / `allowed_apps`).
   - Add parameter validation in `safety/safety_layer.py` (`_validate_params`, `_is_safe_path`). Never loosen `blocked_apps` or `delete_file` sandboxing.
3. **Executor (`executor/`)**:
   - Register handler in `DISPATCH_TABLE` inside `executor/__init__.py` and implement action in `executor/actions.py` (with `SOUNDOS_DRY_RUN=1` support and timeout safety).
   - If adding an app/folder, add canonical entry, fallback commands, `process`, and aliases to `executor/apps.json`.
   - Enforce the **Never Raise** and **UTF-8 language parity** (`ar`/`en`) rules.

## 3. Write Tests First & Verify
1. Add unit + contract + negative tests in `tests/test_parser.py`, `tests/test_arabic_nlp.py`, `tests/test_safety.py`, `tests/test_executor.py`, and `tests/test_contract.py`.
2. Run:
   ```bash
   .venv/bin/pytest -q tests/test_contract.py tests/test_parser.py tests/test_safety.py tests/test_executor.py
   SOUNDOS_DRY_RUN=1 .venv/bin/python main.py --text "<arabic phrase>" --no-ui
   SOUNDOS_DRY_RUN=1 .venv/bin/python main.py --text "<english phrase>" --no-ui
   ```
