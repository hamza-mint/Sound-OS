"""Dave on your desktop: no window frame, no box, just Dave floating above everything.

How it fits together:
    dave_character.py  Dave himself: looks, moods, movement (no windows, no libraries)
    dave_stage.py      paints him with Qt on a see-through background
    dave_desktop.py    this file: the public functions + the floating window (PySide6)
    dave_voice.py      his voice (Piper); drives his mouth through set_mouth()

The window runs as a small separate program that this module starts for you the first
time you call a function below, so it never fights your own program for the screen.
When your program ends, Dave closes by himself.

Needs:   python -m pip install PySide6
Debug:   set the environment variable DAVE_DEBUG=1 to see every message Dave receives.
Linux:   the desktop needs its "compositor" on for see-through windows (Xfce: Settings >
         Window Manager Tweaks > Compositor).

Public functions never raise (CONTRACT Rule 7).
"""

import json
import math
import os
import queue
import subprocess
import sys
import threading
import time

from .dave_character import THEME_NAMES
from .dave_outfits import OUTFITS
from .dave_strings import (color_label, detect_color, detect_language, detect_outfit, is_rtl,
                           normalize_lang, outfit_label, outfit_line, t)

SPEAK_OWN_LINES = True        # Dave says his own greeting and click lines out loud
CLICK_LINES = t("click", "en")
SMALL_TALK_PATIENCE = 4.0     # greeting / click lines skipped if they cannot play within this many seconds
WARM_DELAY = 5.0              # wait before warming secondary lines so entrance animation stays smooth

_language = "en"
_color = "white"
_outfit = "none"
_proc = None
_gone = False                 # Dave has been closed: don't bring him back uninvited
_lock = threading.Lock()


# =====================================================================
#  Public functions (used by your program)
# =====================================================================
def _spawn():
    global _proc, _gone
    with _lock:
        if _gone:
            return None
        if os.environ.get("SOUNDOS_NO_UI") == "1" or os.environ.get("SOUNDOS_HEADLESS") == "1":
            return None
        if _proc is not None:
            if _proc.poll() is None:
                return _proc
            _gone = True                  # he quit (or could not start): leave him quit
            return None
        pkg = __name__.rpartition(".")[0] or "ui_tts"
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        flags = 0x08000000 if sys.platform == "win32" else 0     # no extra console window
        env = dict(os.environ)
        if sys.platform.startswith("linux") and "DISPLAY" in os.environ and "QT_QPA_PLATFORM" not in os.environ:
            env["QT_QPA_PLATFORM"] = "xcb"
        _proc = subprocess.Popen([sys.executable, "-W", "ignore::RuntimeWarning", "-m", pkg + ".dave_desktop"],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                                 encoding="utf-8", cwd=root, creationflags=flags, env=env)
        threading.Thread(target=_read_window, args=(_proc,), daemon=True).start()
        if SPEAK_OWN_LINES:
            threading.Thread(target=_warm_voice, daemon=True).start()
        return _proc


def _read_window(proc):
    """The window program tells us things on its output: lines starting with '@dave ' are
    requests (e.g. 'say this out loud'); anything else is a message for the person
    running the program and is passed on."""
    try:
        for line in proc.stdout:
            if line.startswith("@dave "):
                try:
                    _on_window_event(json.loads(line[6:]))
                except Exception:
                    pass
            else:
                print(line, end="", flush=True)
    except Exception:
        pass


def _on_window_event(event):
    global _color, _outfit
    if event.get("color") in THEME_NAMES:
        _color = event["color"]
    if event.get("outfit") in OUTFITS:
        _outfit = event["outfit"]
    if event.get("quit_app"):
        import signal
        try:
            os.kill(os.getpid(), signal.SIGINT)
        except Exception:
            os._exit(0)
        return
    text = event.get("speak")
    if text and SPEAK_OWN_LINES:
        from . import dave_voice
        dave_voice.speak(text, event.get("lang") or _language, patience=SMALL_TALK_PATIENCE)


def _warm_voice():
    """Get his own lines and common responses ready while the window starts, so they play instantly."""
    try:
        time.sleep(WARM_DELAY)
        from . import dave_voice
        from .dave_character import GREETING
        phrases = (GREETING,) + CLICK_LINES + getattr(dave_voice, "COMMON_PHRASES", ())
        for line in phrases:
            dave_voice._warm_one(line, "en")
        if dave_voice.has_arabic_voice():
            dave_voice.preload_arabic()
            for line in (t("greeting", "ar"),) + tuple(t("click", "ar")):
                dave_voice.warm(line, "ar")
    except Exception:
        pass


def _send(cmd, arg=None):
    try:
        p = _spawn()
        if p is None:
            return
        p.stdin.write(json.dumps({"cmd": cmd, "arg": arg}) + "\n")
        p.stdin.flush()
    except Exception:
        pass


