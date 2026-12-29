"""lightshub.py - the hub's helpers for the keyboard lights that live on its main loop (lights.py's thread
must not touch the desktop):

  - the Keyboard Lights window's connection: $XDG_RUNTIME_DIR/deskbond-lights.sock, one JSON object per
    line both ways, any number of windows. The hub alone writes to the keyboard; the window only asks.
  - which app is in front (its window class), for per-app looks, and the apps with windows open, to pick from;
  - the screen's colours for the "screen" effect: a few thin rows of the screen, about 8 times a second,
    only while the keyboard shows them (never stored, never sent anywhere but the keyboard);
  - the sound playing, for the music effects (pulse, spectrum): recorded at 16 kHz while one may show, heard by
    music.py, and only ever held in memory.

Loaded by extras.py with lights.py and island.py.
"""
import colorsys
import json
import os
import subprocess
import sys

import gi

gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib  # noqa: E402

import desktop  # noqa: E402
import island  # noqa: E402
import music  # noqa: E402

RUNTIME = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
SOCKET_PATH = os.path.join(RUNTIME, "deskbond-lights.sock")
HERE = os.path.dirname(os.path.abspath(__file__))
WINDOW = [sys.executable if os.path.basename(sys.executable).startswith("python3") else "/usr/bin/python3", "-I",
          os.path.join(HERE, "lights_window.py")]
WINDOW_CLASS = "local.deskbond.lights"  # our own window doesn't count as an app in front
MAX_CLIENTS = 8
REPORT_EVERY = 120  # ms, while a window is open: its keyboard moves with the real one
SWITCHES = ("lights", "lights_music", "lights_timer", "lights_memory", "lights_apps")
SCREEN_EVERY = 125  # ms between readings of the screen
ROWS = 16  # thin rows read across the screen
STEP = 8  # every 8th pixel of a row
SMOOTH = 0.5  # of each new reading taken (the rest is the last colour), so it glides
GLOW = 0.18  # the least brightness, so a dark scene still shows
SCREENSAVER = ("org.gnome.ScreenSaver", "/org/gnome/ScreenSaver", "org.gnome.ScreenSaver")
# The EXTRAS_* variable is only for tests: a recorder in place of parec.
AUDIO_COMMAND = json.loads(os.environ["EXTRAS_AUDIO_CMD"]) if os.environ.get("EXTRAS_AUDIO_CMD") else None


