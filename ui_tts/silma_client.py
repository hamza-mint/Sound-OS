#!/usr/bin/env python3
"""silma_client.py: Dave's Arabic voice. Put this file in Dave's project (next to the code that speaks).

It uses ONLY the standard library, so it works in whatever Python Dave runs on. SILMA itself needs
Python 3.12 and lives in its own environment, so this client starts silma_worker.py (in
D:\\work-work\\silma-tts\\) as a background process, keeps it running, and asks it for WAV files.

----------------------------------------------------------------------------------------------
HOW DAVE USES IT   (in the place where Dave speaks an ARABIC reply; English is not touched)

    from silma_client import SilmaVoice

    voice = SilmaVoice()            # once, when Dave starts
    voice.start()                   # loads the model in the background (takes a while on CPU)

    # ...when Dave has an Arabic reply to speak:
    def on_done(path):              # runs on a BACKGROUND thread: hand `path` to Dave's own player
        play_wav(path)
    def on_error(message):          # SILMA failed: fall back / stay silent / show a notification
        log(message)
    voice.synthesize(arabic_text, on_done=on_done, on_error=on_error)    # returns immediately

    voice.stop()                    # when Dave shuts down

Dave's main loop is never blocked: synthesize() returns at once. If the worker is not ready yet the
request simply waits for it. If SILMA crashes or hangs, on_error is called and the next request
restarts it (at most 3 restarts in 2 minutes, then it pauses for a minute so it can never spin).
If Dave uses Qt: callbacks run on a worker thread, so emit a signal from them instead of touching widgets.

SELF-TEST (from any Python, no Dave needed):
    python silma_client.py "مرحبا، أنا ديف"        (speaks it; add --no-play to only make the file)
----------------------------------------------------------------------------------------------
"""
import collections
import itertools
import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time

IS_WIN = os.name == "nt"
DEFAULT_SILMA_DIR = os.environ.get("SILMA_DIR") or (r"D:\work-work\silma-tts" if IS_WIN else os.path.expanduser("~/silma-tts"))
KEEP_FILES = 20                      # newest WAV files kept in the output folder


def venv_python(silma_dir):
    d = os.path.join(silma_dir, ".venv")
    return os.path.join(d, "Scripts", "python.exe") if IS_WIN else os.path.join(d, "bin", "python")


class Request:
    """One speech request. `done` is set when it finished (successfully or not)."""

    def __init__(self, rid, text):
        self.id = rid
        self.text = text
        self.path = None             # the WAV file, when it worked
        self.error = None            # a message, when it did not
        self.seconds = None          # length of the audio
        self.elapsed = None          # how long SILMA took
        self.done = threading.Event()
        self._on_done = None
        self._on_error = None

    @property
    def ok(self):
        return self.done.is_set() and self.error is None

    def wait(self, timeout=None):
        """Blocks until finished (for scripts and tests; Dave should use the callbacks). Returns the path or None."""
        self.done.wait(timeout)
        return self.path if self.ok else None


