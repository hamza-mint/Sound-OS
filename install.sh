#!/usr/bin/env bash
# Sound OS — Clean Interactive Installer with Loader & Upfront Choices
# Usage:
#   ./install.sh                # Interactive setup (choose Local Ollama, Free API Key, or Rules Only)
#   ./install.sh --with-ollama  # Non-interactive: install/connect Ollama + qwen3.5:4b
#   ./install.sh --no-llm       # Non-interactive: rules only (SOUNDOS_LLM=0)

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"
LOG_FILE="/tmp/soundos_install.log"
: > "$LOG_FILE"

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

# Run a command quietly in the background with a clean terminal spinner loader
run_step() {
    local label="$1"
    shift
    ("$@") >>"$LOG_FILE" 2>&1 &
    local pid=$!
    local frames=('⠋' '⠙' '⠹' '⠸' '⠼' '⠴' '⠦' '⠧' '⠇' '⠏')
    local i=0
    while kill -0 "$pid" 2>/dev/null; do
        printf "\r  %s %s" "${frames[$((i % 10))]}" "$label"
        i=$((i + 1))
        sleep 0.12
    done
    if wait "$pid"; then
        printf "\r  ✅ %s\n" "$label"
    else
        printf "\r  ❌ %s (failed — see %s)\n" "$label" "$LOG_FILE"
        echo "---- Last 20 lines of log ----"
        tail -n 20 "$LOG_FILE" || true
        exit 1
    fi
}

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

clear 2>/dev/null || true
echo "============================================"
echo "  Sound OS — Setup"
echo "============================================"
echo ""

# Ask user choices FIRST before any downloads start
API_URL=""
API_MODEL=""
API_KEY=""

if [ "$LLM_MODE" = "ask" ]; then
    echo "Choose how Sound OS should understand unusual commands:"
    echo "  1) Local LLM via Ollama (100% offline — auto-connects if installed, or installs it)"
    echo "  2) Free Cloud API Key (Groq / Google Gemini / OpenRouter — fast on low-RAM PCs)"
    echo "  3) Built-in Rules Only (fastest, zero extra downloads)"
    echo ""
    read -r -p "Enter your choice [1/2/3] (default: 3): " choice
    case "${choice:-3}" in
        1) LLM_MODE="ollama" ;;
        2) LLM_MODE="api" ;;
        *) LLM_MODE="none" ;;
    esac

    if [ "$LLM_MODE" = "api" ]; then
        echo ""
        echo "Select your free API provider:"
        echo "  1) Groq (console.groq.com)"
        echo "  2) Google Gemini (aistudio.google.com)"
        echo "  3) OpenRouter (openrouter.ai)"
        echo "  4) Custom OpenAI-compatible URL"
        read -r -p "Provider [1/2/3/4] (default: 1): " prov
        case "${prov:-1}" in
            1) API_URL="https://api.groq.com/openai/v1"; API_MODEL="llama-3.1-8b-instant" ;;
            2) API_URL="https://generativelanguage.googleapis.com/v1beta/openai"; API_MODEL="gemini-2.5-flash" ;;
            3) API_URL="https://openrouter.ai/api/v1"; API_MODEL="meta-llama/llama-3.1-8b-instruct:free" ;;
            4)
                read -r -p "  API Base URL: " API_URL
                read -r -p "  Model Name: " API_MODEL
                ;;
            *) API_URL="https://api.groq.com/openai/v1"; API_MODEL="llama-3.1-8b-instant" ;;
        esac
        read -r -p "  Paste your API Key: " API_KEY
    fi
fi

echo ""
echo "Installing Sound OS (details logged to $LOG_FILE)..."
echo ""

# Authenticate sudo upfront if needed so spinner isn't interrupted by password prompt
if command -v apt-get >/dev/null 2>&1 || command -v dnf >/dev/null 2>&1; then
    sudo -v
fi

# 1) System packages
install_sys_pkgs() {
    if command -v apt-get >/dev/null 2>&1; then
        sudo apt-get update -qq
        sudo apt-get install -y python3 python3-venv python3-pip libportaudio2 alsa-utils espeak-ng xdotool wmctrl libnotify-bin pulseaudio-utils pkg-config libavformat-dev libavcodec-dev libavdevice-dev libavutil-dev libavfilter-dev libswscale-dev libswresample-dev libxcb-cursor0 libxcb-xinerama0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-render-util0 libxcb-shape0 libxkbcommon-x11-0
    elif command -v dnf >/dev/null 2>&1; then
        sudo dnf install -y python3 python3-pip portaudio alsa-utils espeak-ng xdotool wmctrl libnotify pulseaudio-utils pkgconf-pkg-config libxcb xcb-util-cursor xcb-util-wm xcb-util-image xcb-util-keysyms xcb-util-renderutil libxkbcommon-x11
        sudo dnf install -y ffmpeg-free-devel || true
    fi
}
run_step "[1/6] Installing system packages" install_sys_pkgs

# 2) Python virtual environment + dependencies (prefer Python 3.10-3.14 for prebuilt wheels)
setup_python_env() {
    local py_bin=""
    for candidate in python3.12 python3.13 python3.14 python3.11 python3.10 python3; do
        if command -v "$candidate" >/dev/null 2>&1; then
            py_bin="$candidate"
            break
        fi
    done
    if [ -d ".venv" ]; then
        local venv_ver target_ver
        venv_ver="$(.venv/bin/python -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")' 2>/dev/null || echo '')"
        target_ver="$($py_bin -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
        if [ "$venv_ver" != "$target_ver" ]; then
            rm -rf .venv
        fi
    fi
    if [ ! -d ".venv" ]; then
        "$py_bin" -m venv .venv
    fi
    .venv/bin/python -m pip install --upgrade pip -q
    .venv/bin/pip install --prefer-binary -r requirements.txt
}
run_step "[2/6] Setting up Python environment & packages" setup_python_env