def start() -> None:
    """Put Dave on the desktop now. Optional: any other function below also starts him."""
    try:
        _spawn()
    except Exception:
        pass


def stop() -> None:
    """Send Dave home. He will not come back until your program starts again."""
    global _gone
    try:
        _send("quit")
        with _lock:
            _gone = True
            p = _proc
        if p is not None:
            try:
                p.stdin.close()
                p.wait(timeout=3)
            except Exception:
                p.kill()
    except Exception:
        pass


def on_wake() -> None:
    try:
        _send("wake")
    except Exception:
        pass


def set_language(lang) -> None:
    """Switch Dave's language ('en' or 'ar'; also 'ar-EG', 'arabic'...). Never raises."""
    global _language
    try:
        code = normalize_lang(lang)
        if code:
            _language = code
            _send("lang", code)
    except Exception:
        pass


def get_language() -> str:
    """The language Dave is using right now."""
    return _language


def set_color(color) -> bool:
    """Switch Dave's color ('white', 'black', 'green', 'purple', 'grey', 'pink', 'graphite'). Never raises."""
    global _color
    try:
        name = detect_color(color)
        if name is None:
            return False
        _color = name
        _send("color", name)
        return True
    except Exception:
        return False


def get_color() -> str:
    """The color Dave is wearing right now."""
    return _color


def set_outfit(outfit) -> bool:
    """Put an outfit on Dave ('mariachi', 'pharaoh', 'clown', 'none', ...). Never raises."""
    global _outfit
    try:
        name = outfit if outfit in OUTFITS else detect_outfit(outfit)
        if name is None:
            return False
        _outfit = name
        _send("outfit", name)
        return True
    except Exception:
        return False


def get_outfit() -> str:
    """The outfit Dave is wearing right now ('none' if default)."""
    return _outfit


def on_heard(text, lang=None) -> None:
    try:
        text = str(text)
        code = normalize_lang(lang) or detect_language(text, default=_language)
        if code and code != _language:
            set_language(code)
        _send("heard", text if len(text) <= 80 else text[:77] + "...")
    except Exception:
        pass


def on_done(success) -> None:
    try:
        _send("done", bool(success))
    except Exception:
        pass


def set_level(level) -> None:
    """Optional: real mic loudness (0.0 - 1.0)."""
    try:
        _send("level", float(level))
    except Exception:
        pass


def set_mouth(level) -> None:
    """How open Dave's mouth is, 0.0 - 1.0. The voice engine (dave_voice.py) calls this for you
    while he speaks; if no update comes for 0.4 s his mouth closes by itself."""
    try:
        _send("mouth", float(level))
    except Exception:
        pass


def hush() -> None:
    """Close Dave's speech bubble right away."""
    try:
        _send("hush")
    except Exception:
        pass


def set_llm_state(state) -> None:
    """Show the local LLM state on Dave's screen: off | starting | ready | thinking | down."""
    _send("llm", str(state))


def say(text, seconds=3.0) -> None:
    """Dave shows a speech bubble with this text for a few seconds."""
    try:
        _send("say", {"text": str(text), "seconds": float(seconds)})
    except Exception:
        pass