class SilmaVoice:
    def __init__(self, silma_dir=None, out_dir=None, request_timeout=180.0, startup_timeout=300.0, log_file=None,
                 low_cpu_priority=True):
        self.silma_dir = os.path.abspath(silma_dir or DEFAULT_SILMA_DIR)
        self.python = venv_python(self.silma_dir)
        self.worker = os.path.join(self.silma_dir, "silma_worker.py")
        self.out_dir = out_dir or os.path.join(tempfile.gettempdir(), "dave_silma")
        self.request_timeout = float(request_timeout)
        self.startup_timeout = float(startup_timeout)
        self.log_file = log_file or os.path.join(self.out_dir, "silma_worker.log")
        self.low_cpu_priority = bool(low_cpu_priority)   # SILMA is CPU-hungry: run it below normal priority so
                                                         # the rest of the program (animation!) stays smooth

        self._lock = threading.RLock()
        self._ids = itertools.count(1)
        self._pending = collections.OrderedDict()      # id -> Request, in the order they were sent
        self._proc = None
        self._ready = threading.Event()
        self._spawned_at = 0.0
        self._active_since = 0.0                       # when the oldest pending request started being worked on
        self._spawns = collections.deque()             # timestamps of recent starts
        self._cooldown_until = 0.0
        self._stderr_tail = ""
        self._stopping = False
        self._watchdog = None
        self._callbacks = queue.Queue()                # Dave's callbacks run on their own thread, never under our lock
        self._callback_thread = None

    # ------------------------------------------------------------------ public
    def available(self):
        """True when the SILMA environment and the worker script exist (so Dave can fall back if not)."""
        return os.path.isfile(self.python) and os.path.isfile(self.worker)

    def is_ready(self):
        return self._ready.is_set()

    def start(self):
        """Starts the worker in the background. Safe to call twice. Returns False (with no exception) if impossible."""
        with self._lock:
            self._stopping = False
            return self._ensure_started() is None

    def synthesize(self, text, on_done=None, on_error=None, overrides=None):
        """Asks for a WAV file of `text`. Returns a Request immediately; never raises, never blocks."""
        req = Request(next(self._ids), str(text))
        req._on_done, req._on_error = on_done, on_error
        if not req.text.strip():
            self._finish(req, error="empty text")
            return req
        with self._lock:
            problem = self._ensure_started()
            if problem:
                self._finish(req, error=problem)
                return req
            os.makedirs(self.out_dir, exist_ok=True)
            out = os.path.join(self.out_dir, f"silma_{os.getpid()}_{req.id}_{int(time.time())}.wav")
            message = {"id": req.id, "text": req.text, "out": out}
            if overrides:
                message["overrides"] = overrides
            if not self._pending:
                self._active_since = time.time()
            self._pending[req.id] = req
            try:
                self._proc.stdin.write((json.dumps(message) + "\n").encode("ascii"))
                self._proc.stdin.flush()
            except Exception as exc:
                self._pending.pop(req.id, None)
                self._kill()
                self._finish(req, error=f"could not talk to the SILMA worker: {exc}")
        return req

    def stop(self):
        """Shuts the worker down (call when Dave exits)."""
        with self._lock:
            self._stopping = True
            proc = self._proc
            self._proc = None
            self._ready.clear()
            self._fail_all("SILMA was stopped")
        if proc is not None:
            try:
                proc.stdin.write(b'{"quit": true}\n')
                proc.stdin.close()
            except Exception:
                pass
            try:
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    # ------------------------------------------------------------------ starting / stopping the process
    def _ensure_started(self):
        """None when the worker is running (or starting); otherwise the reason it cannot."""
        if not self.available():
            return f"SILMA is not installed here (looked for {self.python} and {self.worker})"
        if self._proc is not None and self._proc.poll() is None:
            return None
        now = time.time()
        if now < self._cooldown_until:
            return "SILMA keeps failing; paused for a moment"
        while self._spawns and now - self._spawns[0] > 120:
            self._spawns.popleft()
        if len(self._spawns) >= 3:
            self._cooldown_until = now + 60
            return "SILMA crashed 3 times in 2 minutes; paused for a minute"
        self._spawns.append(now)
        env = dict(os.environ)
        for name in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV"):     # Dave's own environment must not leak in
            env.pop(name, None)
        env.update(PYTHONUTF8="1", PYTHONIOENCODING="utf-8", PYTHONWARNINGS="ignore", TOKENIZERS_PARALLELISM="false")
        flags = subprocess.CREATE_NO_WINDOW if IS_WIN else 0
        extra = {}
        if self.low_cpu_priority:
            if IS_WIN:
                flags |= 0x00004000                         # BELOW_NORMAL_PRIORITY_CLASS
            else:
                extra["preexec_fn"] = lambda: os.nice(10)
        try:
            os.makedirs(self.out_dir, exist_ok=True)
            self._proc = subprocess.Popen([self.python, self.worker], cwd=self.silma_dir, env=env,
                                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                          creationflags=flags, **extra)
        except Exception as exc:
            self._proc = None
            return f"could not start SILMA: {exc}"
        self._ready.clear()
        self._spawned_at = time.time()
        self._active_since = self._spawned_at
        self._stderr_tail = ""
        proc = self._proc
        threading.Thread(target=self._read_stdout, args=(proc,), daemon=True, name="silma-out").start()
        threading.Thread(target=self._read_stderr, args=(proc,), daemon=True, name="silma-err").start()
        if self._watchdog is None or not self._watchdog.is_alive():
            self._watchdog = threading.Thread(target=self._watch, daemon=True, name="silma-watchdog")
            self._watchdog.start()
        return None

    def _kill(self):
        proc, self._proc = self._proc, None
        self._ready.clear()
        if proc is not None:
            try:
                proc.kill()
            except Exception:
                pass

    # ------------------------------------------------------------------ reader threads
    def _read_stdout(self, proc):
        try:
            for raw in proc.stdout:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("@@"):
                    continue                                    # noise from libraries
                try:
                    self._handle(json.loads(line[2:]))
                except ValueError:
                    pass
        except Exception:
            pass
        with self._lock:                                        # the pipe closed: the worker is gone
            if self._proc is proc:
                self._proc = None
                self._ready.clear()
                if not self._stopping:
                    tail = [ln for ln in self._stderr_tail.strip().splitlines() if ln.strip()]
                    self._fail_all("the SILMA worker stopped unexpectedly" + (f": {tail[-1][:200]}" if tail else ""))

    def _read_stderr(self, proc):
        """Keeps reading stderr no matter what: if nobody read it, a full pipe would freeze the worker."""
        try:
            log = open(self.log_file, "wb")
        except Exception:
            log = None
        try:
            for raw in proc.stderr:
                if log is not None:
                    try:
                        log.write(raw)
                        log.flush()
                    except Exception:
                        log = None
                self._stderr_tail = (self._stderr_tail + raw.decode("utf-8", "replace"))[-4000:]
        except Exception:
            pass
        finally:
            if log is not None:
                try:
                    log.close()
                except Exception:
                    pass

    def _handle(self, msg):
        if msg.get("fatal"):
            with self._lock:
                self._fail_all(f"SILMA could not start: {msg['fatal']}")
                self._kill()
            return
        if msg.get("ready"):
            self._ready.set()
            with self._lock:
                self._active_since = time.time()
            return
        with self._lock:
            req = self._pending.pop(msg.get("id"), None)
            self._active_since = time.time()
        if req is None:
            return                                              # an answer nobody waits for any more
        if msg.get("ok"):
            req.seconds, req.elapsed = msg.get("seconds"), msg.get("elapsed")
            self._finish(req, path=msg.get("path"))
            self._prune()
        else:
            self._finish(req, error=str(msg.get("error", "unknown error")))

    # ------------------------------------------------------------------ finishing, timeouts
    def _finish(self, req, path=None, error=None):
        req.path, req.error = path, error
        req.done.set()
        callback = req._on_done if error is None else req._on_error
        if callback is not None:
            self._callbacks.put((callback, path if error is None else error))
            if self._callback_thread is None or not self._callback_thread.is_alive():
                self._callback_thread = threading.Thread(target=self._run_callbacks, daemon=True, name="silma-callbacks")
                self._callback_thread.start()

    def _run_callbacks(self):
        while True:
            callback, argument = self._callbacks.get()
            try:
                callback(argument)
            except Exception:                                   # Dave's callback failing must never break the client
                pass

    def _fail_all(self, message):
        pending, self._pending = list(self._pending.values()), collections.OrderedDict()
        for req in pending:
            self._finish(req, error=message)

    def _watch(self):
        while not self._stopping:
            time.sleep(0.5)
            with self._lock:
                if self._proc is None or self._proc.poll() is not None:
                    continue
                now = time.time()
                if not self._ready.is_set():
                    if now - self._spawned_at > self.startup_timeout:
                        self._fail_all("SILMA did not finish loading in time")
                        self._kill()
                elif self._pending and now - self._active_since > self.request_timeout:
                    self._fail_all("SILMA took too long and was restarted")
                    self._kill()

    def _prune(self):
        try:
            files = sorted((os.path.join(self.out_dir, f) for f in os.listdir(self.out_dir) if f.endswith(".wav")),
                           key=os.path.getmtime, reverse=True)
            for old in files[KEEP_FILES:]:
                os.remove(old)
        except Exception:
            pass


