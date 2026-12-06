# Requirements

What you need to run **Dave** (the `ui_tts` package): the floating desktop robot with a voice, colors and outfits.

## At a glance

| What | Needed for | Required? |
|---|---|---|
| Python 3.9 or newer | everything | yes |
| `PySide6` | Dave's window (the floating robot) | yes, for the desktop Dave |
| `numpy` | Dave's voice and his mouth movement | yes, for sound |
| `piper-tts` + two Piper voice files | English voice (and the Arabic fallback) | yes, for sound |
| SILMA (separate project, own Python 3.12 environment) | the approved Arabic voice | optional: without it Arabic uses the Piper Arabic voice |
| Windows 10/11, or Linux with PulseAudio/ALSA | playing sound and showing the window | yes |

Everything else Dave imports (`json`, `queue`, `subprocess`, `winsound`, ...) is part of Python itself.

---

## 1. Python

- **Python 3.9+** (PySide6 itself needs this). The Dave code uses nothing newer than ordinary f-strings.
- SILMA is separate and needs **Python 3.12** in its own environment (see section 4). Dave's own Python does not have to be 3.12.

## 2. Python packages

```
PySide6
numpy
piper-tts
```

Install:

```
python -m pip install PySide6 numpy piper-tts
```

Or copy the three lines above into a `requirements.txt` and run `python -m pip install -r requirements.txt`.

Notes:
- It has to be **PySide6** (Qt 6). PySide2 and PyQt are not supported.
- Versions are not pinned. The drawing, colors, outfits and menu were tested with Python 3.12, PySide6 6.12.1 and numpy 2.5.4. Piper and SILMA playback on a real sound card are only exercised on your machine.
- Without `numpy` Dave stays silent. Without `piper-tts` Dave stays silent and prints one hint. Without `PySide6` there is no window (the voice still works).

## 3. Piper voice files

Dave speaks English with Piper. Two voice files are expected (the names are set in `VOICES` in `dave_voice.py`):

| Language | Voice | Used for |
|---|---|---|
| English | `en_US-lessac-medium` | all English speech |
| Arabic | `ar_JO-kareem-medium` | only as the **fallback** when SILMA is missing or fails |

Download them (each one gives a `.onnx` file and a `.onnx.json` file; **both must stay together**):

```
python -m piper.download_voices en_US-lessac-medium
python -m piper.download_voices ar_JO-kareem-medium
```

Dave looks for `<voice name>.onnx` in these places, in this order:

1. the folder in the environment variable `SOUNDOS_VOICE_DIR`
2. `<repo>/piper-voices`
3. `<repo>/models/piper`
4. `<repo>/../piper-voices` (a `piper-voices` folder next to the repo folder)
5. `~/piper-voices`
6. the folder you run the command from

The easiest choice is a folder called `piper-voices` next to the repo.

## 4. SILMA (Arabic voice, optional)

SILMA is **not part of this repo**. It lives in its own folder with its own environment, because it needs Python 3.12:

```
<SILMA folder>/
    .venv/              <- the SILMA environment (Python 3.12)
    silma_worker.py     <- the background worker Dave starts
```

- Default folder: `D:\work-work\silma-tts` on Windows, `~/silma-tts` on Linux.
- Use a different folder by setting the environment variable `SILMA_DIR` (or `SILMA_DIR` at the top of `dave_voice.py`).
- Dave starts `silma_worker.py` by himself, keeps the model loaded, and asks it for WAV files. `silma_client.py` uses only the standard library, so Dave's own Python needs nothing extra for it.
- SILMA runs on the **CPU**; no GPU is required. The first load is slow (minutes). After that the worker stays loaded until Dave closes.
- If SILMA is missing, crashes or times out, Dave uses the Piper Arabic voice instead (`ARABIC_FALLBACK_TO_PIPER = True`). To use only Piper for Arabic, set `SILMA = False` in `dave_voice.py`.
- Self-test, without Dave: `python silma_client.py "مرحبا، أنا ديف"` (add `--no-play` to only make the file).

## 5. Operating system and sound

**Windows 10/11 (main target)**
- Sound uses `winsound`, which is built into Python. Nothing to install.
- The floating, see-through window needs nothing special.

**Linux**
- Sound is played with `paplay` (PulseAudio / PipeWire) or `aplay` (ALSA). One of them must be installed.
- See-through windows need the desktop **compositor** turned on (Xfce: *Settings > Window Manager Tweaks > Compositor*).

**macOS**: not supported for sound (no player is wired in) and not tested.

## 6. Environment variables (all optional)

| Variable | What it does |
|---|---|
| `SOUNDOS_VOICE_DIR` | extra folder where Piper voice files are searched first |
| `SILMA_DIR` | folder of the SILMA project (`.venv` and `silma_worker.py`) |
| `DAVE_DEBUG=1` | prints every message Dave receives and how long each spoken line took to make |

## 7. Files Dave creates

In your temporary folder (`%TEMP%` on Windows, `/tmp` on Linux):

- `soundos_dave_voice/`: cached speech, so repeated lines play instantly. Safe to delete at any time.
- `dave_silma/`: SILMA's output files and `silma_worker.log` (look here when Arabic is slow or silent).

## 8. Folder layout and how to run

The folder must be named **`ui_tts`** (the code imports `from ui_tts import ...`) and must contain `__init__.py`:

```
<repo>/
    ui_tts/
        __init__.py
        dave_character.py
        dave_desktop.py
        dave_outfits.py
        dave_stage.py
        dave_strings.py
        dave_voice.py
        silma_client.py
        demo_arabic.py
        demo_colors.py
        demo_desktop.py
        demo_outfits.py
        demo_voice.py
    piper-voices/        <- the Piper voice files (section 3)
    REQUIREMENTS.md
```

Run the demos from `<repo>` (the folder that **contains** `ui_tts`):

| Command | Shows |
|---|---|
| `python -m ui_tts.demo_voice` | finds the voice files, speaks, caches, interrupts, queues |
| `python -m ui_tts.demo_arabic` | English and Arabic lines, one after the other |
| `python -m ui_tts.demo_desktop` | Dave on the desktop, with his voice |
| `python -m ui_tts.demo_colors` | the seven colors; type a phrase like "turn pink" |
| `python -m ui_tts.demo_outfits` | the outfits; type "be a clown", or right-click him |

## 9. Quick check

```
python -c "import PySide6, numpy; print('ok')"
python -m piper --help
python -m ui_tts.demo_voice
```

If something is missing, Dave stays silent and prints one hint, once:

| Message (shortened) | Fix |
|---|---|
| `Voice file ... .onnx not found` | download the voice (section 3) and put it, with its `.onnx.json`, in `piper-voices` or set `SOUNDOS_VOICE_DIR` |
| `Is piper-tts installed?` | `python -m pip install piper-tts` |
| `SILMA is not installed here` | set `SILMA_DIR`, install SILMA (section 4), or let Arabic use the Piper fallback |
| no window / black box on Linux | turn on the desktop compositor (section 5) |
