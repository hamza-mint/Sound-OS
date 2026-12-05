#!/usr/bin/env bash
# Sound OS — One-Command Installer for Linux (Ubuntu / Debian / Mint / Fedora)
# Usage:
#   ./install.sh                # Interactive install (asks about optional local LLM)
#   ./install.sh --with-ollama  # Also install Ollama + qwen3.5:4b automatically
#   ./install.sh --no-llm       # Skip local Ollama setup (use rules or free cloud API)

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

LLM_MODE="ask"
for arg in "$@"; do
    case "$arg" in
        --with-ollama) LLM_MODE="yes" ;;
        --no-llm)      LLM_MODE="no" ;;
        -h|--help)
            echo "Sound OS Installer"
            echo "  ./install.sh                Interactive setup"
            echo "  ./install.sh --with-ollama  Install local Ollama + qwen3.5:4b"
            echo "  ./install.sh --no-llm       Skip local Ollama (rules / free API)"
            exit 0
            ;;
        *)
            echo "Unknown option: $arg (use --help)"
            exit 1
            ;;
    esac
done

echo "============================================"
echo "  Sound OS - One-Command Setup"
echo "============================================"

# 1) System packages
echo ""
echo "[1/5] Installing system packages..."
if command -v apt-get >/dev/null 2>&1; then
    sudo apt-get update -qq
    sudo apt-get install -y python3 python3-venv python3-pip libportaudio2 alsa-utils espeak-ng xdotool wmctrl libnotify-bin pulseaudio-utils
elif command -v dnf >/dev/null 2>&1; then
    sudo dnf install -y python3 python3-pip portaudio alsa-utils espeak-ng xdotool wmctrl libnotify pulseaudio-utils
else
    echo "Unsupported package manager. Please install: python3, portaudio, alsa-utils, espeak-ng, xdotool, wmctrl."
fi

# 2) Python virtual environment + dependencies
echo ""
echo "[2/5] Setting up Python virtual environment (.venv)..."
if [ ! -d ".venv" ]; then
    python3 -m venv .venv
fi
.venv/bin/python -m pip install --upgrade pip -q
.venv/bin/pip install -r requirements.txt

# 3) Piper TTS voices (English + Arabic)
echo ""
echo "[3/5] Checking Piper voices (English + Arabic)..."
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
echo "[4/5] Checking .env configuration..."
if [ ! -f ".env" ] && [ -f ".env.example" ]; then
    cp .env.example .env
    echo "  Created .env from .env.example (edit .env if you want to add a free API key)."
else
    echo "  .env already exists (kept your settings)."
fi

# 5) Optional Local LLM (Ollama)
echo ""
echo "[5/5] Optional Smart Fallback (Local LLM via Ollama)..."
if [ "$LLM_MODE" = "ask" ]; then
    read -r -p "Install local Ollama + qwen3.5:4b (~3 GB, 100% offline)? [y/N] " reply
    case "${reply:-n}" in
        [yY]|[yY][eE][sS]) LLM_MODE="yes" ;;
        *) LLM_MODE="no" ;;
    esac
fi

if [ "$LLM_MODE" = "yes" ]; then
    if ! command -v ollama >/dev/null 2>&1; then
        echo "  Installing Ollama..."
        curl -fsSL https://ollama.com/install.sh | sh
    fi
    if ! pgrep -x ollama >/dev/null 2>&1; then
        nohup ollama serve >/tmp/soundos_ollama.log 2>&1 &
        sleep 2
    fi
    echo "  Pulling qwen3.5:4b..."
    ollama pull qwen3.5:4b
else
    echo "  Skipped local Ollama. Sound OS still works with built-in rules (or a free cloud API in .env)."
fi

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
