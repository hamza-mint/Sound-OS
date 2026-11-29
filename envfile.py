"""Tiny .env loader (no extra dependency): KEY=VALUE lines -> os.environ.

main.py calls load_env_file() first thing, so the `.env` that `.env.example` tells you to create is really read.
A variable that is ALREADY set in the shell is never overwritten (shell > .env), values are never printed.
"""
import os
from pathlib import Path


def parse_env_text(text):
    """'KEY=VALUE' lines -> {KEY: VALUE}. Skips blanks and # comments; accepts 'export KEY=VALUE' and quotes."""
    out = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):].lstrip()
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        elif " #" in value:
            value = value.split(" #", 1)[0].rstrip()
        if key and key.replace("_", "").isalnum() and not key[0].isdigit():
            out[key] = value
    return out


def load_env_file(path=None, environ=None):
    """Load `.env` (default: next to main.py). Returns the list of variable NAMES it set (never the values)."""
    environ = os.environ if environ is None else environ
    path = Path(path) if path else Path(__file__).resolve().parent / ".env"
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return []
    applied = []
    for key, value in parse_env_text(text).items():
        if key not in environ:
            environ[key] = value
            applied.append(key)
    return applied
