"""
Sound OS - Executor Action Implementations (v2 Enhanced)
Safe command execution for Ubuntu (X11 / Xorg / Wayland).
Follows CONTRACT.md: No shell=True, safe argument lists, never raises exceptions.
"""
import json
import logging
import os
import re
import shutil
import signal
import socket
import subprocess
import tempfile
import threading
import time
import urllib.parse
from pathlib import Path
from typing import Tuple, Dict, Any, Optional

SAFE_FILES_DIR = Path.home() / "SoundOS_Files"
BRIGHTNESS_STATE_FILE = Path("/tmp/.soundos_brightness")


def _is_wayland() -> bool:
    """Detect if we're running on Wayland."""
    return os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland"


def _get_wayland_compositor() -> str:
    """Return the Wayland compositor name (gnome, kde, sway, hyprland, etc.)."""
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
    session = os.environ.get("XDG_SESSION_DESKTOP", "").lower()

    # GNOME
    if "gnome" in desktop or "gnome" in session:
        return "gnome"
    # KDE Plasma
    if "kde" in desktop or "kde" in session or "plasma" in desktop:
        return "kde"
    # Sway
    if "sway" in desktop or "sway" in session:
        return "sway"
    # Hyprland
    if "hyprland" in desktop or "hyprland" in session:
        return "hyprland"
    # wlroots-based (generic)
    if "wlroots" in desktop:
        return "wlroots"
    # Fallback
    return "unknown"