# ----------------------------------------------------------------------------------------------
#  self-test: python silma_client.py "نص عربي"
# ----------------------------------------------------------------------------------------------
def _play(path):
    if IS_WIN:
        import winsound
        winsound.PlaySound(path, winsound.SND_FILENAME)
        return
    for cmd in (["paplay"], ["aplay", "-q"], ["afplay"]):
        if shutil.which(cmd[0]):
            subprocess.run(cmd + [path])
            return
    print("(no sound player found; open the file yourself)")


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="Speak one Arabic sentence through the SILMA worker.")
    ap.add_argument("text", nargs="?", default="مرحبا، أنا ديف")
    ap.add_argument("--dir", help=f"the SILMA folder (default {DEFAULT_SILMA_DIR})")
    ap.add_argument("--no-play", action="store_true")
    args = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    voice = SilmaVoice(args.dir)
    if not voice.available():
        print(f"SILMA not found: expected {voice.python} and {voice.worker}")
        return 1
    print("Starting SILMA in the background (the model loads once; the first start is the slow one)...")
    started = time.time()
    voice.start()
    req = voice.synthesize(args.text)
    path = req.wait(voice.startup_timeout + voice.request_timeout)
    voice.stop()
    if not path:
        print("FAILED:", req.error)
        return 1
    print(f"ok: {req.seconds} s of audio, SILMA took {req.elapsed} s, everything took {time.time() - started:.0f} s")
    print("file:", path)
    if not args.no_play:
        _play(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())