# =====================================================================
#  The floating window (runs inside Dave's own small program)
# =====================================================================
def _make_window_class():
    from PySide6 import QtCore, QtGui, QtWidgets
    from . import dave_stage
    from .dave_character import GREETING, GREET_SECONDS
    from .dave_character import ease_back as _ease_back, ease_out as _ease_out

    Qt = QtCore.Qt
    DEBUG = bool(os.environ.get("DAVE_DEBUG"))
    FLAGS = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
    TEXT_FLAGS = Qt.AlignmentFlag.AlignCenter.value | Qt.TextFlag.TextWordWrap.value
    FLY_IN, WAVE, FLY_OUT = 1.1, 1.5, 1.3     # seconds: fly in, wave hello, fly away
    MIN_STATE_SECONDS = 0.7                    # each mood stays at least this long, so none is missed
    CENTER = QtCore.QPointF(190, 175)          # Dave's middle inside the window (he shrinks toward it)
    SW, SH = dave_stage.SW, dave_stage.SH

    class DaveWindow(QtWidgets.QWidget):
        def __init__(self, commands):
            super().__init__(None, FLAGS)
            self.commands = commands
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
            self.setWindowTitle("Dave")
            screen = QtGui.QGuiApplication.primaryScreen()
            self.sprite = dave_stage.Sprite(time.perf_counter())
            self.setFixedSize(SW, SH)
            geo = screen.availableGeometry()
            self.rest = QtCore.QPoint(geo.right() - SW - 30, geo.bottom() - SH - 10)   # where he lives
            self.start = QtCore.QPoint(geo.right() + 20, geo.top() - 140)   # he arrives from off screen
            self.away = QtCore.QPoint(geo.right() + 80, geo.top() - 200)    # and leaves toward there
            self.move(self.start)
            self.phase, self.phase_t0 = "intro", time.perf_counter()        # intro -> live -> outro
            self.scale, self.landed, self.greeted, self.hello_sent = 0.4, False, False, False
            self.bubble = None
            self.bubble_rect = None
            self.lang = _language
            self.llm_state = "off"
            self.pending, self.next_ok = [], 0.0
            self.speech_until = 0.0                    # while he is speaking, mood bubbles stay out of the way
            self.scene, self.now = None, time.perf_counter()
            self.press = self.drag = None
            self.is_dragging = False
            self.mask_key = None
            self.failed = False
            self.timer = QtCore.QTimer(self)
            self.timer.setTimerType(Qt.TimerType.PreciseTimer)
            self.timer.timeout.connect(self.tick)
            self.timer.start(8)                    # asks for ~120 fps; the screen decides the real rate

        # ----- asking the main program to speak (the voice engine lives there) -----
        def emit(self, event):
            try:
                print("@dave " + json.dumps(event), flush=True)
            except Exception:
                pass

        # ----- speech bubble -----
        def say(self, text, seconds=3.0):
            text = str(text)
            text = text if len(text) <= 70 else text[:67] + "..."
            self.bubble = {"text": text, "t0": time.perf_counter(), "dur": float(seconds)}

        def wear(self, name):
            """Put an outfit on (from the menu or from the main program) and say something about it."""
            if self.sprite.set_outfit(name):
                line = outfit_line(self.sprite.outfit, self.lang)
                if line:
                    self.say(line, 2.2)

        def hush(self):
            b = self.bubble
            if b:
                b["dur"] = min(b["dur"], time.perf_counter() - b["t0"] + 0.2)

        # ----- events from the program that started Dave -----
        def handle(self, msg, now):
            cmd, arg = msg.get("cmd"), msg.get("arg")
            if DEBUG:
                print("[dave] got", json.dumps(msg), file=sys.stderr, flush=True)
            if cmd == "say" and isinstance(arg, dict):
                seconds = float(arg.get("seconds", 3.0))
                self.say(arg.get("text", ""), seconds)
                self.speech_until = now + seconds
            elif cmd in ("wake", "heard", "done"):
                self.sprite.handle(cmd, arg, now)
                if cmd == "wake":
                    self.hush()
                elif cmd == "heard" and now >= self.speech_until:
                    self.say(arg, 2.5)
                elif cmd == "done" and now >= self.speech_until:
                    self.say("Done!" if arg else "Oops, that didn't work.", 2.4)

        # ----- entrance and exit -----
        def begin_exit(self):
            if self.phase == "outro":
                return
            if getattr(self, "_restore_terminal", None) is not None:
                try:
                    self._restore_terminal()
                except Exception:
                    pass
            if getattr(self, "_tray_icon", None) is not None:
                try:
                    self._tray_icon.hide()
                except Exception:
                    pass
            self.phase, self.phase_t0 = "outro", time.perf_counter()
            self.start = self.pos()                    # leave from wherever he is now
            self.pending = []
            self.hush()
            QtCore.QTimer.singleShot(int((FLY_OUT + 2) * 1000), QtWidgets.QApplication.quit)  # safety net

        def animate(self, now):
            """Moves the window and sets his size for the entrance / exit.
            Returns what his body should do, or None while he is just living on the desktop."""
            a = now - self.phase_t0
            if self.phase == "intro":
                if not self.hello_sent:                              # says hello while he flies in
                    self.hello_sent = True
                    self.emit({"speak": GREETING})
                if a < FLY_IN:                                       # swoops in, growing as he gets close
                    e = _ease_out(a / FLY_IN)
                    s = math.sin(math.pi * e)
                    self.move(int(self.start.x() + (self.rest.x() - self.start.x()) * e - 110 * s),
                              int(self.start.y() + (self.rest.y() - self.start.y()) * e - 50 * s))
                    self.scale = 0.4 + 0.6 * e
                    w = math.sin(a * 22) * 6
                    return {"pose_to": [0, 0, -0.3 * (1 - e), 140, 190 + w, 280, 190 - w],
                            "happy": False, "shadow": 0.0}
                if not self.landed:
                    self.landed = True
                    self.move(self.rest)
                    self.scale = 1.0
                st = a - FLY_IN                                      # lands with a hop and waves
                if st > 0.3 and not self.greeted:
                    self.greeted = True
                    if self.bubble is None:
                        self.say(t("greeting", self.lang), GREET_SECONDS)
                if st > WAVE:
                    self.phase = "live"
                    return None
                hop = abs(math.sin(st * 7)) * math.exp(-st * 1.6)
                wv = math.sin(st * 13)
                return {"pose_to": [0, -14 * hop, 0.04 * math.sin(st * 9) * math.exp(-st * 1.2),
                                    166, 228, 300 + 12 * wv, 140 + 3 * wv],
                        "happy": True, "shadow": min(1.0, st / 0.2)}
            if self.phase == "outro":                                # flies away, shrinking
                p = min(1.0, a / FLY_OUT)
                e = p * p                                            # slow take-off, then zooms off
                s = math.sin(math.pi * p)
                self.move(int(self.start.x() + (self.away.x() - self.start.x()) * e),
                          int(self.start.y() + (self.away.y() - self.start.y()) * e - 60 * s))
                self.scale = (1 - p) ** 1.5 + 0.01
                w = math.sin(a * 22) * 6
                if p >= 1.0:
                    QtWidgets.QApplication.quit()
                return {"pose_to": [0, 0, 0.3 * min(1.0, p * 3), 140, 190 + w, 280, 190 - w],
                        "happy": True, "shadow": 0.0}
            return None

        # ----- one frame -----
        def take_messages(self, now):
            """Moods wait until he has landed and each one is shown for a moment,
            so a quick wake -> heard -> done is never squashed into one jump."""
            while True:
                try:
                    msg = self.commands.get_nowait()
                except queue.Empty:
                    break
                cmd = msg.get("cmd")
                if cmd == "quit":
                    self.begin_exit()
                elif cmd == "mouth":                          # follows his voice: always right away
                    self.sprite.set_mouth(msg.get("arg") or 0.0)
                elif cmd == "level":
                    pass
                elif cmd == "hush":
                    self.hush()
                elif cmd == "lang":
                    self.lang = normalize_lang(msg.get("arg")) or self.lang
                elif cmd == "color" and self.phase != "outro":
                    if self.sprite.set_theme(msg.get("arg")):
                        self.say(t("color_set", self.lang).format(name=color_label(self.sprite.theme, self.lang)), 2.2)
                elif cmd == "outfit" and self.phase != "outro":
                    self.wear(msg.get("arg"))
                elif cmd == "llm":                             # status symbol: right away, never queued
                    self.llm_state = str(msg.get("arg") or "off")
                elif cmd == "say" and self.phase != "outro":     # in step with the voice: right away
                    self.handle(msg, now)
                else:
                    self.pending.append(msg)
            if self.phase == "live" and self.pending and now >= self.next_ok:
                msg = self.pending.pop(0)
                self.handle(msg, now)
                if msg.get("cmd") in ("wake", "heard", "done"):
                    self.next_ok = now + MIN_STATE_SECONDS

        def tick(self):
            try:
                now = time.perf_counter()
                self.take_messages(now)
                if self.bubble and now - self.bubble["t0"] > self.bubble["dur"]:
                    self.bubble = None
                self.scene = self.animate(now)
                self.now = now
                self.update_mask()
                self.update()
            except Exception:
                if not self.failed:              # show the first problem, then stay quiet
                    self.failed = True
                    import traceback
                    traceback.print_exc()

        def update_mask(self):
            # Translucent background handles transparency without interfering with mouse drag tracking
            pass

        # ----- painting (Qt draws Dave directly: smooth, see-through, fast) -----
        def paintEvent(self, event):
            p = QtGui.QPainter(self)
            try:
                p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
                p.setRenderHint(QtGui.QPainter.RenderHint.TextAntialiasing)
                p.setCompositionMode(QtGui.QPainter.CompositionMode.CompositionMode_Source)
                p.fillRect(self.rect(), QtGui.QColor(0, 0, 0, 0))     # start fully see-through
                p.setCompositionMode(QtGui.QPainter.CompositionMode.CompositionMode_SourceOver)
                p.translate(CENTER)                                  # shrink toward his middle
                p.scale(self.scale, self.scale)
                p.translate(-CENTER)
                self.sprite.draw(p, self.now, speaking=self.bubble is not None, scene=self.scene)
                self.paint_bubble(p)
                self.paint_llm_indicator(p)
            except Exception:
                if not self.failed:
                    self.failed = True
                    import traceback
                    traceback.print_exc()
            finally:
                # Always end the painter here. If an error ever escaped with the painter still
                # open, Python kept it alive inside the stored traceback and Qt crashed (SIGSEGV
                # in QPainter::end) when the program shut down after the window was gone.
                if p.isActive():
                    p.end()
                del p

        def paint_llm_indicator(self, p):
            """Compact symbol in the top-left corner: lights up with an AI spark when the LLM is actively running."""
            state = getattr(self, "llm_state", "off")
            if state == "thinking":
                # Bright pulsing AI spark badge to show the local LLM is currently working
                pulse = 0.5 + 0.5 * math.sin(self.now * 7.0)
                cx, cy, r = 20.0, 20.0, 11.0
                p.save()
                p.setPen(QtCore.Qt.PenStyle.NoPen)
                glow = QtGui.QColor(245, 158, 11, int(70 + 70 * pulse))
                p.setBrush(glow)
                p.drawEllipse(QtCore.QPointF(cx, cy), r + 3.5 * pulse, r + 3.5 * pulse)
                p.setBrush(QtGui.QColor("#f59e0b"))
                p.drawEllipse(QtCore.QPointF(cx, cy), r, r)
                # 4-point AI spark star inside the circle
                p.setBrush(QtGui.QColor("white"))
                spark = QtGui.QPolygonF([
                    QtCore.QPointF(cx, cy - 6.5),
                    QtCore.QPointF(cx + 2.0, cy - 2.0),
                    QtCore.QPointF(cx + 6.5, cy),
                    QtCore.QPointF(cx + 2.0, cy + 2.0),
                    QtCore.QPointF(cx, cy + 6.5),
                    QtCore.QPointF(cx - 2.0, cy + 2.0),
                    QtCore.QPointF(cx - 6.5, cy),
                    QtCore.QPointF(cx - 2.0, cy - 2.0),
                ])
                p.drawPolygon(spark)
                p.restore()
            elif state in ("starting", "down"):
                # Tiny unobtrusive status dot (no 'LLM ready' text clutter)
                colour = "#1565c0" if state == "starting" else "#c62828"
                p.save()
                p.setPen(QtCore.Qt.PenStyle.NoPen)
                p.setBrush(QtGui.QColor(colour))
                p.drawEllipse(QtCore.QPointF(14.0, 14.0), 4.5, 4.5)
                p.restore()

        def paint_bubble(self, p):
            b = self.bubble
            self.bubble_rect = None
            if not b:
                return
            age = time.perf_counter() - b["t0"]
            g = _ease_back(age / 0.3) * min(1.0, (b["dur"] - age) / 0.2)
            if g <= 0.02:
                return
            font = QtGui.QFont()
            font.setFamilies(["Segoe UI", "Noto Sans Arabic", "Noto Sans", "DejaVu Sans", "Arial"])
            font.setPixelSize(14)
            font.setBold(True)
            p.setFont(font)
            fm = QtGui.QFontMetrics(font)
            box = fm.boundingRect(QtCore.QRect(0, 0, 150, 1000), TEXT_FLAGS, b["text"])
            w, h = max(60, box.width() + 28), box.height() + 20
            tx0, ty0 = dave_stage.TAIL_TIP                          # where the tail touches Dave
            tx, ty = tx0 + self.sprite.pose[0] * 0.5, ty0 + self.sprite.pose[1] * 0.5
            x, y = tx + 10, ty - 14 - h                             # bubble sits up and to the right
            self.bubble_rect = QtCore.QRect(int(tx0 - 6), int(ty0 - 40 - h), int(w + 28), int(h + 56))
            p.save()
            p.translate(tx, ty)                                     # pop in/out around the tail tip
            p.scale(g, g)
            p.translate(-tx, -ty)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QtGui.QColor(240, 244, 252))
            p.drawRoundedRect(QtCore.QRectF(x, y, w, h), 18, 18)
            p.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(x + 14, y + h - 2),
                                           QtCore.QPointF(x + 36, y + h - 2),
                                           QtCore.QPointF(tx, ty)]))
            p.setPen(QtGui.QColor(40, 48, 70))
            opt = QtGui.QTextOption(Qt.AlignmentFlag.AlignCenter)
            opt.setWrapMode(QtGui.QTextOption.WrapMode.WordWrap)
            if is_rtl(b["text"]):                                   # Arabic reads right to left
                opt.setTextDirection(Qt.LayoutDirection.RightToLeft)
            p.drawText(QtCore.QRectF(x + 8, y + 4, w - 16, h - 8), b["text"], opt)
            p.restore()

        # ----- mouse: drag Dave around anywhere freely, click him, right-click for menu -----
        def mousePressEvent(self, event):
            if self.phase != "outro" and event.button() == Qt.MouseButton.LeftButton:
                if self.phase == "intro":
                    self.phase = "live"
                    self.scale = 1.0
                    self.landed = True
                    self.rest = self.pos()
                pos = event.globalPosition().toPoint()
                self.press = pos
                self.drag = pos - self.pos()
                self.is_dragging = False

        def mouseMoveEvent(self, event):
            if self.drag is not None and (event.buttons() & Qt.MouseButton.LeftButton):
                pos = event.globalPosition().toPoint()
                if self.press is not None and (pos - self.press).manhattanLength() >= 3:
                    self.is_dragging = True
                    try:
                        self.setCursor(Qt.CursorShape.ClosedHandCursor)
                    except Exception:
                        pass
                    new_pos = pos - self.drag
                    self.move(new_pos)
                    self.rest = new_pos

        def mouseReleaseEvent(self, event):
            if event.button() == Qt.MouseButton.LeftButton:
                try:
                    self.setCursor(Qt.CursorShape.ArrowCursor)
                except Exception:
                    pass
                if not getattr(self, "is_dragging", False) and self.press is not None:
                    names = THEME_NAMES
                    nxt = names[(names.index(self.sprite.theme) + 1) % len(names)]
                    self.sprite.set_theme(nxt)
                    self.emit({"color": nxt})
                    if self.bubble is None:
                        import random
                        line = random.choice(t("click", self.lang))
                        self.say(line, 1.8)
                        self.emit({"speak": line, "lang": self.lang})
                self.press = self.drag = None
                self.is_dragging = False

        def enterEvent(self, event):
            if not getattr(self, "is_dragging", False):
                try:
                    self.setCursor(Qt.CursorShape.OpenHandCursor)
                except Exception:
                    pass

        def leaveEvent(self, event):
            if not getattr(self, "is_dragging", False):
                try:
                    self.setCursor(Qt.CursorShape.ArrowCursor)
                except Exception:
                    pass

        def contextMenuEvent(self, event):
            menu = QtWidgets.QMenu(self)
            hi = menu.addAction("Say hi")
            sub = menu.addMenu("Change outfit")
            for name in OUTFITS:
                act = sub.addAction(outfit_label(name, self.lang))
                act.setCheckable(True)
                act.setChecked(name == self.sprite.outfit)
                act.setData(name)
            hide_act = menu.addAction("Hide to background")
            menu.addSeparator()
            quit_act = menu.addAction("Quit Sound OS")
            chosen = menu.exec(event.globalPos())
            if chosen is not None and chosen.data() in OUTFITS:
                self.wear(chosen.data())
                self.emit({"outfit": chosen.data()})
            elif chosen == hi:
                greet = t("greeting", self.lang)
                self.say(greet, GREET_SECONDS)
                self.emit({"speak": greet, "lang": self.lang})
            elif chosen == hide_act:
                self.hide()
            elif chosen == quit_act:
                self.emit({"quit_app": True})
                self.begin_exit()

    return DaveWindow


