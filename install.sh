#!/usr/bin/env bash
# Sound OS — One-Command Interactive Installer for Linux (Ubuntu / Debian / Mint / Fedora)
# Usage:
#   ./install.sh                # Interactive setup (choose Local Ollama, Free API Key, or Rules Only)
#   ./install.sh --with-ollama  # Non-interactive: install/connect Ollama + qwen3.5:4b
#   ./install.sh --no-llm       # Non-interactive: rules only (SOUNDOS_LLM=0)

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

LLM_MODE="ask"
for arg in "$@"; do
    case "$arg" in
        --with-ollama) LLM_MODE="ollama" ;;
        --no-llm)      LLM_MODE="none" ;;
        -h|--help)
            echo "Sound OS Installer"
            echo "  ./install.sh                Interactive setup"
            echo "  ./install.sh --with-ollama  Install/connect local Ollama + qwen3.5:4b"
            echo "  ./install.sh --no-llm       Skip LLM (use built-in rules only)"
            exit 0
            ;;
        *)
            echo "Unknown option: $arg (use --help)"
            exit 1
            ;;
    esac
done

# Helper: set or update a KEY=VALUE line in .env without duplicating keys
set_env_var() {
    local key="$1"
    local val="$2"
    .venv/bin/python - "$key" "$val" <<'PYEOF'
import sys
from pathlib import Path

key, val = sys.argv[1], sys.argv[2]
env_path = Path(".env")
lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
out = []
found = False
for line in lines:
    stripped = line.lstrip()
    if stripped.startswith(f"{key}=") or stripped.startswith(f"# {key}="):
        if not found:
            out.append(f"{key}={val}")
            found = True
        continue
    out.append(line)
if not found:
    out.append(f"{key}={val}")
env_path.write_text("\n".join(out) + "\n", encoding="utf-8")
PYEOF
}

echo "============================================"
echo "  Sound OS - Setup"
echo "============================================"

# 1) System packages
echo ""
echo "[1/6] Installing system packages..."
if command -v apt-get >/dev/null 2>&1; then
    sudo apt-get update -qq
    sudo apt-get install -y python3 python3-venv python3-pip libportaudio2 alsa-utils espeak-ng xdotool wmctrl libnotify-bin pulseaudio-utils pkg-config libavformat-dev libavcodec-dev libavdevice-dev libavutil-dev libavfilter-dev libswscale-dev libswresample-dev
elif command -v dnf >/dev/null 2>&1; then
    sudo dnf install -y python3 python3-pip portaudio alsa-utils espeak-ng xdotool wmctrl libnotify pulseaudio-utils pkgconf-pkg-config
    sudo dnf install -y ffmpeg-free-devel >/dev/null 2>&1 || true
else
    echo "Unsupported package manager. Please install: python3, portaudio, alsa-utils, espeak-ng, xdotool, wmctrl."
fi

# 2) Python virtual environment + dependencies (prefer 3.10-3.14 so prebuilt wheels like `av` work cleanly)
echo ""
echo "[2/6] Setting up Python virtual environment (.venv)..."
PY_BIN=""
for candidate in python3.12 python3.13 python3.14 python3.11 python3.10 python3; do
    if command -v "$candidate" >/dev/null 2>&1; then
        PY_BIN="$candidate"
        break
    fi
done
echo "  Using Python: $($PY_BIN --version)"
if [ -d ".venv" ]; then
    VENV_VER="$(.venv/bin/python -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")' 2>/dev/null || echo '')"
    TARGET_VER="$($PY_BIN -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
    if [ "$VENV_VER" != "$TARGET_VER" ]; then
        echo "  Recreating .venv with Python $TARGET_VER (was $VENV_VER)..."
        rm -rf .venv
    fi
fi
if [ ! -d ".venv" ]; then
    "$PY_BIN" -m venv .venv
fi
.venv/bin/python -m pip install --upgrade pip -q
.venv/bin/pip install --prefer-binary -r requirements.txt

# 3) Piper TTS voices (English + Arabic)
echo ""
echo "[3/6] Checking Piper voices (English + Arabic)..."
mkdir -p piper-voices
for voice in en_US-lessac-medium ar_JO-kareem-medium; do
    if [ -f "piper-voices/${voice}.onnx" ] && [ -f "piper-voices/${voice}.onnx.json" ]; then
        echo "  Already installed: ${voice}"
    else
        echo "  Downloading ${voice}..."
        .venv/bin/python -m piper.download_voices --data-dir piper-voices "${voice}"
    fi
done

# 4) Default .env file
echo ""
echo "[4/6] Checking .env configuration..."
if [ ! -f ".env" ] && [ -f ".env.example" ]; then
    cp .env.example .env
    echo "  Created .env from .env.example."
else
    echo "  .env already exists (keeping your existing settings)."
fi

# 5) Smart AI / LLM Setup (Local Ollama, Free Cloud API, or Rules Only)
echo ""
echo "[5/6] Smart AI Fallback Setup (Optional):"
if [ "$LLM_MODE" = "ask" ]; then
    echo "  1) Local LLM via Ollama (100% offline — auto-connects if already installed, or installs it)"
    echo "  2) Free Cloud API Key (Groq / Google Gemini / OpenRouter — fast on low-RAM PCs)"
    echo "  3) Built-in Rules Only (fastest, zero downloads)"
    read -r -p "Choose an option [1/2/3] (default: 3): " choice
    case "${choice:-3}" in
        1) LLM_MODE="ollama" ;;
        2) LLM_MODE="api" ;;
        *) LLM_MODE="none" ;;
    esac
fi