# 3) Piper TTS voices (English + Arabic) & optional SILMA environment
download_voices() {
    mkdir -p piper-voices
    for voice in en_US-lessac-medium ar_JO-kareem-medium; do
        if [ ! -f "piper-voices/${voice}.onnx" ] || [ ! -f "piper-voices/${voice}.onnx.json" ]; then
            .venv/bin/python -m piper.download_voices --data-dir piper-voices "${voice}"
        fi
    done

    # If external SILMA worker folder exists (~/silma-tts/silma_worker.py), set up its Python 3.12 venv & deps
    local silma_dir="${SILMA_DIR:-$HOME/silma-tts}"
    if [ -f "$silma_dir/silma_worker.py" ]; then
        local silma_py=""
        for candidate in python3.12 python3.11 python3.13 python3.14 python3; do
            if command -v "$candidate" >/dev/null 2>&1; then
                silma_py="$candidate"
                break
            fi
        done
        if [ ! -d "$silma_dir/.venv" ]; then
            "$silma_py" -m venv "$silma_dir/.venv"
        fi
        "$silma_dir/.venv/bin/python" -m pip install --upgrade pip -q
        if [ -f "$silma_dir/requirements.txt" ]; then
            "$silma_dir/.venv/bin/pip" install --prefer-binary -r "$silma_dir/requirements.txt"
        else
            "$silma_dir/.venv/bin/pip" install --prefer-binary torch transformers soundfile numpy scipy
        fi
    fi
}
run_step "[3/6] Installing English & Arabic voices (Piper / SILMA)" download_voices

# 4) Configure .env & AI mode
configure_ai() {
    if [ ! -f ".env" ] && [ -f ".env.example" ]; then
        cp .env.example .env
    fi
    if [ "$LLM_MODE" = "ollama" ]; then
        if ! command -v ollama >/dev/null 2>&1; then
            curl -fsSL https://ollama.com/install.sh | sh
        fi
        if ! pgrep -x ollama >/dev/null 2>&1; then
            nohup ollama serve >/tmp/soundos_ollama.log 2>&1 &
            sleep 2
        fi
        if ! ollama list 2>/dev/null | grep -q "qwen3.5:4b"; then
            ollama pull qwen3.5:4b
        fi
        set_env_var "SOUNDOS_LLM" "1"
        set_env_var "OLLAMA_URL" "http://localhost:11434"
        set_env_var "SOUNDOS_MODEL" "qwen3.5:4b"
        set_env_var "SOUNDOS_LLM_API_URL" ""
        set_env_var "SOUNDOS_LLM_API_KEY" ""
    elif [ "$LLM_MODE" = "api" ]; then
        set_env_var "SOUNDOS_LLM" "1"
        set_env_var "SOUNDOS_LLM_API_URL" "$API_URL"
        set_env_var "SOUNDOS_LLM_API_KEY" "$API_KEY"
        set_env_var "SOUNDOS_MODEL" "$API_MODEL"
    else
        set_env_var "SOUNDOS_LLM" "0"
    fi
}
run_step "[4/6] Configuring AI & .env" configure_ai

# 5) Microphone Detection
echo "  [5/6] Checking microphone..."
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
    print("     Plug in a microphone and test later with: python scripts/check_mic.py")
PYEOF

# 6) Add Applications Menu Entry
add_menu_entry() {
    local data_home icon_dir app_dir icon_path
    data_home="${XDG_DATA_HOME:-$HOME/.local/share}"
    icon_dir="$data_home/icons/hicolor/128x128/apps"
    app_dir="$data_home/applications"
    mkdir -p "$icon_dir" "$app_dir"
    icon_path="$ROOT/ui_tts/assets/soundos-dave.png"
    if [ -f "$icon_path" ]; then
        cp "$icon_path" "$icon_dir/soundos-dave.png"
        icon_path="$icon_dir/soundos-dave.png"
    elif [ -f "$ROOT/ui_tts/assets/soundos-dave.svg" ]; then
        cp "$ROOT/ui_tts/assets/soundos-dave.svg" "$icon_dir/soundos-dave.svg"
        icon_path="$icon_dir/soundos-dave.svg"
    fi
    cat > "$app_dir/soundos.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Sound OS
Comment=Voice control assistant (Dave) for Arabic & English
Exec=$ROOT/.venv/bin/python $ROOT/main.py
Path=$ROOT
Icon=$icon_path
Terminal=false
Categories=AudioVideo;Utility;Accessibility;
StartupNotify=false
EOF
    chmod +x "$app_dir/soundos.desktop"
    command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$app_dir" || true
    command -v gtk-update-icon-cache >/dev/null 2>&1 && gtk-update-icon-cache -f -t "$data_home/icons/hicolor" || true
    command -v kbuildsycoca6 >/dev/null 2>&1 && kbuildsycoca6 --noincremental || true
}
run_step "[6/6] Adding Sound OS to Applications Menu" add_menu_entry

echo ""
echo "============================================"
echo "  ✅ Sound OS is ready!"
echo "============================================"
echo "  You have TWO ways to start Sound OS:"
echo "    1) From your Applications Menu: look for 'Sound OS' (Dave Robot icon)"
echo "    2) From the terminal:"
echo "         source .venv/bin/activate && python main.py"
echo ""
