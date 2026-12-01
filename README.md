# Sound OS 🎙️💻

> **Control your Linux PC with your voice — in Egyptian Arabic or English. Fast, private, and works offline.**

---

## 🚀 Quick Start (3 Steps)

### 1. Install (One Command)
Open your terminal and run:
```bash
git clone https://github.com/hamza-mint/Sound-OS.git
cd Sound-OS
./install.sh
```
This automatically installs everything you need: system tools, Python packages, and both **English & Arabic** voices.  
*(During setup, it will ask if you also want to install **Ollama** for offline AI fallback — you can say `n` and still use Sound OS normally.)*

### 2. Start Sound OS
```bash
source .venv/bin/activate
python main.py
```

### 3. Talk to Dave!
Say **"Hey Dave"** or **"ديف"** (or press **Enter**), wait for Dave to answer **"Yes?"**, then say any command:
* **Arabic:** *"افتح المتصفح"* • *"علي الصوت"* • *"وطي الإضاءة"* • *"شغل موسيقى"* • *"سلام"* (to close)
* **English:** *"Open terminal"* • *"Turn up the volume"* • *"Open downloads"* • *"Search for python"* • *"Goodbye"* (to close)

> **Tip:** Right-click Dave's icon in the **system tray** to hide the terminal, auto-start in the background, or quit anytime.

---

## 🗣️ What Can You Say?

| Category | Arabic Examples | English Examples |
|---|---|---|
| **Open / Close Apps** | `افتح المتصفح` • `افتح كروم` • `افتح الحاسبة` • `اقفل المتصفح` • `اقفل التطبيق` | `open browser` • `open chrome` • `open terminal` • `close firefox` • `close app` |
| **Volume & Media** | `علي الصوت` • `وطي الصوت` • `اكتم الصوت` • `شغل موسيقى` | `turn up volume` • `lower volume` • `mute` • `play music` |
| **Brightness** | `اعلي السطوع` • `قلل الإضاءة` | `brightness up` • `dim screen` |
| **Folders & Files** | `افتح التنزيلات` • `اعمل ملف notes.txt` • `اعمل شيت اكسل` • `امسح ملف notes.txt` | `open downloads` • `create file notes.txt` • `create python file test` • `delete file notes.txt` |
| **Web & Email** | `دور على الطقس` • `افتح يوتيوب` • `ابعت رسالة لأحمد` | `search for linux` • `open youtube` • `send a message` |
| **Power & Exit** | `اقفل الجهاز` *(asks confirmation)* • `سلام` / `مع السلامة` *(closes Sound OS)* | `shut down` *(asks confirmation)* • `goodbye` *(closes Sound OS)* |
| **Multiple Commands** | `افتح المتصفح وعلي الصوت` | `open terminal and turn up volume` |

> **Safety First:** Dangerous commands (`shutdown`, `delete_file`) always ask **"Are you sure?"** before running, and `delete_file` only removes files created by Sound OS or inside `~/SoundOS_Files/`.

---

## 🧠 Optional: Local LLM or Free Cloud API

Sound OS understands commands **instantly (< 2 ms)** using built-in rules — **no AI key or heavy model is required**.  
If you want an extra AI helper for unusual phrasing, pick one option in your `.env` file:

### Option 1: Rules Only (Fastest, 100% Offline)
```env
SOUNDOS_LLM=0
```

### Option 2: Local LLM via Ollama (100% Offline & Private)
Best if you have 8+ GB RAM and want everything running locally on your machine:
```bash
curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen3.5:4b
```
```env
SOUNDOS_LLM=1
OLLAMA_URL=http://localhost:11434
SOUNDOS_MODEL=qwen3.5:4b
```

### Option 3: Free Cloud API (Fastest AI Fallback on Any PC)
Best for laptops with less RAM (< 0.5 s response). Only the **short text** of an unrecognized phrase is sent (never audio), and dangerous commands (`shutdown`, `delete_file`) are **never** allowed from the AI.

* **Groq (Free Tier):**
  ```env
  SOUNDOS_LLM=1
  SOUNDOS_LLM_API_URL=https://api.groq.com/openai/v1
  SOUNDOS_LLM_API_KEY=gsk_your_free_key
  SOUNDOS_MODEL=llama-3.1-8b-instant
  ```