if [ "$LLM_MODE" = "ollama" ]; then
    if command -v ollama >/dev/null 2>&1; then
        echo "  ✅ Ollama is already installed! Connecting automatically..."
    else
        echo "  Ollama not found — installing Ollama..."
        curl -fsSL https://ollama.com/install.sh | sh
    fi
    if ! pgrep -x ollama >/dev/null 2>&1; then
        echo "  Starting Ollama service..."
        nohup ollama serve >/tmp/soundos_ollama.log 2>&1 &
        sleep 2
    fi
    if ollama list 2>/dev/null | grep -q "qwen3.5:4b"; then
        echo "  ✅ Model qwen3.5:4b is already downloaded!"
    else
        echo "  Downloading qwen3.5:4b (~3 GB)..."
        ollama pull qwen3.5:4b
    fi
    set_env_var "SOUNDOS_LLM" "1"
    set_env_var "OLLAMA_URL" "http://localhost:11434"
    set_env_var "SOUNDOS_MODEL" "qwen3.5:4b"
    set_env_var "SOUNDOS_LLM_API_URL" ""
    set_env_var "SOUNDOS_LLM_API_KEY" ""
    echo "  ✅ Connected Sound OS to local Ollama (qwen3.5:4b)."

elif [ "$LLM_MODE" = "api" ]; then
    echo "  Choose your free API provider:"
    echo "    1) Groq (console.groq.com)"
    echo "    2) Google Gemini (aistudio.google.com)"
    echo "    3) OpenRouter (openrouter.ai)"
    echo "    4) Custom OpenAI-compatible URL"
    read -r -p "  Provider [1/2/3/4]: " prov
    case "${prov:-1}" in
        1)
            API_URL="https://api.groq.com/openai/v1"
            API_MODEL="llama-3.1-8b-instant"
            ;;
        2)
            API_URL="https://generativelanguage.googleapis.com/v1beta/openai"
            API_MODEL="gemini-2.5-flash"
            ;;
        3)
            API_URL="https://openrouter.ai/api/v1"
            API_MODEL="meta-llama/llama-3.1-8b-instruct:free"
            ;;
        4)
            read -r -p "  Enter API Base URL: " API_URL
            read -r -p "  Enter Model Name: " API_MODEL
            ;;
        *)
            API_URL="https://api.groq.com/openai/v1"
            API_MODEL="llama-3.1-8b-instant"
            ;;
    esac
    read -r -p "  Paste your API Key: " API_KEY
    set_env_var "SOUNDOS_LLM" "1"
    set_env_var "SOUNDOS_LLM_API_URL" "$API_URL"
    set_env_var "SOUNDOS_LLM_API_KEY" "$API_KEY"
    set_env_var "SOUNDOS_MODEL" "$API_MODEL"
    echo "  ✅ Saved Cloud API configuration ($API_MODEL) to .env."

else
    set_env_var "SOUNDOS_LLM" "0"
    echo "  ✅ Configured Sound OS to use built-in rules only (SOUNDOS_LLM=0)."
fi

# 6) Microphone Detection
echo ""
echo "[6/6] Detecting Microphone..."
.venv/bin/python - <<'PYEOF'
try:
    import sounddevice as sd
    dev = sd.query_devices(kind="input")
    name = dev.get("name", "Unknown Microphone")
    ch = dev.get("max_input_channels", 1)
    sr = int(dev.get("default_samplerate", 16000))
    print(f"  🎤 Microphone detected: {name} ({ch}ch, {sr} Hz) — Ready!")
except Exception as exc:
    print(f"  ⚠️  No default microphone detected ({exc}).")
    print("     Plug in a microphone and test later with: python check_mic.py")
PYEOF

echo ""
echo "============================================"
echo "  Adding Sound OS to Applications Menu..."
echo "============================================"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
ICON_DIR="$DATA_HOME/icons/hicolor/128x128/apps"
APP_DIR="$DATA_HOME/applications"
mkdir -p "$ICON_DIR" "$APP_DIR"
ICON_PATH="$ROOT/ui_tts/assets/soundos-dave.png"
if [ -f "$ICON_PATH" ]; then
    cp "$ICON_PATH" "$ICON_DIR/soundos-dave.png"
    ICON_PATH="$ICON_DIR/soundos-dave.png"
elif [ -f "$ROOT/ui_tts/assets/soundos-dave.svg" ]; then
    cp "$ROOT/ui_tts/assets/soundos-dave.svg" "$ICON_DIR/soundos-dave.svg"
    ICON_PATH="$ICON_DIR/soundos-dave.svg"
fi
cat > "$APP_DIR/soundos.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Sound OS
Comment=Voice control assistant (Dave) for Arabic & English
Exec=$ROOT/.venv/bin/python $ROOT/main.py
Path=$ROOT
Icon=$ICON_PATH
Terminal=false
Categories=AudioVideo;Utility;Accessibility;
StartupNotify=false
EOF
chmod +x "$APP_DIR/soundos.desktop"
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$APP_DIR" >/dev/null 2>&1 || true
command -v gtk-update-icon-cache >/dev/null 2>&1 && gtk-update-icon-cache -f -t "$DATA_HOME/icons/hicolor" >/dev/null 2>&1 || true
command -v kbuildsycoca6 >/dev/null 2>&1 && kbuildsycoca6 --noincremental >/dev/null 2>&1 || true

echo ""
echo "============================================"
echo "  Running system check (doctor.py)..."
echo "============================================"
.venv/bin/python scripts/doctor.py || true

echo ""
echo "✅ Sound OS is ready!"
echo ""
echo "  You have TWO ways to start Sound OS:"
echo "    1) From your Applications Menu: look for 'Sound OS' (Dave Robot icon)"
echo "    2) From the terminal:"
echo "         source .venv/bin/activate && python main.py"
echo ""
