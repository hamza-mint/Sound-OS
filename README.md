<p align="center">
  <img src="docs/images/banner.png" alt="Sound OS Banner" width="100%">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/Linux-X11%20%7C%20Wayland-FCC624?style=for-the-badge&logo=linux&logoColor=black" alt="Linux">
  <img src="https://img.shields.io/badge/Languages-Arabic%20%26%20English-0ea5e9?style=for-the-badge" alt="Languages">
  <img src="https://img.shields.io/badge/Tests-928%20Passed-10b981?style=for-the-badge" alt="Tests">
</p>

<p align="center">
  <strong>Control your Linux PC with your voice — in Egyptian Arabic or English. Fast, private, and works offline.</strong>
</p>

---

## 🤖 Meet Dave (Your Animated Assistant)

<p align="center">
  <img src="docs/images/dave_showcase.png" alt="Dave Themes and Outfits" width="100%">
</p>

> **Left-click Dave** to cycle through 7 color themes (`white`, `black`, `green`, `purple`, `grey`, `pink`, `graphite`) • **Right-click** to switch outfits (`Pharaoh`, `Mariachi`, `Clown`, `Santa`, `Noir`, `Suit`, `Legend`), hide the terminal, or quit.

---

## 🗺️ How Sound OS Works (Project Map)

When you speak a command, it flows cleanly from your microphone to Dave's action and voice reply:

```mermaid
flowchart LR
    A["🎙️ Microphone<br/>16 kHz Audio"] --> B["🔔 Wake Word<br/>Hey Dave / ديف"]
    B --> C["🗣️ Speech-to-Text<br/>faster-whisper (Offline)"]
    C --> D["🧠 Intent Parser<br/>Rules + Fuzzy + Optional AI"]
    D --> E{"🛡️ Safety Layer<br/>Allowlist & Sandbox"}
    E -- "allow" --> F["⚡ Executor<br/>Linux Action"]
    E -- "confirm (delete)" --> G["❓ Ask Yes / No"]
    G -- "yes" --> F
    E -- "block (shutdown / unknown)" --> H["🤖 Dave UI & Voice<br/>AR / EN Reply"]
    F --> H

    style A fill:#0f172a,stroke:#38bdf8,color:#f8fafc
    style B fill:#0f172a,stroke:#38bdf8,color:#f8fafc
    style C fill:#1e293b,stroke:#60a5fa,color:#f8fafc
    style D fill:#1e293b,stroke:#a78bfa,color:#f8fafc
    style E fill:#1e293b,stroke:#f59e0b,color:#fef3c7
    style F fill:#064e3b,stroke:#10b981,color:#ecfdf5
    style G fill:#78350f,stroke:#f59e0b,color:#fef3c7
    style H fill:#1e3a8a,stroke:#38bdf8,color:#f8fafc
```

| Folder / File | What It Does |
|---|---|
| `audio/` | Listens to your mic & detects **"Hey Dave"** / **"ديف"** |
| `stt/` | Converts speech to text offline using `faster-whisper` |
| `intent_parser/` | Understands Egyptian Arabic & English commands (Rules + Fuzzy + optional LLM/API) |
| `safety/` | Enforces allowlist, blocks `shutdown` & blacklisted apps, and asks confirmation for `delete_file` |
| `executor/` | Runs the Linux action (open/close apps, volume, brightness, folders, files, web search) |
| `ui_tts/` | Dave's animated desktop character, outfits/colors, system tray & Arabic/English Piper TTS |
| `install.sh` / `main.py` | One-command installer & main pipeline entry point |

---

## 🚀 Installation & Running (3 Simple Steps)

### Step 1: Install Everything (One Command)
Open your terminal and run:
```bash
git clone https://github.com/hamza-mint/Sound-OS.git
cd Sound-OS
./install.sh
```
The installer automatically handles everything for you:
1. Installs system tools, Python packages, and **English & Arabic voices**.
2. Lets you pick your AI mode right in the terminal:
   * **`1` Local LLM (Ollama):** auto-connects if Ollama is already on your PC, or installs it for you.
   * **`2` Free Cloud API Key:** paste your Groq / Gemini / OpenRouter key and it saves `.env` for you.
   * **`3` Built-in Rules Only:** fastest, zero extra downloads.