def _make_logo_icon():
    """Draw Dave the Robot as a crisp multi-size QIcon for the window and system tray."""
    from PySide6 import QtCore, QtGui
    icon = QtGui.QIcon()
    for sz in (32, 64, 128):
        pm = QtGui.QPixmap(sz, sz)
        pm.fill(QtCore.Qt.GlobalColor.transparent)
        p = QtGui.QPainter(pm)
        try:
            p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
            s = float(sz)
            pad = s * 0.05
            p.setPen(QtCore.Qt.PenStyle.NoPen)
            p.setBrush(QtGui.QColor("#0f172a"))
            p.drawRoundedRect(QtCore.QRectF(pad, pad, s - 2 * pad, s - 2 * pad), s * 0.24, s * 0.24)

            # Antenna
            p.setBrush(QtGui.QColor("#cbd5e1"))
            p.drawRoundedRect(QtCore.QRectF(s * 0.475, s * 0.125, s * 0.05, s * 0.125), s * 0.025, s * 0.025)
            p.setBrush(QtGui.QColor("#38bdf8"))
            p.drawEllipse(QtCore.QPointF(s * 0.50, s * 0.11), s * 0.048, s * 0.048)

            # Ears
            p.setBrush(QtGui.QColor("#cbd5e1"))
            p.drawRoundedRect(QtCore.QRectF(s * 0.13, s * 0.42, s * 0.08, s * 0.19), s * 0.04, s * 0.04)
            p.drawRoundedRect(QtCore.QRectF(s * 0.79, s * 0.42, s * 0.08, s * 0.19), s * 0.04, s * 0.04)

            # Robot head chassis
            p.setBrush(QtGui.QColor("#ffffff"))
            p.drawRoundedRect(QtCore.QRectF(s * 0.19, s * 0.23, s * 0.62, s * 0.57), s * 0.18, s * 0.18)

            # Dark visor screen
            p.setBrush(QtGui.QColor("#0f172a"))
            p.drawRoundedRect(QtCore.QRectF(s * 0.26, s * 0.33, s * 0.48, s * 0.36), s * 0.11, s * 0.11)

            # Glowing cyan eyes
            p.setBrush(QtGui.QColor("#38bdf8"))
            p.drawEllipse(QtCore.QPointF(s * 0.38, s * 0.48), s * 0.052, s * 0.052)
            p.drawEllipse(QtCore.QPointF(s * 0.62, s * 0.48), s * 0.052, s * 0.052)

            # Happy smile
            smile = QtGui.QPainterPath()
            smile.moveTo(s * 0.40, s * 0.57)
            smile.quadTo(s * 0.50, s * 0.64, s * 0.60, s * 0.57)
            p.setPen(QtGui.QPen(QtGui.QColor("#38bdf8"), max(1.5, s * 0.032),
                                QtCore.Qt.PenStyle.SolidLine, QtCore.Qt.PenCapStyle.RoundCap))
            p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
            p.drawPath(smile)
        finally:
            if p.isActive():
                p.end()
        icon.addPixmap(pm)
    return icon