def check_internet_connection(timeout_sec: float = 0.45) -> bool:
    """
    Fast parallel internet connectivity check (DNS/HTTPS socket connect).
    Probes targets concurrently so total worst-case time <= timeout_sec.
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed
    targets = [("1.1.1.1", 53), ("8.8.8.8", 53), ("1.1.1.1", 443)]

    def _probe(host: str, port: int) -> bool:
        try:
            with socket.create_connection((host, port), timeout=timeout_sec):
                return True
        except OSError:
            return False

    with ThreadPoolExecutor(max_workers=len(targets)) as pool:
        futs = [pool.submit(_probe, h, p) for h, p in targets]
        for fut in as_completed(futs):
            if fut.result():
                return True
    return False


# Compatibility alias
is_online = check_internet_connection


def _run_subcommand(args: list[str], timeout_sec: float = 0.85) -> Tuple[bool, str]:
    """Run a command safely without shell=True and terminate it cleanly on timeout.

    Default timeout reduced to 0.85s per CONTRACT.md §7 (executor must complete under 1 second).
    """
    if not args:
        return False, "Empty arguments list."
    binary = args[0]
    if not shutil.which(binary):
        return False, f"Required utility '{binary}' is not installed."

    proc = None
    try:
        popen_kwargs = dict(stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if os.name == "posix":
            popen_kwargs["start_new_session"] = True
        proc = subprocess.Popen(args, **popen_kwargs)
        out, err = proc.communicate(timeout=timeout_sec)
        if proc.returncode == 0:
            return True, (out or "").strip()
        msg = (err or "").strip() or (out or "").strip()
        return False, msg or f"Process exited with code {proc.returncode}."
    except subprocess.TimeoutExpired:
        if proc is not None:
            try:
                if os.name == "posix":
                    os.killpg(proc.pid, signal.SIGTERM)
                else:
                    proc.terminate()
                proc.wait(timeout=0.15)
            except (subprocess.TimeoutExpired, ProcessLookupError, OSError):
                try:
                    if os.name == "posix":
                        os.killpg(proc.pid, signal.SIGKILL)
                    else:
                        proc.kill()
                except (ProcessLookupError, OSError):
                    pass
            try:
                proc.communicate(timeout=0.1)
            except Exception:
                pass
        return False, f"Command timed out after {timeout_sec}s."
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)


def _spawn_detached(args: list[str], timeout_sec: float = 0.85) -> Tuple[bool, str]:
    """Spawn a detached GUI or background process safely."""
    if not args:
        return False, "Empty arguments list."
    binary = args[0]
    if not shutil.which(binary):
        return False, f"Binary '{binary}' is not installed."

    try:
        subprocess.Popen(
            args,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return True, "Launched successfully."
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)


# ---------------------------------------------------------
# Volume & Audio Controls (Supports PipeWire, PulseAudio & ALSA)
# ---------------------------------------------------------
def adjust_volume(direction: str) -> Tuple[bool, str]:
    """
    Adjust volume up (+5%) or down (-5%).
    Senior UX enhancement: Automatically unmute when raising volume.
    Prefers wpctl (PipeWire), then pactl (PulseAudio), then amixer (ALSA).
    """
    delta = "+5%" if direction == "up" else "-5%"

    last_err = ""

    # 1. PipeWire / WirePlumber
    if shutil.which("wpctl"):
        unmute_ok = True
        if direction == "up":
            unmute_ok, unmute_out = _run_subcommand(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "0"])
            if not unmute_ok:
                last_err = unmute_out
        if unmute_ok:
            cmd = ["wpctl", "set-volume", "-l", "1.5", "@DEFAULT_AUDIO_SINK@", delta]
            ok, out = _run_subcommand(cmd)
            if ok:
                return True, "Volume adjusted."
            last_err = out

    # 2. PulseAudio fallback
    if shutil.which("pactl"):
        unmute_ok = True
        if direction == "up":
            unmute_ok, unmute_out = _run_subcommand(["pactl", "set-sink-mute", "@DEFAULT_SINK@", "0"])
            if not unmute_ok:
                last_err = unmute_out
        if unmute_ok:
            cmd = ["pactl", "set-sink-volume", "@DEFAULT_SINK@", delta]
            ok, out = _run_subcommand(cmd)
            if ok:
                return True, "Volume adjusted."
            last_err = out

    # 3. ALSA amixer fallback
    if shutil.which("amixer"):
        unmute_ok = True
        if direction == "up":
            unmute_ok, unmute_out = _run_subcommand(["amixer", "sset", "Master", "unmute"])
            if not unmute_ok:
                last_err = unmute_out
        if unmute_ok:
            cmd = ["amixer", "sset", "Master", "5%+" if direction == "up" else "5%-"]
            ok, out = _run_subcommand(cmd)
            if ok:
                return True, "Volume adjusted."
            last_err = out

    if last_err:
        return False, last_err
    return False, "Neither 'wpctl', 'pactl', nor 'amixer' is installed or responding on this system."


def _set_sink_mute(muted: bool) -> Tuple[bool, str]:
    """Mute or unmute the default audio sink (wpctl -> pactl -> amixer)."""
    val = "1" if muted else "0"
    amixer_arg = "mute" if muted else "unmute"
    done_msg = "Audio muted." if muted else "Audio unmuted."

    if shutil.which("wpctl"):
        ok, out = _run_subcommand(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", val])
        if ok:
            return True, done_msg

    if shutil.which("pactl"):
        ok, out = _run_subcommand(["pactl", "set-sink-mute", "@DEFAULT_SINK@", val])
        if ok:
            return True, done_msg

    if shutil.which("amixer"):
        ok, out = _run_subcommand(["amixer", "sset", "Master", amixer_arg])
        if ok:
            return True, done_msg
        return False, out

    return False, "Neither 'wpctl', 'pactl', nor 'amixer' is installed or responding on this system."


def set_mute() -> Tuple[bool, str]:
    """Mutes the default audio sink (wpctl -> pactl -> amixer)."""
    return _set_sink_mute(True)


def set_unmute() -> Tuple[bool, str]:
    """Unmutes the default audio sink (wpctl -> pactl -> amixer)."""
    return _set_sink_mute(False)


# ---------------------------------------------------------
# Brightness Controls (brightnessctl with VM xrandr fallback)
# ---------------------------------------------------------
def _adjust_vm_xrandr_brightness(direction: str) -> Tuple[bool, str]:
    """
    Software brightness fallback for Virtual Machines (VirtualBox, VMware, QEMU)
    using X11 xrandr gamma scaling.
    """
    if not shutil.which("xrandr"):
        return False, "Neither 'brightnessctl' nor 'xrandr' is available."

    try:
        proc = subprocess.run(
            ["xrandr", "--current"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=2,
        )
        if proc.returncode != 0:
            return False, "Failed to query xrandr display."

        connected_output = None
        for line in proc.stdout.splitlines():
            if " connected" in line:
                connected_output = line.split()[0]
                break

        if not connected_output:
            return False, "No active connected X11 display found."

        # Read current software brightness level (default: 1.0)
        current = 1.0
        if BRIGHTNESS_STATE_FILE.exists():
            try:
                current = float(BRIGHTNESS_STATE_FILE.read_text().strip())
            except Exception:
                current = 1.0

        step = 0.1
        new_val = min(1.5, max(0.2, current + step)) if direction == "up" else min(1.5, max(0.2, current - step))
        new_val = round(new_val, 2)

        gamma_str = f"{new_val}:{new_val}:{new_val}"
        ok, out = _run_subcommand(["xrandr", "--output", connected_output, "--gamma", gamma_str])
        if ok:
            try:
                BRIGHTNESS_STATE_FILE.write_text(str(new_val))
            except Exception:
                pass
            return True, f"VM Display brightness adjusted to {int(new_val * 100)}% via xrandr."
        return False, f"xrandr gamma adjustment failed: {out}"

    except Exception as exc:
        return False, f"xrandr error: {exc}"


def adjust_brightness(direction: str) -> Tuple[bool, str]:
    """
    Adjust display brightness up (+10%) or down (-10%).
    1. First tries hardware brightness via brightnessctl.
    2. If on VM or brightnessctl fails, falls back gracefully to software xrandr.
    """
    delta = "10%+" if direction == "up" else "10%-"
    if shutil.which("brightnessctl"):
        ok, out = _run_subcommand(["brightnessctl", "set", delta])
        if ok:
            return True, "Brightness adjusted."

    # VM Fallback
    return _adjust_vm_xrandr_brightness(direction)


# ---------------------------------------------------------
# Application Controls (Open / Graceful Close)
# ---------------------------------------------------------
_last_launched_process: Optional[str] = None
_process_lock = threading.Lock()


def _try_focus_window(proc_name: str) -> bool:
    """Try to bring a running window to focus using wmctrl (X11), KDE KWin DBus (Wayland/X11),
    or Wayland-native tools (gnome, sway, hyprland)."""
    if not proc_name:
        return False

    # 1. wmctrl (X11 only - will fail silently on Wayland)
    if not _is_wayland() and shutil.which("wmctrl"):
        # -x matches the window CLASS (close to the process name, e.g. "Navigator.firefox"); plain -a matches the
        # window TITLE, which for most apps never contains the process name.
        for args in (["wmctrl", "-x", "-a", proc_name], ["wmctrl", "-a", proc_name]):
            ok, _ = _run_subcommand(args)
            if ok:
                return True

    # 2. KDE KWin DBus (works on both Wayland & X11)
    if shutil.which("gdbus") and os.environ.get("XDG_CURRENT_DESKTOP") == "KDE":
        try:
            res = subprocess.run(
                ["gdbus", "call", "--session", "--dest", "org.kde.KWin",
                 "--object-path", "/WindowsRunner", "--method", "org.kde.krunner1.Match", proc_name],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=0.3
            )
            if res.returncode == 0 and res.stdout:
                m = re.search(r"'(0_\{[^}]+\})'", res.stdout)
                if m:
                    match_id = m.group(1)
                    run_res = subprocess.run(
                        ["gdbus", "call", "--session", "--dest", "org.kde.KWin",
                         "--object-path", "/WindowsRunner", "--method", "org.kde.krunner1.Run", match_id, ""],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=0.3
                    )
                    if run_res.returncode == 0:
                        return True
        except (subprocess.TimeoutExpired, OSError, subprocess.SubprocessError):
            pass

    # 3. Wayland-native window focusing
    if _is_wayland():
        compositor = _get_wayland_compositor()

        # GNOME Shell (uses gjs/gdbus to activate window)
        if compositor == "gnome" and shutil.which("gdbus"):
            try:
                # GNOME: use gdbus to call org.gnome.Shell.ActivateWindow
                # First, get window list via gdbus
                res = subprocess.run(
                    ["gdbus", "call", "--session", "--dest", "org.gnome.Shell",
                     "--object-path", "/org/gnome/Shell", "--method", "org.gnome.Shell.Eval",
                     f"global.get_window_actors().find(w => w.get_meta_window().get_wm_class().includes('{proc_name}'))?.get_meta_window().activate(global.get_current_time())"],
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=0.5
                )
                if res.returncode == 0 and res.stdout.strip().startswith("(true"):
                    return True
            except (subprocess.TimeoutExpired, OSError, subprocess.SubprocessError):
                pass

        # Sway / Hyprland / wlroots - use swaymsg / hyprctl
        if compositor in ("sway", "wlroots") and shutil.which("swaymsg"):
            try:
                # swaymsg: focus window by app_id or window title
                ok, _ = _run_subcommand(["swaymsg", f'[app_id="{proc_name}"] focus'])
                if ok:
                    return True
                # Also try by window title
                ok, _ = _run_subcommand(["swaymsg", f'[title="{proc_name}"] focus'])
                if ok:
                    return True
            except (subprocess.TimeoutExpired, OSError, subprocess.SubprocessError):
                pass

        if compositor == "hyprland" and shutil.which("hyprctl"):
            try:
                # hyprctl: focus window by class
                ok, _ = _run_subcommand(["hyprctl", "dispatch", "focuswindow", f"class:{proc_name}"])
                if ok:
                    return True
            except (subprocess.TimeoutExpired, OSError, subprocess.SubprocessError):
                pass

        # Generic wlr-foreign-toplevel-management (not widely available, skip)

    return False


def launch_app(app_config: Dict[str, Any]) -> Tuple[bool, str]:
    """
    Launch application as a detached background process.
    Senior Enhancement:
    1. If app is already running, bring window to front (Focus) via wmctrl or KDE KWin DBus.
    2. Avoids spawning multiple duplicate windows when app is already running.
    3. Tries primary cmd first, then fallback_cmds / fallbacks for cross-distro compatibility.
    """
    global _last_launched_process
    proc_name = app_config.get("process", "")
    if proc_name:
        with _process_lock:
            _last_launched_process = proc_name

        # Check if app is already running and focus its window
        if _try_focus_window(proc_name):
            return True, f"Focused running {proc_name}."

        # If process is already running in background, try its fallback window classes
        if shutil.which("pgrep"):
            ok, _ = _run_subcommand(["pgrep", "-x", proc_name])
            if ok:
                for alias in app_config.get("process_fallbacks", []):
                    if _try_focus_window(alias):
                        return True, f"Focused running {proc_name}."

    # Try primary cmd
    cmd = app_config.get("cmd", [])
    primary_err = None
    if cmd and shutil.which(cmd[0]):
        ok, msg = _spawn_detached(cmd)
        if ok:
            return True, msg
        primary_err = msg

    # Try fallback commands across distributions (Fedora, Arch, Debian, etc.)
    fallback_candidates = app_config.get("fallback_cmds", []) + app_config.get("fallbacks", [])
    last_fb_err = None
    for fb_cmd in fallback_candidates:
        if fb_cmd and isinstance(fb_cmd, list) and shutil.which(fb_cmd[0]):
            ok, msg = _spawn_detached(fb_cmd)
            if ok:
                if cmd and fb_cmd[0] != cmd[0]:           # never swap programs silently
                    msg = f"{msg} ('{cmd[0]}' is not installed, so '{fb_cmd[0]}' was opened instead.)"
                return True, msg
            last_fb_err = msg

    if last_fb_err is not None:
        return False, last_fb_err
    if primary_err is not None:
        return False, primary_err
    if cmd:
        return _spawn_detached(cmd)
    return False, "No executable command configured for this application."


def terminate_app(app_config: Dict[str, Any]) -> Tuple[bool, str]:
    """
    Terminate application gracefully.
    Senior UX enhancement: Try wmctrl -c first (Graceful close on X11),
    falling back to pkill -x with candidate process names.
    Wayland support: GNOME, KDE, Sway, Hyprland native window closing.
    Supports closing the active/current window or running app when process is 'current'.
    """
    global _last_launched_process
    proc_name = app_config.get("process")
    if not proc_name:
        return False, "No process name defined for this application."

    is_wayland_session = _is_wayland()
    compositor = _get_wayland_compositor() if is_wayland_session else "x11"

    # Generic close: user said "close app" / "اقفل تطبيق" / "اقفل النافذة"
    if proc_name == "current":
        # 1. Close the active window.
        # X11: wmctrl asks the window manager to close it (graceful, the app can
        #    still show "save changes?"), so it goes first; xdotool and KDE DBus follow.
        if not is_wayland_session and shutil.which("wmctrl"):
            ok, _ = _run_subcommand(["wmctrl", "-c", ":ACTIVE:"])
            if ok:
                return True, "Closed active window."
        if not is_wayland_session and shutil.which("xdotool"):
            ok, _ = _run_subcommand(["xdotool", "getactivewindow", "windowclose"])
            if ok:
                return True, "Closed active window."

        # KDE KWin DBus (works on both Wayland & X11)
        if shutil.which("gdbus") and os.environ.get("XDG_CURRENT_DESKTOP") == "KDE":
            ok, _ = _run_subcommand([
                "gdbus", "call", "--session", "--dest", "org.kde.kglobalaccel",
                "--object-path", "/component/kwin",
                "--method", "org.kde.kglobalaccel.Component.invokeShortcut", "Window Close"
            ])
            if ok:
                return True, "Closed active window."

        # Wayland-native active window closing
        if is_wayland_session:
            # GNOME Shell - close active window via DBus
            if compositor == "gnome" and shutil.which("gdbus"):
                try:
                    res = subprocess.run(
                        ["gdbus", "call", "--session", "--dest", "org.gnome.Shell",
                         "--object-path", "/org/gnome/Shell", "--method", "org.gnome.Shell.Eval",
                         "global.display.focus_window?.close()"],
                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=0.5
                    )
                    if res.returncode == 0:
                        return True, "Closed active window."
                except (subprocess.TimeoutExpired, OSError, subprocess.SubprocessError):
                    pass

            # Sway - close focused window
            if compositor in ("sway", "wlroots") and shutil.which("swaymsg"):
                try:
                    ok, _ = _run_subcommand(["swaymsg", "[focused] kill"])
                    if ok:
                        return True, "Closed active window."
                except (subprocess.TimeoutExpired, OSError, subprocess.SubprocessError):
                    pass

            # Hyprland - close active window
            if compositor == "hyprland" and shutil.which("hyprctl"):
                try:
                    ok, _ = _run_subcommand(["hyprctl", "dispatch", "closewindow", "active"])
                    if ok:
                        return True, "Closed active window."
                except (subprocess.TimeoutExpired, OSError, subprocess.SubprocessError):
                    pass

        # 2. Try closing the most recently launched app
        with _process_lock:
            target_proc = _last_launched_process
        if target_proc:
            ok, _ = _run_subcommand(["pkill", "-x", target_proc])
            if ok:
                with _process_lock:
                    if _last_launched_process == target_proc:
                        _last_launched_process = None
                return True, f"Closed {target_proc}."

        # 3. Find any running known desktop application
        known_candidates = [
            "firefox", "google-chrome", "chrome", "chromium", "vlc",
            "thunar", "nautilus", "gnome-calculator", "kcalc",
            "mousepad", "gedit", "xfce4-terminal", "gnome-terminal",
            "code", "telegram-desktop", "spotify", "soffice.bin", "brave-browser", "msedge"
        ]
        if shutil.which("pgrep"):
            for cand in known_candidates:
                ok, _ = _run_subcommand(["pgrep", "-x", cand])
                if ok:
                    _run_subcommand(["pkill", "-x", cand])
                    with _process_lock:
                        if _last_launched_process == cand:
                            _last_launched_process = None
                    return True, f"Closed {cand}."

        # Nothing was closed: say so (reporting success here made the voice answer "Closed" for nothing)
        return False, "No window or known app found to close."

    # 1. Try graceful window close if wmctrl is installed (X11)
    if not is_wayland_session and shutil.which("wmctrl"):
        ok, _ = _run_subcommand(["wmctrl", "-c", proc_name])
        if ok:
            with _process_lock:
                if _last_launched_process == proc_name:
                    _last_launched_process = None
            return True, f"Gracefully closed {proc_name}."

    # KDE KWin DBus for specific app (works on both Wayland & X11)
    if shutil.which("gdbus") and os.environ.get("XDG_CURRENT_DESKTOP") == "KDE":
        try:
            res = subprocess.run(
                ["gdbus", "call", "--session", "--dest", "org.kde.KWin",
                 "--object-path", "/WindowsRunner", "--method", "org.kde.krunner1.Match", proc_name],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=0.3
            )
            if res.returncode == 0 and res.stdout:
                m = re.search(r"'(0_\{[^}]+\})'", res.stdout)
                if m:
                    match_id = m.group(1)
                    run_res = subprocess.run(
                        ["gdbus", "call", "--session", "--dest", "org.kde.KWin",
                         "--object-path", "/WindowsRunner", "--method", "org.kde.krunner1.Run", match_id, ""],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=0.3
                    )
                    if run_res.returncode == 0:
                        with _process_lock:
                            if _last_launched_process == proc_name:
                                _last_launched_process = None
                        return True, f"Gracefully closed {proc_name}."
        except (subprocess.TimeoutExpired, OSError, subprocess.SubprocessError):
            pass

    # Wayland-native window closing for specific app
    if is_wayland_session:
        # GNOME - close by app class
        if compositor == "gnome" and shutil.which("gdbus"):
            try:
                res = subprocess.run(
                    ["gdbus", "call", "--session", "--dest", "org.gnome.Shell",
                     "--object-path", "/org/gnome/Shell", "--method", "org.gnome.Shell.Eval",
                     f"global.get_window_actors().forEach(w => {{ if (w.get_meta_window().get_wm_class().includes('{proc_name}')) w.get_meta_window().close(); }})"],
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=0.5
                )
                if res.returncode == 0:
                    with _process_lock:
                        if _last_launched_process == proc_name:
                            _last_launched_process = None
                    return True, f"Gracefully closed {proc_name}."
            except (subprocess.TimeoutExpired, OSError, subprocess.SubprocessError):
                pass

        # Sway - close by app_id
        if compositor in ("sway", "wlroots") and shutil.which("swaymsg"):
            try:
                ok, _ = _run_subcommand(["swaymsg", f'[app_id="{proc_name}"] kill'])
                if ok:
                    with _process_lock:
                        if _last_launched_process == proc_name:
                            _last_launched_process = None
                    return True, f"Gracefully closed {proc_name}."
            except (subprocess.TimeoutExpired, OSError, subprocess.SubprocessError):
                pass

        # Hyprland - close by class
        if compositor == "hyprland" and shutil.which("hyprctl"):
            try:
                ok, _ = _run_subcommand(["hyprctl", "dispatch", "closewindow", f"class:{proc_name}"])
                if ok:
                    with _process_lock:
                        if _last_launched_process == proc_name:
                            _last_launched_process = None
                    return True, f"Gracefully closed {proc_name}."
            except (subprocess.TimeoutExpired, OSError, subprocess.SubprocessError):
                pass

    # 2. Standard pkill termination with fallbacks
    if not shutil.which("pkill"):
        return False, "'pkill' utility is missing."

    procs = [proc_name] + app_config.get("process_fallbacks", [])
    procs = [p for p in procs if p and isinstance(p, str)]

    closed_any = False
    for p in procs:
        ok, _ = _run_subcommand(["pkill", "-x", p])
        if ok:
            closed_any = True
            with _process_lock:
                if _last_launched_process == p:
                    _last_launched_process = None

    if closed_any:
        return True, f"Closed {proc_name}."
    return False, f"Could not close {proc_name} (process might not be running)."


# ---------------------------------------------------------
# File & Folder Management
# ---------------------------------------------------------
_FILE_MANAGERS = ("dolphin", "thunar", "nautilus", "nemo", "pcmanfm-qt", "pcmanfm", "caja")
_DESKTOP_FM = {"KDE": "dolphin", "XFCE": "thunar", "GNOME": "nautilus", "CINNAMON": "nemo",
               "MATE": "caja", "LXQT": "pcmanfm-qt", "LXDE": "pcmanfm"}


def _file_manager_cmd(path: str) -> list:
    """Command that shows `path` in a FILE MANAGER.

    Plain `xdg-open <folder>` opens whatever program is registered for "inode/directory". On a developer machine
    that is often an editor or a browser (real case: antigravity.desktop), so "open downloads" opened the wrong
    app. We use xdg-open only when the registered handler really is a file manager; otherwise we start one.
    SOUNDOS_FILE_MANAGER=<binary> forces a choice."""
    forced = os.environ.get("SOUNDOS_FILE_MANAGER", "").strip()
    if forced and shutil.which(forced):
        return [forced, path]
    try:
        out = subprocess.run(["xdg-mime", "query", "default", "inode/directory"], capture_output=True,
                             text=True, timeout=2).stdout.lower()
        if any(fm in out for fm in _FILE_MANAGERS) and shutil.which("xdg-open"):
            return ["xdg-open", path]
    except (subprocess.TimeoutExpired, OSError, subprocess.SubprocessError):
        pass
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").upper()
    preferred = [fm for key, fm in _DESKTOP_FM.items() if key in desktop]
    for fm in preferred + list(_FILE_MANAGERS):
        if shutil.which(fm):
            return [fm, path]
    return ["xdg-open", path]


def open_directory(folder_path_str: str) -> Tuple[bool, str]:
    """Open a folder in the file manager (see _file_manager_cmd)."""
    path = Path(os.path.expanduser(folder_path_str)).resolve()
    if not path.exists():
        try:
            path.mkdir(parents=True, exist_ok=True)
        except (OSError, PermissionError) as exc:
            return False, f"Folder does not exist and could not be created: {exc}"

    return _spawn_detached(_file_manager_cmd(str(path)))


def _created_registry_path() -> Path:
    base = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
    return base / "soundos" / "created_files.json"


_CREATED_LOCK = threading.Lock()
_logger = logging.getLogger("soundos.executor.actions")


def _load_created() -> set:
    """Absolute paths of files that Sound OS itself created (the only files outside ~/SoundOS_Files it may delete)."""
    with _CREATED_LOCK:
        try:
            with open(_created_registry_path(), "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, list):
                return set()
            return {p for p in data if isinstance(p, str) and p}
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            return set()


def _save_created(paths: set) -> None:
    with _CREATED_LOCK:
        tmp_path = None
        try:
            reg = _created_registry_path()
            reg.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                dir=str(reg.parent), prefix=".created_", suffix=".tmp",
                delete=False, mode="w", encoding="utf-8",
            ) as tmp:
                tmp_path = tmp.name
                json.dump(sorted(paths), tmp, ensure_ascii=False)
            os.replace(tmp_path, reg)
            tmp_path = None
        except (OSError, json.JSONDecodeError) as exc:
            _logger.warning("Failed to persist created_files registry: %s", exc)
            if tmp_path:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass


def _resolve_user_file_path(filename: str, allow_default: bool = False) -> Tuple[Optional[Path], Optional[Path], Optional[str]]:
    """Validate a user filename against path traversal and resolve base directory + target Path."""
    raw = filename or ""
    if not raw and not allow_default:
        return None, None, "Invalid filename: path traversal is not permitted."
    if "/" in raw or "\\" in raw or ".." in raw or "\x00" in raw or (raw and os.path.isabs(raw)):
        return None, None, "Invalid filename: path traversal is not permitted."

    clean_name = os.path.basename(raw).strip() if raw else ""
    if not clean_name:
        if not allow_default:
            return None, None, "Invalid filename: path traversal is not permitted."
        clean_name = "new_file.txt"

    dest_dir = Path(os.environ.get("SOUNDOS_FILES_DIR", str(Path.home()))).expanduser()
    return dest_dir, dest_dir / clean_name, None


def create_user_file(filename: str = "new_file.txt") -> Tuple[bool, str]:
    """Create a new empty file inside the user's home directory (~).

    Rejects if file already exists (no overwrite).
    """
    dest_dir, target_file, err = _resolve_user_file_path(filename, allow_default=True)
    if err:
        return False, err

    dest_dir.mkdir(parents=True, exist_ok=True)
    clean_name = target_file.name
    if target_file.exists():
        return False, f"File '{clean_name}' already exists."

    try:
        target_file.touch(exist_ok=False)
        _save_created(_load_created() | {str(target_file.resolve())})
        return True, f"File '{clean_name}' created at {dest_dir}."
    except (OSError, PermissionError) as exc:
        return False, f"Failed to create file: {exc}"


def delete_user_file(filename: str, dry_run: bool = False) -> Tuple[bool, str]:
    """
    Safely delete file by sending it to trash via gio trash.
    Checks the user's home directory (~), falling back to ~/SoundOS_Files/.
    """
    dest_dir, target_file, err = _resolve_user_file_path(filename, allow_default=False)
    if err:
        return False, err

    if not (target_file.exists() or target_file.is_symlink()):
        target_file = SAFE_FILES_DIR / target_file.name

    if not (target_file.exists() or target_file.is_symlink()):
        return False, f"File '{filename}' does not exist in {dest_dir}."

    # One policy (CONTRACT.md rule 5): only a plain FILE inside ~/SoundOS_Files, or created by Sound OS earlier.
    if target_file.is_symlink() or not target_file.is_file():
        return False, f"'{filename}' is not a regular file; refusing to delete it."
    real = target_file.resolve()
    in_sandbox = SAFE_FILES_DIR.resolve() in real.parents
    created_by_us = str(real) in _load_created()
    if not (in_sandbox or created_by_us):
        return False, (f"'{filename}' was not created by Sound OS and is not inside {SAFE_FILES_DIR}; "
                       "refusing to delete it.")

    if dry_run:
        return True, f"[DRY-RUN] Simulated trash deletion of {target_file}."

    if not shutil.which("gio"):
        return False, "'gio' utility is missing. Cannot safely trash file."

    # Re-validate immediately before gio trash (F-07 TOCTOU guard)
    if target_file.is_symlink() or not target_file.is_file():
        return False, f"'{filename}' is not a regular file; refusing to delete it."
    recheck_real = target_file.resolve()
    if recheck_real != real:
        return False, f"'{filename}' changed during validation; refusing to delete it."

    ok, out = _run_subcommand(["gio", "trash", str(recheck_real)])
    if ok:
        _save_created(_load_created() - {str(real)})
        return True, f"File '{filename}' moved to trash."
    return False, f"Trash deletion failed: {out}"


# ---------------------------------------------------------
# Web Search & Media
# ---------------------------------------------------------
def _open_url_in_firefox(url: str, timeout_sec: float = 0.85) -> Tuple[bool, str]:
    """Open a URL directly in Firefox if available, falling back to xdg-open."""
    browser = shutil.which("firefox") or shutil.which("firefox-esr") or "xdg-open"
    return _spawn_detached([browser, url], timeout_sec=timeout_sec)


def search_web(query: str, check_net: bool = True, budget_sec: float = 0.85) -> Tuple[bool, str]:
    """
    Open a direct HTTPS URL in Firefox or launch a Google search in the default browser.
    Follows CONTRACT.md §4: 'web_search needs internet; say so in the message if offline.'

    Args:
        query: Search query string or direct http(s):// URL
        check_net: Whether to check internet connectivity
        budget_sec: Remaining time budget for this operation (default 0.85s)
    """
    t0 = time.monotonic()
    clean_query = (query or "").strip()
    if not clean_query:
        return False, "Empty search query."

    if check_net and not check_internet_connection():
        return False, "offline"

    # Check remaining budget before launching browser
    elapsed = time.monotonic() - t0
    remaining = max(0.1, budget_sec - elapsed)

    if clean_query.startswith(("https://", "http://")) and not any(c.isspace() for c in clean_query):
        return _open_url_in_firefox(clean_query, timeout_sec=remaining)

    encoded = urllib.parse.quote(clean_query)
    url = f"https://www.google.com/search?q={encoded}"
    return _spawn_detached(["xdg-open", url], timeout_sec=remaining)


def play_media_content(query: str = "", budget_sec: float = 0.85) -> Tuple[bool, str]:
    """Open media player or search online media.

    Args:
        query: Media search query (artist, song, etc.)
        budget_sec: Remaining time budget for this operation (default 0.85s)
    """
    t0 = time.monotonic()
    clean_query = (query or "").strip()
    if clean_query:
        # If user asked for a specific artist/song, open YouTube search if online
        if not check_internet_connection():
            return False, "offline"

        # Check remaining budget before launching browser
        elapsed = time.monotonic() - t0
        remaining = max(0.1, budget_sec - elapsed)

        encoded = urllib.parse.quote(clean_query)
        return _spawn_detached(["xdg-open", f"https://www.youtube.com/results?search_query={encoded}"], timeout_sec=remaining)
    else:
        # Default: open VLC / MPV / media player or music folder
        for player in ("vlc", "mpv", "totem", "celluloid"):
            if shutil.which(player):
                return _spawn_detached([player])
        return open_directory(str(Path.home() / "Music"))


# ---------------------------------------------------------
# System Actions (Shutdown)
# ---------------------------------------------------------
def system_shutdown(dry_run: bool = False) -> Tuple[bool, str]:
    """Safely shut down the system via systemctl."""
    if dry_run:
        return True, "[DRY-RUN] Simulated system shutdown."

    if not shutil.which("systemctl"):
        return False, "'systemctl' is not available."

    ok, out = _run_subcommand(["systemctl", "poweroff"])
    if ok:
        return True, "System powering off."
    return False, f"Shutdown command failed: {out}"


# ---------------------------------------------------------
# Dave OS Group 1 & 2 Actions: Power/Session & Device Info
# ---------------------------------------------------------
def system_restart(dry_run: bool = False) -> Tuple[bool, str]:
    """Safely restart the system via systemctl."""
    if dry_run:
        return True, "[DRY-RUN] Simulated system restart."
    if not shutil.which("systemctl"):
        return False, "'systemctl' is not available."
    ok, out = _run_subcommand(["systemctl", "reboot"])
    return (True, "Restarting system.") if ok else (False, f"Restart command failed: {out}")


def system_sleep(dry_run: bool = False) -> Tuple[bool, str]:
    """Suspend the computer via systemctl suspend."""
    if dry_run:
        return True, "[DRY-RUN] Simulated sleep mode."
    if not shutil.which("systemctl"):
        return False, "'systemctl' is not available."
    ok, out = _run_subcommand(["systemctl", "suspend"])
    return (True, "Putting system to sleep.") if ok else (False, f"Sleep command failed: {out}")


def lock_screen(dry_run: bool = False) -> Tuple[bool, str]:
    """Lock the current desktop session across X11/Wayland/XFCE."""
    if dry_run:
        return True, "[DRY-RUN] Simulated screen lock."
    for cmd in (
        ["loginctl", "lock-session"],
        ["xdg-screensaver", "lock"],
        ["dm-tool", "lock"],
        ["gnome-screensaver-command", "-l"],
    ):
        if shutil.which(cmd[0]):
            ok, _ = _run_subcommand(cmd)
            if ok:
                return True, "Screen locked."
    return False, "No supported screen locker utility found."


def system_logout(dry_run: bool = False) -> Tuple[bool, str]:
    """Log out of the current desktop session."""
    if dry_run:
        return True, "[DRY-RUN] Simulated logout."
    user = os.environ.get("USER") or ""
    candidates = [
        ["xfce4-session-logout", "--logout"],
        ["gnome-session-quit", "--logout", "--no-prompt"],
    ]
    if user:
        candidates.append(["loginctl", "terminate-user", user])
    for cmd in candidates:
        if shutil.which(cmd[0]):
            ok, _ = _run_subcommand(cmd)
            if ok:
                return True, "Logging out."
    return False, "No supported logout command found."


def take_screenshot(dry_run: bool = False) -> Tuple[bool, str]:
    """Capture a full-screen PNG into ~/Pictures."""
    from datetime import datetime
    pics_dir = Path.home() / "Pictures"
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = pics_dir / f"screenshot_{stamp}.png"
    if dry_run:
        return True, f"[DRY-RUN] Simulated screenshot saved to {dest}."
    pics_dir.mkdir(parents=True, exist_ok=True)
    errors = []
    for cmd in (
        ["xfce4-screenshooter", "-f", "-s", str(dest)],
        ["gnome-screenshot", "-f", str(dest)],
        ["grim", str(dest)],
        ["scrot", str(dest)],
        ["import", "-window", "root", str(dest)],
    ):
        if shutil.which(cmd[0]):
            ok, out = _run_subcommand(cmd, timeout_sec=0.9)
            if ok:
                return True, f"Screenshot saved to {dest}."
            errors.append(f"{cmd[0]}: {out}")
    if errors:
        return False, f"Screenshot failed ({'; '.join(errors)})"
    return False, "No screenshot tool found (install xfce4-screenshooter, gnome-screenshot, grim, or scrot)."


def get_current_time_date(lang: str = "en") -> Tuple[bool, str]:
    """Return formatted local time and date."""
    from datetime import datetime
    now = datetime.now()
    if lang == "ar":
        hour_12 = now.strftime("%I").lstrip("0") or "12"
        minute = now.strftime("%M")
        ampm = "صباحاً" if now.hour < 12 else "مساءً"
        date_str = now.strftime("%Y-%m-%d")
        return True, f"الساعة {hour_12}:{minute} {ampm}، والتاريخ {date_str}."
    return True, f"It is {now.strftime('%I:%M %p').lstrip('0')} on {now.strftime('%A, %B %d, %Y')}."


def get_battery_status(lang: str = "en") -> Tuple[bool, str]:
    """Read battery percentage and charging state from sysfs or acpi."""
    ps_dir = Path("/sys/class/power_supply")
    if ps_dir.exists():
        for entry in sorted(ps_dir.iterdir()):
            if entry.name.startswith("BAT"):
                try:
                    cap = (entry / "capacity").read_text(encoding="utf-8").strip()
                    status = (entry / "status").read_text(encoding="utf-8").strip()
                    if lang == "ar":
                        state_ar = {
                            "Charging": "والشاحن متصل",
                            "Discharging": "على البطارية",
                            "Full": "ومشحونة بالكامل",
                        }.get(status, status)
                        return True, f"البطارية {cap}% ({state_ar})."
                    return True, f"Battery is at {cap}% ({status})."
                except OSError:
                    continue
    if shutil.which("acpi"):
        ok, out = _run_subcommand(["acpi", "-b"])
        if ok and out:
            return True, out
    msg = "لا توجد بطارية متصلة على هذا الجهاز (يعمل على الكهرباء/جهاز مكتبي)." if lang == "ar" else "No battery detected (running on AC power or desktop/VM)."
    return True, msg


def get_system_status(lang: str = "en") -> Tuple[bool, str]:
    """Read RAM usage, CPU load, and free home disk space without external binaries."""
    mem_total_kb = mem_avail_kb = 0
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("MemTotal:"):
                mem_total_kb = int(line.split()[1])
            elif line.startswith("MemAvailable:"):
                mem_avail_kb = int(line.split()[1])
    except OSError:
        pass
    mem_used_pct = int(round(((mem_total_kb - mem_avail_kb) / mem_total_kb) * 100)) if mem_total_kb else 0
    mem_used_gb = round((mem_total_kb - mem_avail_kb) / (1024 * 1024), 1) if mem_total_kb else 0.0
    mem_total_gb = round(mem_total_kb / (1024 * 1024), 1) if mem_total_kb else 0.0

    try:
        load1 = round(os.getloadavg()[0], 2)
    except (OSError, AttributeError):
        load1 = 0.0

    usage = shutil.disk_usage(Path.home())
    free_gb = round(usage.free / (1024 ** 3), 1)
    if lang == "ar":
        return True, (
            f"استهلاك الرام {mem_used_pct}% ({mem_used_gb} من {mem_total_gb} جيجابايت)، "
            f"ضغط المعالج {load1}، والمساحة الفاضية {free_gb} جيجابايت."
        )
    return True, (
        f"RAM usage is {mem_used_pct}% ({mem_used_gb}/{mem_total_gb} GB), "
        f"CPU load {load1}, and {free_gb} GB free disk space."
    )


def control_wifi(state: str = "status", lang: str = "en", dry_run: bool = False) -> Tuple[bool, str]:
    """Control or query Wi-Fi via nmcli."""
    if dry_run:
        return True, (f"[DRY-RUN] Wi-Fi {state}." if lang == "en" else f"[تجربة] الواي فاي: {state}.")
    if not shutil.which("nmcli"):
        return False, ("'nmcli' is not available." if lang == "en" else "أداة 'nmcli' غير متوفرة.")
    if state in ("on", "off"):
        ok, out = _run_subcommand(["nmcli", "radio", "wifi", state])
        if ok:
            if lang == "ar":
                return True, ("تم تشغيل الواي فاي." if state == "on" else "تم إيقاف الواي فاي.")
            return True, (f"Wi-Fi turned {state}.")
        return False, out
    ok, out = _run_subcommand(["nmcli", "radio", "wifi"])
    if ok:
        return True, (f"حالة الواي فاي: {out}." if lang == "ar" else f"Wi-Fi status: {out}.")
    return False, out


def control_bluetooth(state: str = "status", lang: str = "en", dry_run: bool = False) -> Tuple[bool, str]:
    """Control or query Bluetooth via bluetoothctl / rfkill."""
    if dry_run:
        return True, (f"[DRY-RUN] Bluetooth {state}." if lang == "en" else f"[تجربة] البلوتوث: {state}.")
    bt_err = ""
    if shutil.which("bluetoothctl"):
        if state in ("on", "off"):
            ok, out = _run_subcommand(["bluetoothctl", "power", state])
            if ok:
                if lang == "ar":
                    return True, ("تم تشغيل البلوتوث." if state == "on" else "تم إيقاف البلوتوث.")
                return True, f"Bluetooth turned {state}."
            bt_err = out
        else:
            ok, out = _run_subcommand(["bluetoothctl", "show"])
            if ok:
                powered = "on" if "Powered: yes" in out else "off"
                return True, (f"حالة البلوتوث: {powered}." if lang == "ar" else f"Bluetooth is {powered}.")
            bt_err = out
    if shutil.which("rfkill") and state in ("on", "off"):
        cmd = ["rfkill", "unblock" if state == "on" else "block", "bluetooth"]
        ok, out = _run_subcommand(cmd)
        if ok:
            return True, (("تم تشغيل البلوتوث." if state == "on" else "تم إيقاف البلوتوث.") if lang == "ar" else f"Bluetooth turned {state}.")
        return False, out
    if bt_err:
        return False, bt_err
    return False, ("Bluetooth utility is not available." if lang == "en" else "أدوات البلوتوث غير متوفرة.")


# ---------------------------------------------------------
# Dave OS Group 3 & 4 Actions: Media, Windows, Desktop Discovery, Notes/Timer/Trash/Find
# ---------------------------------------------------------
_DESKTOP_CACHE: Optional[Dict[str, Dict[str, Any]]] = None
_DESKTOP_CACHE_LOCK = threading.Lock()
_SAFE_EXEC_BIN = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._+-]{0,48}$")
_NEVER_LAUNCH_BINS = {
    "rm", "dd", "mkfs", "sudo", "su", "bash", "sh", "zsh", "fish", "dash",
    "chmod", "chown", "kill", "pkill", "killall", "reboot", "poweroff", "shutdown",
    "format", "python", "python3", "perl", "ruby", "nc", "ncat", "curl", "wget",
}


def discover_desktop_apps() -> Dict[str, Dict[str, Any]]:
    """Discover installed safe GUI .desktop apps under standard XDG directories."""
    global _DESKTOP_CACHE
    with _DESKTOP_CACHE_LOCK:
        if _DESKTOP_CACHE is not None:
            return _DESKTOP_CACHE
        found: Dict[str, Dict[str, Any]] = {}
        dirs = [
            Path("/usr/share/applications"),
            Path("/usr/local/share/applications"),
            Path.home() / ".local" / "share" / "applications",
        ]
        for d in dirs:
            if not d.is_dir():
                continue
            for entry in sorted(d.glob("*.desktop")):
                try:
                    name = ""
                    exec_line = ""
                    no_display = False
                    app_type = ""
                    for line in entry.read_text(encoding="utf-8", errors="ignore").splitlines():
                        if line.startswith("[") and line != "[Desktop Entry]":
                            break
                        if line.startswith("NoDisplay=") and line.split("=", 1)[1].strip().lower() == "true":
                            no_display = True
                        elif line.startswith("Type="):
                            app_type = line.split("=", 1)[1].strip().lower()
                        elif line.startswith("Name=") and not name:
                            name = line.split("=", 1)[1].strip().lower()
                        elif line.startswith("Exec=") and not exec_line:
                            exec_line = line.split("=", 1)[1].strip()
                    if no_display or (app_type and app_type != "application") or not exec_line:
                        continue
                    import shlex
                    try:
                        tokens = shlex.split(exec_line)
                    except ValueError:
                        tokens = exec_line.split()
                    if tokens and os.path.basename(tokens[0]) == "env":
                        tokens.pop(0)
                    while tokens and "=" in tokens[0]:
                        tokens.pop(0)
                    if not tokens:
                        continue
                    bin_name = os.path.basename(tokens[0].strip('"').strip("'"))
                    if not _SAFE_EXEC_BIN.fullmatch(bin_name) or bin_name.lower() in _NEVER_LAUNCH_BINS:
                        continue
                    _field_codes = {"%f", "%F", "%u", "%U", "%d", "%D", "%n", "%N", "%i", "%c", "%k", "%v", "%m"}
                    args = []
                    for tok in tokens[1:]:
                        if tok in _field_codes:
                            continue
                        cleaned_tok = tok.replace("%%", "%")
                        if any(fc in cleaned_tok for fc in _field_codes):
                            continue
                        args.append(cleaned_tok)
                    stem = entry.stem.lower()
                    cfg = {"cmd": [bin_name] + args, "process": bin_name, "aliases": [stem, name] if name else [stem]}
                    for key in {stem, name, bin_name.lower()}:
                        if key and key not in found:
                            found[key] = cfg
                except OSError:
                    continue
        _DESKTOP_CACHE = found
        return _DESKTOP_CACHE


def discover_desktop_app(app_name: str) -> Optional[Dict[str, Any]]:
    """Return safe launch config for an installed .desktop app matching app_name, or None."""
    key = (app_name or "").strip().lower()
    if not key or key in _NEVER_LAUNCH_BINS:
        return None
    return discover_desktop_apps().get(key)


def set_volume_level(level: int, lang: str = "en", dry_run: bool = False) -> Tuple[bool, str]:
    """Set master volume to an explicit percentage (0..100)."""
    pct = max(0, min(100, int(level)))
    if dry_run:
        return True, (f"[DRY-RUN] Volume set to {pct}%." if lang == "en" else f"[تجربة] تم ضبط الصوت على {pct}%.")
    last_err = ""
    if shutil.which("wpctl"):
        unmute_ok, unmute_out = _run_subcommand(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "0"])
        if unmute_ok:
            ok, out = _run_subcommand(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{pct}%"])
            if ok:
                return True, (f"Volume set to {pct}%." if lang == "en" else f"تم ضبط الصوت على {pct}%.")
            last_err = out
        else:
            last_err = unmute_out
    if shutil.which("pactl"):
        unmute_ok, unmute_out = _run_subcommand(["pactl", "set-sink-mute", "@DEFAULT_SINK@", "0"])
        if unmute_ok:
            ok, out = _run_subcommand(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{pct}%"])
            if ok:
                return True, (f"Volume set to {pct}%." if lang == "en" else f"تم ضبط الصوت على {pct}%.")
            last_err = out
        else:
            last_err = unmute_out
    if shutil.which("amixer"):
        ok, out = _run_subcommand(["amixer", "sset", "Master", f"{pct}%", "unmute"])
        if ok:
            return True, (f"Volume set to {pct}%." if lang == "en" else f"تم ضبط الصوت على {pct}%.")
        last_err = out
    if last_err:
        return False, last_err
    return False, ("No audio mixer utility found." if lang == "en" else "لم يتم العثور على أداة التحكم بالصوت.")


def set_brightness_level(level: int, lang: str = "en", dry_run: bool = False) -> Tuple[bool, str]:
    """Set display brightness to an explicit percentage (clamped 10..100 for safety)."""
    pct = max(10, min(100, int(level)))
    if dry_run:
        return True, (f"[DRY-RUN] Brightness set to {pct}%." if lang == "en" else f"[تجربة] تم ضبط السطوع على {pct}%.")
    if shutil.which("brightnessctl"):
        ok, _ = _run_subcommand(["brightnessctl", "set", f"{pct}%"])
        if ok:
            return True, (f"Brightness set to {pct}%." if lang == "en" else f"تم ضبط السطوع على {pct}%.")
    # VM/X11 fallback via xrandr gamma (map 10..100% -> 0.2..1.0)
    if shutil.which("xrandr"):
        ok, out = _run_subcommand(["xrandr", "--current"])
        if ok:
            connected = next((ln.split()[0] for ln in out.splitlines() if " connected" in ln), None)
            if connected:
                gamma = round(max(0.2, min(1.5, pct / 100.0)), 2)
                g_ok, _ = _run_subcommand(["xrandr", "--output", connected, "--gamma", f"{gamma}:{gamma}:{gamma}"])
                if g_ok:
                    try:
                        BRIGHTNESS_STATE_FILE.write_text(str(gamma))
                    except OSError:
                        pass
                    return True, (f"Brightness set to {pct}%." if lang == "en" else f"تم ضبط السطوع على {pct}%.")
    return False, ("Brightness control is unavailable." if lang == "en" else "تعذر ضبط السطوع على هذا الجهاز.")


def control_media(action: str, lang: str = "en", dry_run: bool = False) -> Tuple[bool, str]:
    """Control active media player (play_pause, next, previous, stop) via playerctl."""
    valid = {"play_pause": "play-pause", "next": "next", "previous": "previous", "stop": "stop"}
    arg = valid.get(action)
    if not arg:
        return False, ("Unsupported media action." if lang == "en" else "إجراء وسائط غير مدعوم.")
    if dry_run:
        return True, (f"[DRY-RUN] Media: {action}." if lang == "en" else f"[تجربة] التحكم بالوسائط: {action}.")
    if not shutil.which("playerctl"):
        return False, ("'playerctl' is not installed." if lang == "en" else "أداة 'playerctl' غير مثبتة.")
    ok, out = _run_subcommand(["playerctl", arg])
    if ok:
        ar_labels = {"play_pause": "تم تبديل تشغيل/إيقاف الوسائط.", "next": "تم الانتقال للتالي.", "previous": "تم الرجوع للسابق.", "stop": "تم إيقاف الوسائط."}
        en_labels = {"play_pause": "Toggled media playback.", "next": "Skipped to next track.", "previous": "Went to previous track.", "stop": "Stopped media playback."}
        return True, (ar_labels[action] if lang == "ar" else en_labels[action])
    return False, (f"Media control failed: {out}" if lang == "en" else f"تعذر التحكم في الوسائط: {out}")


def control_window(action: str, lang: str = "en", dry_run: bool = False) -> Tuple[bool, str]:
    """Manage desktop windows (minimize, maximize, switch, show_desktop) on X11."""
    if action not in {"minimize", "maximize", "switch", "show_desktop"}:
        return False, ("Unsupported window action." if lang == "en" else "إجراء نوافذ غير مدعوم.")
    if dry_run:
        return True, (f"[DRY-RUN] Window action: {action}." if lang == "en" else f"[تجربة] إجراء نافذة: {action}.")
    if _is_wayland() and not shutil.which("wmctrl"):
        return False, ("Window automation is limited under Wayland." if lang == "en" else "التحكم في النوافذ محدود على جلسة Wayland.")
    if action == "show_desktop":
        if shutil.which("wmctrl"):
            ok, out = _run_subcommand(["wmctrl", "-k", "on"])
            if ok:
                return True, ("Showing desktop." if lang == "en" else "تم إظهار سطح المكتب.")
        if shutil.which("xdotool"):
            ok, _ = _run_subcommand(["xdotool", "key", "Super_L+d"])
            if ok:
                return True, ("Showing desktop." if lang == "en" else "تم إظهار سطح المكتب.")
    elif action == "minimize":
        if shutil.which("xdotool"):
            ok, _ = _run_subcommand(["xdotool", "getactivewindow", "windowminimize"])
            if ok:
                return True, ("Window minimized." if lang == "en" else "تم تصغير النافذة.")
        if shutil.which("wmctrl"):
            ok, _ = _run_subcommand(["wmctrl", "-r", ":ACTIVE:", "-b", "add,hidden"])
            if ok:
                return True, ("Window minimized." if lang == "en" else "تم تصغير النافذة.")
    elif action == "maximize":
        if shutil.which("wmctrl"):
            ok, _ = _run_subcommand(["wmctrl", "-r", ":ACTIVE:", "-b", "add,maximized_vert,maximized_horz"])
            if ok:
                return True, ("Window maximized." if lang == "en" else "تم تكبير النافذة.")
    elif action == "switch":
        if shutil.which("xdotool"):
            ok, _ = _run_subcommand(["xdotool", "key", "alt+Tab"])
            if ok:
                return True, ("Switched window." if lang == "en" else "تم التبديل بين النوافذ.")
    return False, ("Required window tool (wmctrl/xdotool) not available." if lang == "en" else "أدوات إدارة النوافذ (wmctrl/xdotool) غير متوفرة.")


def save_note(text: str, lang: str = "en", dry_run: bool = False) -> Tuple[bool, str]:
    """Append a quick note safely inside ~/SoundOS_Files/notes.md."""
    from datetime import datetime
    clean = (text or "").strip()
    if not clean:
        return False, ("Note text is empty." if lang == "en" else "نص الملاحظة فارغ.")
    notes_file = SAFE_FILES_DIR / "notes.md"
    if dry_run:
        return True, (f"[DRY-RUN] Note saved: {clean}" if lang == "en" else f"[تجربة] تم حفظ الملاحظة: {clean}")
    try:
        notes_file.parent.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
        with open(notes_file, "a", encoding="utf-8") as f:
            f.write(f"- [{stamp}] {clean}\n")
        _save_created(_load_created() | {str(notes_file.resolve())})
        return True, (f"Saved note to {notes_file.name}." if lang == "en" else f"تم حفظ الملاحظة في {notes_file.name}.")
    except OSError as exc:
        return False, (f"Failed to save note: {exc}" if lang == "en" else f"فشل حفظ الملاحظة: {exc}")


_TIMERS_LOCK = threading.Lock()
_ACTIVE_TIMERS: list[threading.Timer] = []


def cancel_active_timers() -> int:
    """Cancel and clear all currently active timers. Returns count cancelled."""
    with _TIMERS_LOCK:
        timers = list(_ACTIVE_TIMERS)
        _ACTIVE_TIMERS.clear()
    for t in timers:
        t.cancel()
    return len(timers)


def start_timer(seconds: int, label: str = "", lang: str = "en", dry_run: bool = False) -> Tuple[bool, str]:
    """Schedule a non-blocking daemon timer that notifies + speaks when elapsed."""
    secs = int(seconds)
    if secs <= 0 or secs > 86400:
        return False, ("Timer duration must be between 1s and 24h." if lang == "en" else "مدة المؤقت يجب أن تكون بين ثانية و24 ساعة.")
    desc = (label or "").strip()
    if dry_run:
        return True, (f"[DRY-RUN] Timer set for {secs}s." if lang == "en" else f"[تجربة] تم ضبط مؤقت لمدة {secs} ثانية.")

    timer_ref: list[threading.Timer] = []

    def _ring():
        try:
            import ui_tts
            msg = (f"Timer finished{': ' + desc if desc else '!'}" if lang == "en"
                   else f"انتهى المؤقت{': ' + desc if desc else '!'}")
            ui_tts.notify("Sound OS Timer", msg)
            ui_tts.speak(msg, lang)
        except Exception:
            pass
        finally:
            if timer_ref:
                with _TIMERS_LOCK:
                    try:
                        _ACTIVE_TIMERS.remove(timer_ref[0])
                    except ValueError:
                        pass

    t = threading.Timer(float(secs), _ring)
    timer_ref.append(t)
    t.daemon = True
    with _TIMERS_LOCK:
        _ACTIVE_TIMERS.append(t)
    t.start()
    if lang == "ar":
        return True, f"تم ضبط مؤقت لمدة {secs} ثانية{(' لـ ' + desc) if desc else ''}."
    return True, f"Timer set for {secs} seconds{(' (' + desc + ')') if desc else ''}."


def empty_trash_bin(dry_run: bool = False, lang: str = "en") -> Tuple[bool, str]:
    """Empty the user's desktop trash bin via gio trash --empty."""
    if dry_run:
        return True, ("[DRY-RUN] Simulated emptying trash." if lang == "en" else "[تجربة] تم محاكاة تفريغ سلة المهملات.")
    if not shutil.which("gio"):
        return False, ("'gio' utility is missing." if lang == "en" else "أداة 'gio' غير متوفرة.")
    ok, out = _run_subcommand(["gio", "trash", "--empty"])
    if ok:
        return True, ("Trash emptied." if lang == "en" else "تم تفريغ سلة المهملات.")
    return False, (f"Failed to empty trash: {out}" if lang == "en" else f"فشل تفريغ السلة: {out}")