* **Google Gemini (Free Tier):**
  ```env
  SOUNDOS_LLM=1
  SOUNDOS_LLM_API_URL=https://generativelanguage.googleapis.com/v1beta/openai
  SOUNDOS_LLM_API_KEY=AIza_your_free_key
  SOUNDOS_MODEL=gemini-2.5-flash
  ```
* **OpenRouter (Free Models):**
  ```env
  SOUNDOS_LLM=1
  SOUNDOS_LLM_API_URL=https://openrouter.ai/api/v1
  SOUNDOS_LLM_API_KEY=sk-or-your_free_key
  SOUNDOS_MODEL=meta-llama/llama-3.1-8b-instruct:free
  ```

---

## 🔧 Troubleshooting & Quick Checks

If your microphone or audio isn't working as expected, run:
```bash
python scripts/doctor.py   # Checks system tools, voices, and setup
python check_mic.py        # Tests your microphone input
```

---

<details>
<summary>🛠️ Advanced Options (Manual Setup, Background Service, Env Vars, & Testing)</summary>

### Manual Setup (Without `./install.sh`)
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
# Ubuntu/Debian:
sudo apt update && sudo apt install libportaudio2 alsa-utils espeak-ng xdotool wmctrl libnotify-bin pulseaudio-utils
# Fedora:
sudo dnf install portaudio alsa-utils espeak-ng xdotool wmctrl libnotify pulseaudio-utils
# Voices:
python -m piper.download_voices --data-dir piper-voices en_US-lessac-medium
python -m piper.download_voices --data-dir piper-voices ar_JO-kareem-medium
```

### Run Without Mic or Without UI
```bash
python main.py --text "افتح المتصفح وعلي الصوت"   # Test with text
python main.py --wav stt/ar_open.wav              # Test with a WAV file
python main.py --no-ui                            # Headless mode (no Dave window)
```

### Background Service (Systemd User Service on X11)
```bash
./scripts/manage_service.sh install   # Install and start on login
./scripts/manage_service.sh status    # Check status
./scripts/manage_service.sh logs      # Follow live logs
./scripts/manage_service.sh stop      # Stop service
```

### Environment Variables (`.env`)
| Variable | Default | Purpose |
|---|---|---|
| `SOUNDOS_DRY_RUN` | `0` (`1` = safe mode) | Simulate actions without changing system state |
| `SOUNDOS_STT_MODEL` | `tiny` (`base` = more accurate) | Whisper speech model size |
| `SOUNDOS_TTS_LANG` | `auto` (`ar` / `en`) | Reply voice language |
| `SOUNDOS_NO_UI` | `0` (`1` = headless) | Hide Dave desktop window |
| `SOUNDOS_LLM` | `1` (`0` = rules only) | Enable/disable AI fallback |
| `SOUNDOS_MODEL` | `qwen3.5:4b` | Model name for Ollama or cloud API |
| `OLLAMA_URL` | `http://localhost:11434` | Local or remote Ollama URL |
| `SOUNDOS_LLM_API_URL` | empty | OpenAI-compatible base URL (Groq/Gemini/OpenRouter) |
| `SOUNDOS_LLM_API_KEY` | empty | API key for `SOUNDOS_LLM_API_URL` |
| `SOUNDOS_MIC_DEVICE` | empty (auto) | Force specific mic device index/name |
| `SOUNDOS_FILES_DIR` | `~` | Folder where `create_file` saves files |

### Automated Testing (927+ tests)
```bash
pytest -q
```

### Repository Structure
```text
Sound-OS/
├── audio/            # Mic capture & wake-word detection (Abram)
├── stt/              # Offline faster-whisper STT (Mahmoud)
├── intent_parser/    # Normalization, compound rules, fuzzy & LLM fallback (Kero)
├── safety/           # Allowlists, sandboxing, confirmation & cooldowns (Antonius)
├── executor/         # Linux OS actions & dry-run (Yassin)
├── ui_tts/           # Dave GUI, system tray & bilingual Piper TTS (Youssef)
├── scripts/          # doctor.py, manage_service.sh, benchmarks
├── tests/            # Automated unit & integration tests (Kareem)
├── install.sh        # One-command installer
├── main.py           # Main pipeline entry point
└── CONTRACT.md       # Module interface contract
```

</details>