def _autostart_path():
    cfg = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(cfg, "autostart", "sound-os.desktop")


def _is_autostart_enabled():
    return os.path.isfile(_autostart_path())


def _set_autostart(enabled, icon=None):
    """Enable or disable Linux XDG autostart in background (~/.config/autostart/sound-os.desktop)."""
    path = _autostart_path()
    try:
        if not enabled:
            if os.path.exists(path):
                os.remove(path)
            return True
        os.makedirs(os.path.dirname(path), exist_ok=True)
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        main_py = os.path.join(root, "main.py")
        icon_path = os.path.expanduser("~/.local/share/icons/sound-os.png")
        if icon is not None:
            try:
                os.makedirs(os.path.dirname(icon_path), exist_ok=True)
                icon.pixmap(128, 128).save(icon_path, "PNG")
            except Exception:
                icon_path = "audio-input-microphone"
        desktop = (
            "[Desktop Entry]\n"
            "Type=Application\n"
            "Name=Sound OS\n"
            "Comment=Sound OS Voice Assistant (Background)\n"
            f"Exec={sys.executable} {main_py}\n"
            f"Path={root}\n"
            f"Icon={icon_path}\n"
            "Terminal=false\n"
            "X-GNOME-Autostart-enabled=true\n"
        )
        with open(path, "w", encoding="utf-8") as f:
            f.write(desktop)
        return True
    except Exception:
        return False