3. **Detects your microphone** and confirms it's ready (`🎤 Microphone detected: ...`).
4. Adds **Sound OS** (with Dave's robot icon) to your **Applications Menu**.

### Step 2: Start Sound OS (2 Easy Ways)
* **From your Applications Menu:** Open your app menu and click **Sound OS** 🤖.
* **Or from the terminal:**
  ```bash
  source .venv/bin/activate
  python main.py
  ```

### Step 3: Talk to Dave
Say **"Hey Dave"** or **"ديف"** (or press **Enter**), wait for **"Yes?"**, then say any command:
* **Arabic:** *"افتح المتصفح"* • *"علي الصوت"* • *"وطي الإضاءة"* • *"شغل موسيقى"* • *"سلام"* *(closes Sound OS)*
* **English:** *"Open terminal"* • *"Turn up the volume"* • *"Open downloads"* • *"Search for python"* • *"Goodbye"* *(closes Sound OS)*

> **Tip:** Right-click Dave's icon in the **system tray** to hide the terminal, enable auto-start, or quit.

---

## 🧠 How to Connect a Local LLM or Free API Key (Step-by-Step)

Sound OS already understands commands **instantly (< 2 ms)** using built-in rules — you do **not** need an AI model for normal commands.  
Adding an LLM is **optional**: it only helps when you say an unusual phrasing the rules don't recognize.

All AI settings live in a file called **`.env`** inside the `Sound-OS` folder.  
*(If you don't see `.env`, create it by running: `cp .env.example .env`)*

Pick **one** of the 3 options below:

### Option A: No AI (Built-in Rules Only — Fastest)
Best if you want zero extra downloads and instant responses.
Open `.env` and set:
```env
SOUNDOS_LLM=0
```

### Option B: Local LLM with Ollama (100% Offline & Private)
Best if you have **8+ GB RAM** and want everything to stay offline on your PC.

1. **Install Ollama** (one time):
   ```bash
   curl -fsSL https://ollama.com/install.sh | sh
   ```
2. **Download the model** (~3 GB, one time):
   ```bash
   ollama pull qwen3.5:4b
   ```
3. **Put these lines in `.env`:**
   ```env
   SOUNDOS_LLM=1
   OLLAMA_URL=http://localhost:11434
   SOUNDOS_MODEL=qwen3.5:4b
   ```
4. **Run `python main.py`** — Sound OS will start Ollama automatically if it isn't running.

### Option C: Free Cloud API Key (Fastest AI on Any Laptop)
Best for **low-RAM laptops** (< 0.5 s AI response, no 3 GB download).  
Only the **short text** of an unrecognized command is sent (never your voice/audio), and the AI can **never** run dangerous commands (`shutdown`, `delete_file`).

1. **Get a free API key** from any OpenAI-compatible provider:
   * **Groq (Recommended — very fast):** [console.groq.com](https://console.groq.com)
   * **Google Gemini:** [aistudio.google.com](https://aistudio.google.com)
   * **OpenRouter:** [openrouter.ai](https://openrouter.ai)
2. **Open `.env`** in the `Sound-OS` folder (`nano .env` or any text editor).
3. **Paste the lines for your chosen provider** (replace `YOUR_KEY` with your actual key):

   * **Using Groq:**
     ```env
     SOUNDOS_LLM=1
     SOUNDOS_LLM_API_URL=https://api.groq.com/openai/v1
     SOUNDOS_LLM_API_KEY=YOUR_KEY
     SOUNDOS_MODEL=llama-3.1-8b-instant
     ```
   * **Using Google Gemini:**
     ```env
     SOUNDOS_LLM=1
     SOUNDOS_LLM_API_URL=https://generativelanguage.googleapis.com/v1beta/openai
     SOUNDOS_LLM_API_KEY=YOUR_KEY
     SOUNDOS_MODEL=gemini-2.5-flash
     ```
   * **Using OpenRouter:**
     ```env
     SOUNDOS_LLM=1
     SOUNDOS_LLM_API_URL=https://openrouter.ai/api/v1
     SOUNDOS_LLM_API_KEY=YOUR_KEY
     SOUNDOS_MODEL=meta-llama/llama-3.1-8b-instruct:free
     ```
4. **Save `.env` and run `python main.py`** — whenever the AI is thinking, Dave shows a small glowing spark icon!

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

## 🔧 Quick Checks & Troubleshooting

If your mic or audio isn't working properly, run:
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

### Automated Testing (927 tests)
```bash
pytest -q
```

</details>
