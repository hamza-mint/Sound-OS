# Sound OS - Interface Contract v1.2

Everyone codes against this file. Until your real code is ready, the stub in your folder already obeys it,
so nobody waits for anybody: `python main.py --text "افتح فايرفوكس"` works from day 1.

## 1. Functions (import from the package, never from inside it)
| # | Module | Owner | Function | Returns |
|---|---|---|---|---|
| 1 | `audio` | Abram | `wait_for_wake_word() -> bool` (blocks) | `True` = activation confirmed, `False` = the listener failed (caller must not act as if Dave was called) |
| 2 | `audio` | Abram | `record_utterance(max_seconds=6.0) -> str` | path of a 16 kHz mono WAV |
| 3 | `stt` | Mahmoud | `transcribe(wav_path, lang_hint=None) -> dict` | `{"text": str, "lang": "ar"\|"en", "confidence": 0..1 \| null, "recovered": bool}` (`null` = unknown; never invented) |
| 4 | `intent_parser` | Kero | `parse(text, lang=None) -> dict` | Parsed (section 2) |
| 4b | `intent_parser` | Kero | `parse_yes_no(text) -> True\|False\|None` | answer to "are you sure?" |
| 5 | `safety` | Antonius | `check(parsed) -> dict` | `{"decision": "allow"\|"confirm"\|"block", "message": str}` |
| 6 | `executor` | Yassin | `execute(parsed) -> dict` | `{"success": bool, "message": str}` |
| 7 | `ui_tts` | Youssef | `speak(text, lang) -> None`, `notify(title, body) -> None` | - |

`main.py` (Kero) calls them in this order. `check()` is called on EVERY parsed command, before `execute()`.

## 2. JSON shapes
Parser output (exactly these four keys):
`{"intent": "open_app", "params": {"app": "firefox"}, "lang": "ar", "raw_text": "افتح فايرفوكس"}`
Executor output: `{"success": true, "message": "تم."}`

| intent | params | notes |
|---|---|---|
| open_app / close_app | `{"app": <canonical>}` | firefox chrome terminal files calculator editor vlc settings code telegram (plus safe installed `.desktop` apps on `open_app`) |
| volume_up / volume_down / mute / unmute | `{}` | mute = set muted, unmute = set unmuted |
| set_volume / set_brightness | `{"level": int}` | 0..100 (`set_brightness` clamped 10..100 for safety) |
| brightness_up / brightness_down | `{}` | |
| media_control | `{"action": "play_pause"\|"next"\|"previous"\|"stop"}` | MPRIS playback control via `playerctl` |
| window_control | `{"action": "minimize"\|"maximize"\|"switch"\|"show_desktop"}` | X11 window control via `wmctrl` / `xdotool` |
| create_file | `{"name": str}` (optional) | name may be missing: executor picks a default like `new_file.txt` |
| open_folder | `{"folder": str}` | canonical: home downloads documents desktop pictures music videos; anything else = a folder name under home |
| find_file | `{"query": str}` | safe search under `~/SoundOS_Files`, Documents, Downloads, Desktop |
| take_note | `{"text": str}` | appends timestamped note to `~/SoundOS_Files/notes.md` |
| set_timer | `{"seconds": int, "label": str}` | non-blocking background timer (`1..86400` s) |
| web_search | `{"query": str}` | |
| play_media | `{"query": str}` (optional) | no query = play the default / last playlist |
| send_message | `{"recipient": str, "message": str}` (both optional) | Opens a **draft** in the mail app (`mailto:`); it does NOT send, and the executor message says so. Never allowed without the wake word |
| sleep / lock_screen / screenshot | `{}` | system suspend / session lock / PNG saved under `~/Pictures` |
| get_time / get_battery / system_status | `{}` | read-only local time/date, battery status, RAM/CPU/disk usage |
| wifi_toggle / bluetooth_toggle | `{"state": "on"\|"off"\|"status"}` | radio control via `nmcli` / `bluetoothctl` |
| exit_app | `{}` | gracefully shuts down Sound OS UI/TTS and exits the main loop |
| shutdown / restart / logout / empty_trash | `{}` | DANGEROUS (requires `confirm` + yes/no + single-use bound `approval_token`) |
| delete_file | `{"name": str}` | DANGEROUS. Parser returns `unknown` if no name was heard |
| unknown | `{}` | no rule matched. Safety MUST block it; UI says "I did not understand" |

## 3. Rules for everybody
1. **Never raise** to the caller. Bad input -> a failure value (`success: false`, `text: ""`, `decision: "block"`).
2. **Text is UTF-8.** Every `message` is written in `parsed["lang"]` (Arabic for `ar`, English for `en`).
3. **Dry run:** if `SOUNDOS_DRY_RUN=1`, the executor only logs. Always use it when testing `shutdown` / `restart` / `logout` / `delete_file` / `empty_trash`.
4. **Dangerous intents** (`shutdown`, `restart`, `logout`, `delete_file`, `empty_trash`): safety returns `confirm`; `main.py` asks the user, listens once, and calls `parse_yes_no`. Only `True` continues. Silence or unclear = cancel.
5. **Delete is sandboxed** (Yassin + Antonius): only a regular file that is inside `~/SoundOS_Files/` **or was created by Sound OS itself** ("create file" puts files in `~` and records them in `~/.local/share/soundos/created_files.json`). Moved to trash (`gio trash`), never `rm`. Names with `/` or `..`, symbolic links, directories and any other file are refused.
6. **The LLM fallback can never produce a dangerous intent.**
7. **Targets (adjust after week 1):** wake-to-action under 3 s; parser under 50 ms; executor under 1 s.
8. **Confidence** (Mahmoud + Antonius): `confidence` is Whisper's own probability for the transcript, or `null` when unknown. Safety applies `min_confidence` (0.65) to DANGEROUS intents only: real clips of a correct "افتح المتصفح" scored 0.52-0.78, so a global 0.65 gate would reject right commands. Ordinary commands use `min_confidence_safe` (0 = off until calibrated).
9. **Timeouts** (Yassin): subprocess helpers (`_run_subcommand`) terminate and reap timed-out child processes cleanly (`terminate` -> `kill`). Thread-level `_run_with_timeout` returns a timeout error without claiming an external Python handler was cancelled.
10. **Allowlist everywhere:** the executor accepts an app only if it is in `safety/allowlist.json` (`allowed_apps`) or resolves to an installed non-blacklisted `.desktop` entry on `open_app`, even when called directly.
11. **Changing this file:** PR with label `contract`, approved by Kero and the owners on both sides, announced at the next stand-up. Bump the version number at the top.

## 4. Executor hints for Xubuntu (Xfce) on X11  (Yassin)
Check the session first: `echo $XDG_SESSION_TYPE` must print `x11`.
| Intent | Suggested tool |
|---|---|
| volume up/down/set | `wpctl` / `pactl set-sink-volume @DEFAULT_SINK@` / `amixer` |
| mute / unmute | `wpctl` / `pactl set-sink-mute @DEFAULT_SINK@ 1` / `0` |
| brightness | `brightnessctl` or `xrandr --gamma` fallback |
| open app / folder / search | `subprocess.Popen([...], start_new_session=True)`, `xdg-open <path or URL>` |
| close app | `pkill -x <process>` (map canonical name -> process name in `executor/apps.json`) |
| shutdown / restart / sleep | `systemctl poweroff` / `systemctl reboot` / `systemctl suspend` |
Keep the canonical-name -> command table in ONE dict so adding an app is one line. web_search needs internet; say so in the message if offline.