def _ancestor_pids():
    """Return ordered list of ancestor PIDs starting from current process."""
    ancestors = []
    seen = set()
    pid = os.getpid()
    while pid > 1 and pid not in seen:
        seen.add(pid)
        ancestors.append(pid)
        try:
            with open(f"/proc/{pid}/stat", "r", encoding="utf-8", errors="ignore") as f:
                stat = f.read()
            rparen = stat.rfind(")")
            if rparen == -1:
                break
            pid = int(stat[rparen + 2:].split()[1])
        except Exception:
            break
    return ancestors


def _find_konsole_service():
    """Return DBus service name 'org.kde.konsole-<pid>' if running inside Konsole, else None."""
    if not sys.platform.startswith("linux"):
        return None
    try:
        from PySide6 import QtDBus
        bus = QtDBus.QDBusConnection.sessionBus()
        if not bus.isConnected():
            return None
        iface_bus = bus.interface()
        for pid in _ancestor_pids():
            svc = f"org.kde.konsole-{pid}"
            if iface_bus.isServiceRegistered(svc).value():
                return svc
    except Exception:
        pass
    return None


def _find_terminal_wid():
    """Return the X11 Window ID (int) of the terminal running Sound OS, or None."""
    if not sys.platform.startswith("linux") or not os.environ.get("DISPLAY"):
        return None
    env_wid = os.environ.get("WINDOWID", "").strip()
    if env_wid:
        try:
            wid = int(env_wid, 0)
            if wid > 0:
                return wid
        except ValueError:
            pass
    ancestors = set(_ancestor_pids())
    if not ancestors:
        return None
    try:
        out = subprocess.check_output(
            ["xprop", "-root", "_NET_CLIENT_LIST"], text=True, timeout=1.0, stderr=subprocess.DEVNULL
        )
        import re as _re
        wids = _re.findall(r"0x[0-9a-fA-F]+", out)
        for w in wids:
            try:
                p_out = subprocess.check_output(
                    ["xprop", "-id", w, "_NET_WM_PID"], text=True, timeout=0.5, stderr=subprocess.DEVNULL
                )
                m = _re.search(r"=\s*(\d+)", p_out)
                if m and int(m.group(1)) in ancestors:
                    return int(w, 16)
            except Exception:
                continue
    except Exception:
        pass
    return None