def find_user_files(
    query: str,
    lang: str = "en",
    max_depth: int = 4,
    max_entries: int = 5000,
    budget_sec: float = 0.6,
) -> Tuple[bool, str]:
    """Safely search for files by name inside ~/SoundOS_Files, Documents, Downloads, Desktop."""
    q = (query or "").strip().lower()
    if not q or "/" in q or "\\" in q or ".." in q:
        return False, ("Invalid search query." if lang == "en" else "كلمة بحث غير صالحة.")
    roots = [
        SAFE_FILES_DIR,
        Path.home() / "Documents",
        Path.home() / "Downloads",
        Path.home() / "Desktop",
    ]
    matches = []
    seen = set()
    visited = 0
    deadline = time.monotonic() + max(0.05, float(budget_sec))
    for root in roots:
        if not root.is_dir() or visited >= max_entries or time.monotonic() >= deadline:
            continue
        root_real = root.resolve()
        base_depth = len(root_real.parts)
        for dirpath, dirnames, filenames in os.walk(root_real, followlinks=False):
            if visited >= max_entries or time.monotonic() >= deadline:
                break
            depth = len(Path(dirpath).parts) - base_depth
            if depth >= max_depth:
                dirnames[:] = []
            else:
                dirnames[:] = [d for d in dirnames if not d.startswith(".")]
            for fn in filenames:
                visited += 1
                if q in fn.lower():
                    p = str(Path(dirpath) / fn)
                    if p not in seen:
                        seen.add(p)
                        matches.append(p)
                        if len(matches) >= 5:
                            break
                if visited >= max_entries or time.monotonic() >= deadline:
                    break
            if len(matches) >= 5:
                break
        if len(matches) >= 5:
            break
    if not matches:
        return False, (f"No files found matching '{query}'." if lang == "en" else f"لم أجد ملفات تطابق '{query}'.")
    names = ", ".join(Path(m).name for m in matches)
    return True, (f"Found: {names}" if lang == "en" else f"وجدت: {names}")