def thirds(row, channels, step=STEP):
    """The average colour of each third of one row of pixels (bytes), left to right."""
    width = len(row) // channels
    out = []
    for i in range(3):
        part = row[width * i // 3 * channels:width * (i + 1) // 3 * channels]
        stride = channels * step
        n = len(part[0::stride])
        out.append(tuple(sum(part[c::stride]) / n for c in range(3)) if n else (0, 0, 0))
    return out


def vivid(c):
    """A screen colour as the keyboard should show it: more saturated, and never quite dark."""
    h, s, v = colorsys.rgb_to_hsv(*(x / 255 for x in c))
    if s > 0.08:
        s = min(1.0, s * 1.5)
    v = max(v, GLOW)
    return tuple(255 * x for x in colorsys.hsv_to_rgb(h, s, v))


def zones_of(left, middle, right):
    """Screen thirds to the keyboard's zones (right, centre, left, WASD)."""
    return [right, middle, left, left]


def read_screen(rows=ROWS):
    """The screen's three thirds (rgb), from a few thin rows of it. Main thread only."""
    root = Gdk.get_default_root_window()
    width, height = root.get_width(), root.get_height()
    sums, count = [[0.0, 0.0, 0.0] for _ in range(3)], 0
    for i in range(rows):
        pixbuf = Gdk.pixbuf_get_from_window(root, 0, int((i + 0.5) * height / rows), width, 1)
        if pixbuf is None:
            continue
        data = pixbuf.get_pixels()[:width * pixbuf.get_n_channels()]
        for j, avg in enumerate(thirds(data, pixbuf.get_n_channels())):
            for c in range(3):
                sums[j][c] += avg[c]
        count += 1
    if not count:
        return None
    return [tuple(v / count for v in third) for third in sums]


class LightsHub:
    def __init__(self, hub, log, pipe_class, capture_class=None):
        self.hub, self.log, self.pipe_class = hub, log, pipe_class
        self.capture = None
        if capture_class is not None:
            self.capture = capture_class(self.on_audio, self.on_audio_problem, rate=music.RATE, chunk=music.CHUNK,
                                         name="Deskbond lights", command=AUDIO_COMMAND)
        self.analyser = music.Analyser()
        self.audio_problem = ""
        self.lights = hub.lights
        self.server = None
        self.clients = set()
        self.report_timer = self.screen_timer = None
        self.reports = 0
        self.problem = ""
        self.wnck = None
        self.windows = []  # [{"app", "name"}] of the apps with windows open
        self.screen = None  # the last colours read (thirds)
        self.locked = False
        self.locked_sub = None
        self.reader = read_screen  # the tests swap the screen
        self.screen_obj = None
        self.lights.on_change = self.sync

    def start(self):
        self.listen()
        self.follow_windows()
        conn = self.hub.desktop.session if self.hub.desktop is not None else None
        if conn is not None:
            self.locked_sub = desktop.subscribe(conn, SCREENSAVER, "ActiveChanged", self.on_locked)
        self.sync()

    # ---- the window's connection ----
    def listen(self):
        try:
            sock = island.open_socket(SOCKET_PATH, MAX_CLIENTS)
        except OSError as e:
            self.problem = f"The Keyboard Lights window can't connect: {e.strerror or e}"
            self.log(f"lights: {self.problem}")
            return
        watch = GLib.io_add_watch(sock.fileno(), GLib.PRIORITY_DEFAULT, GLib.IO_IN, self.on_connect)
        self.server = (sock, watch, os.stat(SOCKET_PATH).st_ino)

    def on_connect(self, _fd, _cond):
        try:
            conn, _addr = self.server[0].accept()
        except OSError:
            return True
        if len(self.clients) >= MAX_CLIENTS:
            conn.close()
            return True
        holder = {}
        client = island.Client(conn, self.pipe_class, lambda m: self.on_message(holder["c"], m), self.gone)
        holder["c"] = client
        self.clients.add(client)
        self.send_report(client)
        if self.report_timer is None:
            self.report_timer = GLib.timeout_add(REPORT_EVERY, self.tick)
        return True

    def gone(self, client):
        self.clients.discard(client)

    def tick(self):
        if not self.clients:
            self.report_timer = None
            return False
        self.reports += 1
        if self.reports % (2000 // REPORT_EVERY) == 1:
            self.lights.look_again()  # is the light (still) on? (Fn+F4)
        for client in list(self.clients):
            self.send_report(client)
        return True

    def report(self):
        return {"t": "lights", **self.lights.report_all(), "windows": self.windows,
                "switches": {k: self.hub.is_on(k) for k in SWITCHES}}

    def send_report(self, client):
        client.send(self.report())

    def on_message(self, client, message):
        do = message.get("do")
        lights = self.lights
        try:
            if do == "set":
                lights.set(message)
                self.changed()
                error = ""
            elif do == "switch":
                key, on = message.get("key"), message.get("on")
                if key not in SWITCHES or not isinstance(on, bool):
                    raise ValueError(key)
                error = "" if self.hub.set_switches({key: on}) else "Deskbond's switches file is damaged or can't be saved"
            elif do == "save":
                error = lights.save_look(message.get("name"))
            elif do == "use":
                error = lights.use_look(message.get("name"))
                self.changed()
            elif do == "rename":
                error = lights.rename_look(message.get("name"), message.get("to"))
            elif do == "delete":
                error = lights.delete_look(message.get("name"))
            elif do == "rule":
                look = message.get("look")
                error = lights.set_rule(message.get("app"), look if isinstance(look, str) else None)
            else:
                self.log(f"lights window: unknown request {str(do)[:40]!r}")
                return
        except (KeyError, TypeError, ValueError) as e:
            self.log(f"lights window: bad {str(do)[:40]} request ({type(e).__name__})")
            return
        if error:
            client.send({"t": "error", "text": error})
        self.sync()
        for c in list(self.clients):
            self.send_report(c)

    def changed(self):
        self.hub.apply_look()  # desktop colours may follow the keyboard's
        self.hub.status_soon()
        self.hub.island.lights_changed()

    # ---- the app in front ----
    def follow_windows(self):
        display = Gdk.Display.get_default()
        if display is None or "X11" not in type(display).__name__:  # libwnck aborts the process anywhere else
            self.log("lights: per-app looks need the X11 desktop")
            return
        try:
            gi.require_version("Wnck", "3.0")
            from gi.repository import Wnck  # noqa: PLC0415 - X11 only, and only the hub needs it
            screen = Wnck.Screen.get_default()
        except (ImportError, ValueError) as e:
            self.log(f"lights: per-app looks can't see which app is in front: {e}")
            return
        if screen is None:
            return
        self.wnck = Wnck
        screen.force_update()
        for signal in ("active-window-changed", "window-opened", "window-closed"):
            screen.connect(signal, lambda *_: self.windows_changed())
        self.screen_obj = screen
        self.windows_changed()

    @staticmethod
    def app_of(window):
        return (window.get_class_group_name() or window.get_class_instance_name() or "").lower() or None

    def windows_changed(self):
        screen, Wnck = self.screen_obj, self.wnck
        seen = {}
        for w in screen.get_windows():
            app = self.app_of(w)
            if app and app != WINDOW_CLASS and w.get_window_type() == Wnck.WindowType.NORMAL and app not in seen:
                application = w.get_application()
                seen[app] = (application.get_name() if application else "") or w.get_name() or app
        self.windows = [{"app": a, "name": n[:80]} for a, n in sorted(seen.items(), key=lambda kv: kv[1].lower())]
        active = screen.get_active_window()
        front = self.app_of(active) if active is not None else None
        if front == WINDOW_CLASS:
            return  # choosing in the window keeps the look of the app before it
        if front != self.lights.front:
            self.lights.poke(front=front)
            self.sync()
            self.hub.status_soon()

    # ---- the screen's colours ----
    def on_locked(self, _conn, _sender, _path, _iface, _signal, params):
        self.locked = bool(params.unpack()[0])
        self.sync()

    def sync(self):
        """Read the screen, and listen to the sound, while the keyboard may show them (each reading first
        checks that it does)."""
        self.sync_audio()
        want = not self.locked and self.lights.screen_possible()
        if want and self.screen_timer is None:
            self.screen = None
            self.screen_timer = GLib.timeout_add(SCREEN_EVERY, self.read)
            self.read()
        elif not want and self.screen_timer is not None:
            GLib.source_remove(self.screen_timer)
            self.screen_timer = None
        return False

    def read(self):
        if self.screen_timer is None:
            return False
        if not self.lights.needs_screen():  # a song, a timer, another app's look or Fn+F4 has it now
            self.screen = None  # from the screen as it is when it comes back
            return True
        try:
            now = self.reader()
        except GLib.Error as e:
            self.log(f"lights: the screen can't be read: {e.message}")
            now = None
        if now:
            now = [vivid(c) for c in now]
            self.screen = now if self.screen is None else [
                tuple(a + (b - a) * SMOOTH for a, b in zip(old, new)) for old, new in zip(self.screen, now)]
            self.lights.poke(screen=zones_of(*self.screen))
        return True

    # ---- the sound, for the music effects ----
    def sync_audio(self):
        if self.capture is None:
            return
        want = not self.locked and self.lights.audio_possible()
        if want and not self.capture.running:
            self.analyser = music.Analyser()
            self.capture.start()
        elif not want and self.capture.running:
            self.capture.stop()
            self.lights.poke(audio=None)

    def on_audio(self, data):
        if not self.lights.needs_audio():  # a timer, full memory or Fn+F4 has the keyboard now
            return
        self.lights.poke(audio=self.analyser.feed(data))

    def on_audio_problem(self, text):
        if text != self.audio_problem:
            self.audio_problem = text
            if text:
                self.log(f"lights: the music effects can't hear the sound: {text}")

    # ---- opening the window ----
    def open_window(self, done=None):
        try:
            subprocess.Popen(WINDOW, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,  # its warnings join ours
                             start_new_session=True)
        except OSError as e:
            self.log(f"lights: couldn't open the window: {e.strerror or e}")
            if done:
                done(False, e.strerror or str(e))
            return
        if done:
            done(True, "")

    def status(self):
        return self.problem

    def stop(self):
        for client in list(self.clients):
            client.close()
        self.clients.clear()
        for timer in (self.report_timer, self.screen_timer):
            if timer is not None:
                GLib.source_remove(timer)
        self.report_timer = self.screen_timer = None
        if self.capture is not None:
            self.capture.stop()
        if self.locked_sub is not None and self.hub.desktop is not None and self.hub.desktop.session is not None:
            self.hub.desktop.session.signal_unsubscribe(self.locked_sub)
        if self.server is not None:
            sock, watch, ino = self.server
            self.server = None
            GLib.source_remove(watch)
            sock.close()
            try:
                if os.stat(SOCKET_PATH).st_ino == ino:
                    os.unlink(SOCKET_PATH)
            except OSError:
                pass