def _set_terminal_visible(wid, visible):
    """Show or hide an X11 window by ID using libX11.so.6 (no external tools required)."""
    if not wid or not sys.platform.startswith("linux"):
        return False
    try:
        import ctypes
        import ctypes.util
        lib_name = ctypes.util.find_library("X11") or "libX11.so.6"
        x11 = ctypes.CDLL(lib_name)
        x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
        x11.XOpenDisplay.restype = ctypes.c_void_p
        x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
        x11.XFlush.argtypes = [ctypes.c_void_p]
        x11.XDefaultScreen.argtypes = [ctypes.c_void_p]
        x11.XDefaultScreen.restype = ctypes.c_int
        x11.XWithdrawWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int]
        x11.XMapRaised.argtypes = [ctypes.c_void_p, ctypes.c_ulong]

        dpy = x11.XOpenDisplay(None)
        if not dpy:
            return False
        try:
            if visible:
                x11.XMapRaised(dpy, int(wid))
            else:
                scr = x11.XDefaultScreen(dpy)
                x11.XWithdrawWindow(dpy, int(wid), scr)
            x11.XFlush(dpy)
            return True
        finally:
            x11.XCloseDisplay(dpy)
    except Exception:
        return False


def _make_terminal_toggler():
    """Return a callable `set_visible(bool) -> bool` for the parent terminal, or None if unavailable."""
    konsole_svc = _find_konsole_service()
    if konsole_svc:
        def _toggle_konsole(visible):
            try:
                from PySide6 import QtDBus
                bus = QtDBus.QDBusConnection.sessionBus()
                iface = QtDBus.QDBusInterface(
                    konsole_svc, "/konsole/MainWindow_1", "org.qtproject.Qt.QWidget", bus
                )
                if not iface.isValid():
                    return False
                if visible:
                    iface.call("show")
                    iface.call("raise")
                else:
                    iface.call("hide")
                return True
            except Exception:
                return False
        return _toggle_konsole

    term_wid = _find_terminal_wid()
    if term_wid:
        return lambda visible: _set_terminal_visible(term_wid, visible)
    return None


def _setup_tray(app, window, icon):
    """Create system tray icon next to Wi-Fi/battery with English background & quit options."""
    from PySide6 import QtWidgets
    if not QtWidgets.QSystemTrayIcon.isSystemTrayAvailable():
        return None
    tray = QtWidgets.QSystemTrayIcon(icon, parent=window)
    tray.setToolTip("Sound OS - Dave Voice Assistant")

    menu = QtWidgets.QMenu()
    toggle_terminal = _make_terminal_toggler()
    state = {"term_hidden": False}

    if toggle_terminal is not None:
        toggle_act = menu.addAction("Hide Terminal")

        def toggle_target():
            new_hidden = not state["term_hidden"]
            if toggle_terminal(not new_hidden):
                state["term_hidden"] = new_hidden
                toggle_act.setText("Show Terminal" if new_hidden else "Hide Terminal")

        window._restore_terminal = lambda: toggle_terminal(True) if state["term_hidden"] else None
    else:
        toggle_act = menu.addAction("Hide Dave")

        def toggle_target():
            if window.isVisible():
                window.hide()
                toggle_act.setText("Show Dave")
            else:
                window.show()
                window.raise_()
                toggle_act.setText("Hide Dave")

    toggle_act.triggered.connect(toggle_target)

    autostart_act = menu.addAction("Auto-start in Background")
    autostart_act.setCheckable(True)
    autostart_act.setChecked(_is_autostart_enabled())
    autostart_act.triggered.connect(lambda checked: _set_autostart(checked, icon))

    menu.addSeparator()
    quit_act = menu.addAction("Quit Sound OS")

    def quit_all():
        window.emit({"quit_app": True})
        window.begin_exit()

    quit_act.triggered.connect(quit_all)

    def on_activated(reason):
        if reason in (
            QtWidgets.QSystemTrayIcon.ActivationReason.Trigger,
            QtWidgets.QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            toggle_target()

    tray.activated.connect(on_activated)
    tray.setContextMenu(menu)
    tray.show()
    # Keep references alive on window so Qt doesn't garbage-collect them
    window._tray_icon = tray
    window._tray_menu = menu
    return tray


def _window_main():
    if sys.platform.startswith("linux") and "DISPLAY" in os.environ and "QT_QPA_PLATFORM" not in os.environ:
        os.environ["QT_QPA_PLATFORM"] = "xcb"
    try:
        from PySide6 import QtWidgets
    except Exception:
        print("[ui_tts] Dave on the desktop needs PySide6:  python -m pip install PySide6")
        return
    commands = queue.Queue()

    def reader():                       # lines from the program that started Dave
        try:
            sys.stdin.reconfigure(encoding="utf-8")
        except Exception:
            pass
        try:
            for line in sys.stdin:
                try:
                    commands.put(json.loads(line))
                except Exception:
                    pass
        except Exception:
            pass
        commands.put({"cmd": "quit"})   # the program ended: Dave goes home too

    if sys.platform.startswith("linux") and not (os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY")):
        # Qt calls abort() (core dump) when there is no screen to connect to; say it plainly instead.
        sys.stderr.write("Dave: no desktop session found (WAYLAND_DISPLAY/DISPLAY are empty), so he stays home.\n")
        sys.exit(2)

    app = QtWidgets.QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    icon = _make_logo_icon()
    app.setWindowIcon(icon)
    window = _make_window_class()(commands)
    window.setWindowIcon(icon)
    _setup_tray(app, window, icon)
    threading.Thread(target=reader, daemon=True).start()
    window.show()
    code = app.exec()

    # Tear down in the right order, then leave without Python's module cleanup: PySide objects
    # destroyed during interpreter shutdown, after the QApplication is gone, used to segfault.
    try:
        window.close()
        window.deleteLater()
        app.processEvents()
    except Exception:
        pass
    sys.last_exc = sys.last_value = sys.last_type = sys.last_traceback = None
    del window
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except Exception:
            pass
    os._exit(code)


if __name__ == "__main__":
    _window_main()