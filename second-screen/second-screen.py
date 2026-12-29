#!/usr/bin/python3
"""second-screen - show one laptop's screen on the other, in a window or as an extra monitor.

On the laptop that can reach the other one over SSH (the main laptop):
  second-screen view                    the other laptop's screen in a window here
  second-screen show                    this screen in a window on the other laptop
  second-screen extend [on|off|toggle]  the other laptop becomes an extra monitor, left of this one
On the other laptop (the other laptop) the same commands ask the main laptop, through clipsync, to start them:
  view   -> the main laptop's screen in a window here
  show   -> this screen in a window on the main laptop
  extend -> become the main laptop's extra monitor (again to stop)

Mouse and keyboard work inside a screen window: they control the laptop it shows. Press
Ctrl+Alt+Q in a screen window (or the extra monitor) to close it.

The extra monitor is a virtual display from the kernel's vkms module, which needs your
password once after each restart. While it is on, Deskflow is paused (the other laptop's
screen is busy showing this one) and starts again afterwards.

Internal, one end of a stream (the other end runs over SSH):
  second-screen send --codec h264|vp8 [--region X,Y,W,H] [--fps N]   screen -> stdout, input <- stdin
  second-screen recv --codec h264|vp8 [--title T] [--fullscreen]      stdin -> window, input -> stdout
"""
import ctypes
import fcntl
import json
import os
import re
import shlex
import signal
import socket
import subprocess
import sys
import threading
import time

import gi

gi.require_version("Gst", "1.0")
from gi.repository import Gio, GLib, Gst  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hub"))
import config  # noqa: E402

REMOTE = ".local/share/deskbond/second-screen/run.sh"
RUN_DIR = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}", "second-screen")
EXTEND_FLAG = os.path.join(RUN_DIR, "extended")  # clipsync pauses its drag handoff while this exists
CLIPSYNC_SOCKET = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}", "clipsync.sock")
DESKFLOW = ["/usr/bin/flatpak", "run", "--branch=stable", "--arch=x86_64", "--command=deskflow",
            "org.deskflow.deskflow"]
QUIT_KEYVAL = 0x71  # q, with Ctrl+Alt

ROLE = sys.argv[1] if len(sys.argv) > 1 else "?"


def log(msg):
    # Started over SSH, stderr goes back over that session. Once it is gone, writing to it fails,
    # and that must never keep a sender running or a fullscreen window up.
    try:
        print(f"second-screen[{ROLE}]: {msg}", file=sys.stderr, flush=True)
    except (OSError, ValueError):
        try:
            sys.stderr = open(os.devnull, "w")
        except OSError:
            pass


def quit_when_orphaned(quit):
    """send/recv run over SSH: stop when that session goes away, even if a pipe stays open."""
    parent = os.getppid()

    def check():
        if os.getppid() != parent:
            log("the SSH session is gone")
            quit()
            return False
        return True

    GLib.timeout_add_seconds(3, check)


def load_config():
    cfg = config.load()
    return cfg | {"ssh": config.ssh(cfg, alive=5), "remote": REMOTE}


def notify(summary, body="", icon="video-display"):
    log(f"notification: {summary} {body}")
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        bus.call_sync("org.freedesktop.Notifications", "/org/freedesktop/Notifications",
                      "org.freedesktop.Notifications", "Notify",
                      GLib.Variant("(susssasa{sv}i)", ("Second screen", 0, icon, summary, body, [], {}, -1)),
                      GLib.VariantType("(u)"), Gio.DBusCallFlags.NONE, 2000, None)
    except GLib.Error as e:
        log(f"could not show a notification: {e.message}")


# ---------------------------------------------------------------------------- the stream

CODECS = {
    # Y444 keeps coloured text sharp; the main laptop has plenty of CPU for x264.
    "h264": {
        "encode": ("videoconvert n-threads=4 ! video/x-raw,format=Y444 ! "
                   "x264enc tune=zerolatency speed-preset=veryfast bitrate={kbps} vbv-buf-capacity=200 "
                   "key-int-max=300 threads=6 ! video/x-h264,profile=high-4:4:4 ! "
                   "rtph264pay config-interval=-1 pt=96 mtu=60000"),
        "decode": "rtph264depay ! avdec_h264 thread-type=slice max-threads=4",  # frame threads add delay
        "name": "H264", "kbps": 16000,
    },
    # The other laptop has no H.264 encoder; VP8 in real-time mode is the lightest good one it has.
    "vp8": {
        "encode": ("videoconvert n-threads=4 ! video/x-raw,format=I420 ! "
                   "vp8enc deadline=1 cpu-used=8 threads=4 end-usage=cbr target-bitrate={bps} "
                   "keyframe-max-dist=300 lag-in-frames=0 static-threshold=100 ! rtpvp8pay pt=96 mtu=60000"),
        "decode": "rtpvp8depay ! vp8dec threads=4",
        "name": "VP8", "kbps": 12000,
    },
}


def stream_caps(codec):
    return f"application/x-rtp-stream,media=video,clock-rate=90000,encoding-name={CODECS[codec]['name']},payload=96"


class XInput:
    """Replays the viewer's mouse and keyboard on this X display with XTest."""

    def __init__(self, region):
        x = ctypes.CDLL("libX11.so.6")
        t = ctypes.CDLL("libXtst.so.6")
        vp, ul, ui, i = ctypes.c_void_p, ctypes.c_ulong, ctypes.c_uint, ctypes.c_int
        x.XOpenDisplay.argtypes, x.XOpenDisplay.restype = [ctypes.c_char_p], vp
        x.XFlush.argtypes = [vp]
        t.XTestFakeMotionEvent.argtypes = [vp, i, i, i, ul]
        t.XTestFakeButtonEvent.argtypes = [vp, ui, i, ul]
        t.XTestFakeKeyEvent.argtypes = [vp, ui, i, ul]
        self.x, self.t = x, t
        self.dpy = x.XOpenDisplay(None)
        if not self.dpy:
            raise OSError("cannot open the X display")
        self.ox, self.oy, self.w, self.h = region
        self.keys, self.buttons = set(), set()

    def handle(self, ev):
        kind = ev.get("t")
        if kind == "m":
            x = min(max(int(ev["x"]), 0), self.w - 1)
            y = min(max(int(ev["y"]), 0), self.h - 1)
            self.t.XTestFakeMotionEvent(self.dpy, -1, self.ox + x, self.oy + y, 0)
        elif kind == "b":
            b, down = int(ev["b"]), bool(ev["d"])
            if not 1 <= b <= 9 or (down == (b in self.buttons) and b not in (4, 5, 6, 7)):
                return
            self.t.XTestFakeButtonEvent(self.dpy, b, down, 0)
            (self.buttons.add if down else self.buttons.discard)(b)
        elif kind == "k":
            c, down = int(ev["c"]), bool(ev["d"])
            if not 8 <= c <= 255 or down == (c in self.keys):
                return  # held keys repeat by themselves here
            self.t.XTestFakeKeyEvent(self.dpy, c, down, 0)
            (self.keys.add if down else self.keys.discard)(c)
        elif kind == "r":
            self.release_all()
            return
        self.x.XFlush(self.dpy)

    def release_all(self):
        for c in list(self.keys):
            self.t.XTestFakeKeyEvent(self.dpy, c, False, 0)
        for b in list(self.buttons):
            self.t.XTestFakeButtonEvent(self.dpy, b, False, 0)
        self.keys.clear()
        self.buttons.clear()
        self.x.XFlush(self.dpy)


class Sender:
    """Capture a region of this screen into the stream on out_fd; replay input read from in_fd."""

    def __init__(self, codec, region, fps, in_fd, out_fd, loop):
        self.loop, self.in_fd = loop, in_fd
        self.input = XInput(region)
        x, y, w, h = region
        c = CODECS[codec]
        encode = c["encode"].format(kbps=c["kbps"], bps=c["kbps"] * 1000)
        desc = (f"ximagesrc use-damage=false show-pointer=true startx={x} starty={y} "
                f"endx={x + w - 1} endy={y + h - 1} ! video/x-raw,framerate={fps}/1 ! "
                f"queue max-size-buffers=1 max-size-bytes=0 max-size-time=0 leaky=downstream ! "
                f"{encode} ! rtpstreampay ! fdsink fd={out_fd} sync=false")
        log(f"sending {w}x{h}+{x}+{y} at {fps} fps as {codec}")
        self.pipeline = Gst.parse_launch(desc)
        bus = self.pipeline.get_bus()
        bus.add_signal_watch()
        bus.connect("message::error", self.on_error)
        bus.connect("message::eos", lambda *_: self.stop("the stream ended"))
        threading.Thread(target=self.read_input, daemon=True).start()
        self.pipeline.set_state(Gst.State.PLAYING)

    def on_error(self, _bus, msg):
        err, _dbg = msg.parse_error()
        self.stop(f"stream error: {err.message}")

    def read_input(self):
        with os.fdopen(self.in_fd, "rb", buffering=0, closefd=False) as f:
            buf = b""
            while True:
                try:
                    chunk = f.read(65536)
                except OSError:
                    chunk = b""
                if not chunk:
                    break
                buf += chunk
                *lines, buf = buf.split(b"\n")
                for line in lines:
                    try:
                        self.input.handle(json.loads(line))
                    except (ValueError, KeyError, TypeError):
                        pass
        self.input.release_all()
        GLib.idle_add(self.stop, "the viewer closed")

    def stop(self, why):
        try:
            log(why)
            self.input.release_all()
            self.pipeline.set_state(Gst.State.NULL)
        finally:
            self.loop.quit()
        return False


def dot_cursor(display, blank=False):
    from gi.repository import Gdk, GdkPixbuf
    if blank:
        return Gdk.Cursor.new_from_name(display, "none")
    size = 6
    data = bytearray()
    for yy in range(size):
        for xx in range(size):
            d = ((xx - 2.5) ** 2 + (yy - 2.5) ** 2) ** 0.5
            data += bytes((255, 255, 255, 255)) if 1.6 < d <= 2.6 else (
                bytes((20, 20, 20, 255)) if d <= 1.6 else bytes(4))
    pix = GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(bytes(data)), GdkPixbuf.Colorspace.RGB, True, 8,
                                          size, size, size * 4)
    return Gdk.Cursor.new_from_pixbuf(display, pix, 3, 3)


class Receiver:
    """Show the stream from in_fd in a window; send mouse and keyboard input there to out_fd."""

    def __init__(self, codec, in_fd, out_fd, title, fullscreen, on_close):
        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")
        from gi.repository import Gdk, Gtk
        self.Gdk, self.Gtk = Gdk, Gtk
        self.out_fd, self.on_close = out_fd, on_close
        self.fullscreen = fullscreen
        self.video = None  # (width, height) once the first frame is in
        self.scroll = [0.0, 0.0]
        self.closed = False
        self.keys = set()

        sink, widget = self.make_sink()
        desc = (f"fdsrc fd={in_fd} blocksize=65536 ! {stream_caps(codec)} ! rtpstreamdepay ! "
                f"{CODECS[codec]['decode']} ! videoconvert name=last")
        self.pipeline = Gst.parse_launch(desc)
        self.pipeline.add(sink)
        self.pipeline.get_by_name("last").link(sink)
        self.sink = sink
        pad = self.pipeline.get_by_name("last").get_static_pad("src")
        pad.add_probe(Gst.PadProbeType.BUFFER, self.on_first_frame)
        bus = self.pipeline.get_bus()
        bus.add_signal_watch()
        bus.connect("message::error", self.on_error)
        bus.connect("message::eos", lambda *_: self.close("the stream ended"))

        win = Gtk.Window(title=title)
        win.set_icon_name("video-display")
        overlay = Gtk.Overlay()
        box = Gtk.EventBox()
        box.set_visible_window(True)
        box.add(widget)
        css = Gtk.CssProvider()
        css.load_from_data(b"eventbox, window { background-color: black; } "
                           b".status { color: #ddd; background-color: rgba(30,30,30,0.85); "
                           b"padding: 10px 16px; border-radius: 8px; font-size: 14px; }")
        Gtk.StyleContext.add_provider_for_screen(win.get_screen(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        overlay.add(box)
        self.status = Gtk.Label(label=f"Connecting to {title.split(' — ')[0]}…")
        self.status.get_style_context().add_class("status")
        self.status.set_halign(Gtk.Align.CENTER)
        self.status.set_valign(Gtk.Align.CENTER)
        overlay.add_overlay(self.status)
        win.add(overlay)
        box.add_events(Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.BUTTON_PRESS_MASK |
                       Gdk.EventMask.BUTTON_RELEASE_MASK | Gdk.EventMask.SCROLL_MASK)
        box.connect("motion-notify-event", self.on_motion)
        box.connect("button-press-event", self.on_button, True)
        box.connect("button-release-event", self.on_button, False)
        box.connect("scroll-event", self.on_scroll)
        box.connect("realize", lambda w: w.get_window().set_cursor(
            dot_cursor(w.get_display(), blank=fullscreen)))
        win.connect("key-press-event", self.on_key, True)
        win.connect("key-release-event", self.on_key, False)
        win.connect("focus-out-event", lambda *_: self.release_all() or False)
        win.connect("delete-event", lambda *_: self.close("the window was closed") or True)
        self.box, self.win = box, win
        mon = win.get_screen().get_display().get_primary_monitor() or \
            win.get_screen().get_display().get_monitor(0)
        area = mon.get_workarea()
        if fullscreen:
            win.move(area.x, area.y)
            win.fullscreen()
            GLib.timeout_add(400, self.hint)
            self.keep_awake()
        else:
            w = int(area.width * 0.7)
            win.set_default_size(w, w * 9 // 16)
        win.show_all()
        win.present()
        self.pipeline.set_state(Gst.State.PLAYING)

    @staticmethod
    def keep_awake():
        """Stop the screen from blanking or locking while it is used as a monitor (until we exit)."""
        try:
            bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            bus.call_sync("org.gnome.SessionManager", "/org/gnome/SessionManager", "org.gnome.SessionManager",
                          "Inhibit", GLib.Variant("(susu)", ("second-screen", 0, "Used as an extra monitor", 8)),
                          GLib.VariantType("(u)"), Gio.DBusCallFlags.NONE, 3000, None)
        except GLib.Error as e:
            log(f"could not keep the screen awake: {e.message}")

    def make_sink(self):
        # GL scaling keeps a big window smooth; plain gtksink is the fallback.
        gl = Gst.ElementFactory.make("gtkglsink", None)
        if gl is not None:
            binsink = Gst.ElementFactory.make("glsinkbin", None)
            if binsink is not None:
                binsink.set_property("sink", gl)
                binsink.set_property("sync", False)
                return binsink, gl.get_property("widget")
        sink = Gst.ElementFactory.make("gtksink", None)
        sink.set_property("sync", False)
        return sink, sink.get_property("widget")

    def hint(self):
        if self.video is not None and not self.closed:
            self.status.set_text("Ctrl+Alt+Q closes this screen")
            self.status.show()
            GLib.timeout_add(3500, lambda: self.status.hide() or False)
            return False
        return not self.closed

    def on_first_frame(self, pad, _info):
        caps = pad.get_current_caps()
        if caps is not None:
            s = caps.get_structure(0)
            ok_w, w = s.get_int("width")
            ok_h, h = s.get_int("height")
            if ok_w and ok_h:
                GLib.idle_add(self.got_video, w, h)
                return Gst.PadProbeReturn.REMOVE
        return Gst.PadProbeReturn.OK

    def got_video(self, w, h):
        if self.video is None:
            self.status.hide()
        self.video = (w, h)
        return False

    def on_error(self, _bus, msg):
        err, _dbg = msg.parse_error()
        self.close(f"stream error: {err.message}")

    # ---- input -> the other laptop ----
    def send(self, ev):
        if self.closed:
            return
        try:
            os.write(self.out_fd, json.dumps(ev, separators=(",", ":")).encode() + b"\n")
        except OSError:
            self.close("the other laptop went away")

    def to_video(self, x, y):
        if self.video is None:
            return None
        vw, vh = self.video
        alloc = self.box.get_allocation()
        scale = min(alloc.width / vw, alloc.height / vh)
        ox, oy = (alloc.width - vw * scale) / 2, (alloc.height - vh * scale) / 2
        return int((x - ox) / scale), int((y - oy) / scale)

    def on_motion(self, _w, event):
        pos = self.to_video(event.x, event.y)
        if pos:
            self.send({"t": "m", "x": pos[0], "y": pos[1]})
        return True

    def on_button(self, _w, event, down):
        if event.type not in (self.Gdk.EventType.BUTTON_PRESS, self.Gdk.EventType.BUTTON_RELEASE):
            return True  # double/triple-click events: the plain presses already went over
        pos = self.to_video(event.x, event.y)
        if pos:
            self.send({"t": "m", "x": pos[0], "y": pos[1]})
            self.send({"t": "b", "b": event.button, "d": down})
        return True

    def on_scroll(self, _w, event):
        d = self.Gdk.ScrollDirection
        button = {d.UP: 4, d.DOWN: 5, d.LEFT: 6, d.RIGHT: 7}.get(event.direction)
        if button is None:  # smooth scrolling: one wheel click per unit
            ok, dx, dy = event.get_scroll_deltas()
            self.scroll[0] += dx
            self.scroll[1] += dy
            for axis, (neg, pos) in ((1, (4, 5)), (0, (6, 7))):
                while abs(self.scroll[axis]) >= 1.0:
                    step = 1 if self.scroll[axis] > 0 else -1
                    self.scroll[axis] -= step
                    self.click(pos if step > 0 else neg)
            return True
        self.click(button)
        return True

    def click(self, button):
        self.send({"t": "b", "b": button, "d": True})
        self.send({"t": "b", "b": button, "d": False})

    def on_key(self, _w, event, down):
        state = event.state & (self.Gdk.ModifierType.CONTROL_MASK | self.Gdk.ModifierType.MOD1_MASK)
        if down and event.keyval in (QUIT_KEYVAL, QUIT_KEYVAL - 32) and \
                state == (self.Gdk.ModifierType.CONTROL_MASK | self.Gdk.ModifierType.MOD1_MASK):
            self.close("closed with Ctrl+Alt+Q")
            return True
        code = event.hardware_keycode
        if down:
            self.keys.add(code)
        elif code not in self.keys:
            return True  # its press happened before this window had the keyboard
        else:
            self.keys.discard(code)
        self.send({"t": "k", "c": code, "d": down})
        return True

    def release_all(self):
        self.keys.clear()
        self.send({"t": "r"})

    def close(self, why):
        if self.closed:
            return False
        self.closed = True
        try:
            log(why)
            self.release_all()
            self.pipeline.set_state(Gst.State.NULL)
            self.win.destroy()
        finally:
            self.on_close()
        return False


# ---------------------------------------------------------------------------- the extra monitor

class VirtualMonitor:
    """A vkms virtual display, added to this X screen and placed left of everything else."""

    WIDTH, HEIGHT = 1920, 1080

    def __init__(self):
        self.provider = None
        self.connector = None

    @staticmethod
    def providers():
        out = subprocess.run(["xrandr", "--listproviders"], capture_output=True, text=True).stdout
        found = []
        for line in out.splitlines():
            m = re.match(r"Provider (\d+): id: (0x[0-9a-f]+) cap: (0x[0-9a-f]+).*associated providers: (\d+) "
                         r"name:(.*)$", line.strip())
            if m:
                found.append({"index": int(m[1]), "id": m[2], "cap": int(m[3], 16), "assoc": int(m[4]),
                              "name": m[5]})
        return found

    def find_vkms(self):
        # vkms shows up as a second "modesetting" provider that can only be a display sink.
        provs = self.providers()
        primary = provs[0] if provs else None
        for p in provs[1:]:
            if p["name"].startswith("modesetting") and p["cap"] & 0x2:
                return primary, p
        return primary, None

    def add(self):
        if not os.path.exists("/sys/module/vkms"):
            log("loading the vkms module (asks for the password)")
            r = subprocess.run(["pkexec", "/usr/sbin/modprobe", "vkms"])
            if r.returncode != 0:
                raise RuntimeError("the virtual display needs your password (it was not given)")
        deadline = time.monotonic() + 8
        while True:
            primary, vk = self.find_vkms()
            if vk is not None:
                break
            if time.monotonic() > deadline:
                raise RuntimeError("the X server did not pick up the virtual display")
            time.sleep(0.25)
        self.provider = vk
        if vk["assoc"] == 0:
            subprocess.run(["xrandr", "--setprovideroutputsource", vk["id"], primary["id"]], check=True)
        deadline = time.monotonic() + 8
        while True:
            state = display_state()
            names = [m[0][0] for m in state[1]]
            virtual = [n for n in names if n.lower().startswith("virtual")]
            if virtual:
                self.connector = virtual[0]
                break
            if time.monotonic() > deadline:
                raise RuntimeError(f"the virtual display did not appear (outputs: {', '.join(names)})")
            time.sleep(0.25)
        log(f"virtual display {self.connector} is up")
        return self.place()

    def place(self):
        """Put the virtual monitor at 1920x1080 left of the others. Returns its X,Y,W,H."""
        for attempt in range(10):
            serial, monitors, logical, _props = display_state()
            modes = {}
            for (spec, mlist, _p) in monitors:
                modes[spec[0]] = mlist
            vmodes = modes.get(self.connector) or []
            pick = [m for m in vmodes if m[1] == self.WIDTH and m[2] == self.HEIGHT]
            if not pick:
                raise RuntimeError(f"the virtual display offers no {self.WIDTH}x{self.HEIGHT} mode")
            vmode = min(pick, key=lambda m: abs(m[3] - 60))[0]
            configs = []
            for (x, y, scale, transform, primary, mons, _p) in logical:
                specs = [m for m in mons if m[0] != self.connector]
                if not specs:
                    continue
                entries = []
                for spec in specs:
                    current = next((m[0] for m in modes.get(spec[0], []) if m[6].get("is-current")), None)
                    if current is None:
                        current = next(m[0] for m in modes[spec[0]] if m[6].get("is-preferred"))
                    entries.append((spec[0], current, {}))
                configs.append([x, y, scale, transform, primary, entries])
            min_x = min(c[0] for c in configs)
            min_y = min(c[1] for c in configs)
            for c in configs:
                c[0] += self.WIDTH - min_x
                c[1] -= min_y
            configs.append([0, 0, 1.0, 0, False, [(self.connector, vmode, {})]])
            variant = GLib.Variant("(uua(iiduba(ssa{sv}))a{sv})",
                                   (serial, 1, [tuple(c) for c in configs], {}))
            try:
                display_call("ApplyMonitorsConfig", variant)
                break
            except GLib.Error as e:
                if "serial" in e.message.lower() and attempt < 9:
                    time.sleep(0.3)  # the layout changed under us (the new monitor settling); retry
                    continue
                raise RuntimeError(f"could not place the virtual display: {e.message}")
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            _serial, _monitors, logical, _props = display_state()
            for (x, y, scale, _t, _p, mons, _lp) in logical:
                if any(m[0] == self.connector for m in mons):
                    w, h = int(self.WIDTH / scale), int(self.HEIGHT / scale)
                    time.sleep(0.3)  # let the X screen settle at its new size
                    return (x, y, w, h)
            time.sleep(0.2)
        raise RuntimeError("the virtual display was not switched on")

    def remove(self):
        if self.provider is None:
            _primary, self.provider = self.find_vkms()
        if self.provider is not None:
            subprocess.run(["xrandr", "--setprovideroutputsource", self.provider["id"], "0x0"])
            log("virtual display removed")


def display_call(method, args=None):
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    return bus.call_sync("org.gnome.Mutter.DisplayConfig", "/org/gnome/Mutter/DisplayConfig",
                         "org.gnome.Mutter.DisplayConfig", method, args, None,
                         Gio.DBusCallFlags.NONE, 10000, None)


def display_state():
    return display_call("GetCurrentState").unpack()


def deskflow_pids(names=("deskflow", "deskflow-core")):
    pids = []
    for entry in os.scandir("/proc"):
        if not entry.name.isdigit():
            continue
        try:
            with open(f"/proc/{entry.name}/comm") as f:
                comm = f.read().strip()
        except OSError:
            continue
        if comm in names and int(entry.name) != os.getpid():
            pids.append(int(entry.name))
    return pids


def stop_deskflow():
    """Stop Deskflow; True if it was running."""
    if not deskflow_pids(("deskflow",)):
        return False
    for pid in deskflow_pids():
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    deadline = time.monotonic() + 6
    while deskflow_pids() and time.monotonic() < deadline:
        time.sleep(0.2)
    for pid in deskflow_pids():
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    log("Deskflow paused")
    return True


def start_deskflow():
    if deskflow_pids(("deskflow",)):
        return
    subprocess.Popen(DESKFLOW, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)
    log("Deskflow started again")


# ---------------------------------------------------------------------------- running a session

def lock(name):
    """Hold RUN_DIR/name.lock for this process; None if another process holds it."""
    os.makedirs(RUN_DIR, exist_ok=True)
    f = open(os.path.join(RUN_DIR, f"{name}.lock"), "a+")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        f.seek(0)
        return None, f.read().strip()
    f.seek(0)
    f.truncate()
    f.write(str(os.getpid()))
    f.flush()
    return f, None


def holder(name):
    f, pid = lock(name)
    if f is not None:
        f.close()
        return None
    return int(pid) if pid and pid.isdigit() else None


def remote(cfg, *args):
    """The SSH command running second-screen with args on the other laptop (cfg["remote"] is a
    trusted command prefix from the config file; the arguments are quoted)."""
    return cfg["ssh"] + [" ".join([cfg["remote"]] + [shlex.quote(a) for a in args])]


def primary_region():
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk
    Gdk.init([])
    display = Gdk.Display.get_default()
    mon = display.get_primary_monitor() or display.get_monitor(0)
    g = mon.get_geometry()
    return g.x, g.y, g.width, g.height


def run_view(cfg):
    """The other laptop's screen in a window here."""
    held, pid = lock("view")
    if held is None:
        notify(f"{cfg['peer']} screen is already open")
        return 0
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk
    Gst.init(None)
    ssh = subprocess.Popen(remote(cfg, "send", "--codec", cfg.get("peer_codec", "vp8"),
                                  "--fps", str(cfg.get("peer_fps", 24))),
                           stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    Receiver(cfg.get("peer_codec", "vp8"), ssh.stdout.fileno(), ssh.stdin.fileno(),
             f"{cfg['peer']} — screen", False, Gtk.main_quit)
    for sig in (signal.SIGTERM, signal.SIGINT):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, Gtk.main_quit)
    Gtk.main()
    return finish(ssh, cfg)


def finish(ssh, cfg):
    for stream in (ssh.stdin, ssh.stdout):
        try:
            stream.close()
        except OSError:
            pass
    try:
        ssh.wait(3)
    except subprocess.TimeoutExpired:
        ssh.terminate()
        ssh.wait(3)
    if ssh.returncode == 255:
        notify(f"Couldn't reach {cfg['peer']}", "Check that it is on and on the same Wi-Fi.", "dialog-warning")
        return 1
    return 0


def run_show(cfg):
    """This screen in a window on the other laptop."""
    held, _pid = lock("show")
    if held is None:
        notify(f"This screen is already open on {cfg['peer']}")
        return 0
    region = primary_region()
    Gst.init(None)
    loop = GLib.MainLoop()
    ssh = subprocess.Popen(remote(cfg, "recv", "--codec", "h264", "--title", f"{cfg['here']} — screen"),
                           stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    Sender("h264", region, int(cfg.get("show_fps", 30)), ssh.stdout.fileno(), ssh.stdin.fileno(), loop)
    for sig in (signal.SIGTERM, signal.SIGINT):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, lambda: loop.quit() or False)
    loop.run()
    return finish(ssh, cfg)


def run_extend(cfg, action):
    pid = holder("extend")
    if pid is not None:
        if action in ("off", "toggle"):
            os.kill(pid, signal.SIGTERM)
            log("asked the running extra monitor to stop")
        return 0
    if action == "off":
        tidy_up()
        return 0
    held, _ = lock("extend")
    if held is None:
        return 0
    Gst.init(None)
    vm = VirtualMonitor()
    resumed = []
    ssh = None
    try:
        region = vm.add()
        if stop_deskflow():
            resumed.append(True)
        with open(EXTEND_FLAG, "w") as f:
            f.write(",".join(map(str, region)))
        loop = GLib.MainLoop()
        ssh = subprocess.Popen(remote(cfg, "recv", "--codec", "h264", "--fullscreen",
                                      "--title", f"{cfg['here']} — extra monitor"),
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        Sender("h264", region, int(cfg.get("extend_fps", 30)), ssh.stdout.fileno(), ssh.stdin.fileno(), loop)
        for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, lambda: loop.quit() or False)
        notify(f"{cfg['peer']} is now an extra monitor",
               f"It sits left of this screen. Deskflow is paused until it stops. "
               f"Stop it with “Extend to {cfg['peer']}” again, or Ctrl+Alt+Q on {cfg['peer']}.")
        loop.run()
        return finish(ssh, cfg)
    except (RuntimeError, OSError, subprocess.CalledProcessError, GLib.Error) as e:
        log(f"extend failed: {e}")
        notify("Couldn't turn on the extra monitor", str(e), "dialog-warning")
        return 1
    finally:
        if ssh is not None and ssh.poll() is None:
            ssh.terminate()
        try:
            os.unlink(EXTEND_FLAG)
        except FileNotFoundError:
            pass
        vm.remove()
        if resumed:
            time.sleep(0.5)
            start_deskflow()


def tidy_up():
    """Undo an extra monitor whose process is gone: virtual display, pause flag, Deskflow."""
    _primary, vk = VirtualMonitor().find_vkms()
    if vk is not None and vk["assoc"]:
        VirtualMonitor().remove()
    if os.path.exists(EXTEND_FLAG):
        os.unlink(EXTEND_FLAG)
        start_deskflow()


def ask_peer(action):
    """On the laptop without SSH access: ask the other one, through clipsync, to start a session."""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(5)
            s.connect(CLIPSYNC_SOCKET)
            s.sendall(json.dumps({"screen": action}).encode() + b"\n")
            reply = s.recv(4096).decode().strip()
    except OSError as e:
        notify("Couldn't reach the other laptop", f"Clipboard sync isn't connected ({e.strerror or e}).",
               "dialog-warning")
        return 1
    if reply != "ok":
        notify("Couldn't ask the other laptop", reply, "dialog-warning")
        return 1
    return 0


# ---------------------------------------------------------------------------- entry points

def parse_opts(args):
    opts = {"codec": "h264", "region": None, "fps": 30, "title": "Screen", "fullscreen": False}
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--fullscreen":
            opts["fullscreen"] = True
            i += 1
            continue
        if i + 1 >= len(args):
            sys.exit(__doc__)
        v = args[i + 1]
        if a == "--codec" and v in CODECS:
            opts["codec"] = v
        elif a == "--region" and re.fullmatch(r"\d+,\d+,\d+,\d+", v):
            opts["region"] = tuple(int(n) for n in v.split(","))
        elif a == "--fps" and v.isdigit() and 1 <= int(v) <= 60:
            opts["fps"] = int(v)
        elif a == "--title":
            opts["title"] = v
        else:
            sys.exit(__doc__)
        i += 2
    return opts


TURNED_OFF = {
    "extend": ("The extra monitor is turned off",
               "The virtual display it uses froze the screen in testing, so it stays off."),
    "show": ("Showing this screen on the other laptop is turned off",
             "Its mouse and clicks could loop back through Deskflow; it stays off until that's fixed."),
    "view": ("Viewing the other laptop's screen from here is turned off",
             "Its mouse and clicks could loop back through Deskflow; it stays off until that's fixed."),
}


EXTRAS_FILE = os.path.expanduser("~/.var/app/org.deskflow.deskflow/config/Deskflow/extras.json")


def extras_on(key):
    """A switch from Deskbond's Extras window (a local addition to the patched Deskflow).
    On unless it was saved as off."""
    try:
        with open(EXTRAS_FILE, encoding="utf-8") as f:
            value = json.load(f).get(key)
    except (OSError, ValueError, AttributeError):
        return True
    return value if isinstance(value, bool) else True


def refused(cfg, cmd, args):
    """Modes listed in the config's "disabled" (named as this laptop sees them) don't start.
    Stopping always works, so a running or half-started extra monitor can still be cleaned up.
    On the laptop that runs the SSH side (the main laptop), viewing the other screen also follows the
    "peer_screen" switch in Deskbond's Extras window."""
    if cmd == "view" and cfg.get("ssh") and not extras_on("peer_screen"):
        notify(f"{cfg['peer']} Screen is switched off", "Switch it on again in Deskbond, under Extras.")
        return True
    if cmd not in cfg.get("disabled", []):
        return False
    if cmd == "extend":
        action = args[0] if args else "toggle"
        if action == "off" or (action == "toggle" and holder("extend")):
            return False
    summary, body = TURNED_OFF[cmd]
    notify(summary, body)
    return True


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    cmd, args = sys.argv[1], sys.argv[2:]
    if cmd == "send":
        opts = parse_opts(args)
        Gst.init(None)
        loop = GLib.MainLoop()
        region = opts["region"] or primary_region()
        sender = Sender(opts["codec"], region, opts["fps"], 0, 1, loop)
        quit_when_orphaned(lambda: sender.stop("stopping"))
        for sig in (signal.SIGTERM, signal.SIGINT):
            GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, lambda: sender.stop("stopped"))
        loop.run()
        return 0
    if cmd == "recv":
        opts = parse_opts(args)
        gi.require_version("Gtk", "3.0")
        from gi.repository import Gtk
        Gst.init(None)
        receiver = Receiver(opts["codec"], 0, 1, opts["title"], opts["fullscreen"], Gtk.main_quit)
        quit_when_orphaned(lambda: receiver.close("closing"))
        for sig in (signal.SIGTERM, signal.SIGINT):
            GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, lambda: receiver.close("stopped"))
        Gtk.main()
        return 0
    if cmd == "from-peer":
        # The other laptop asked (through clipsync): its "view" is our "show", and so on.
        if not args or args[0] not in ("view", "show", "extend"):
            sys.exit(__doc__)
        cmd, args = {"view": "show", "show": "view", "extend": "extend"}[args[0]], args[1:]
        if cmd == "extend" and args and args[0] not in ("on", "off", "toggle"):
            sys.exit(__doc__)
    if cmd not in ("view", "show", "extend"):
        sys.exit(__doc__)
    cfg = load_config()
    if refused(cfg, cmd, args):
        return 1
    if not cfg.get("ssh"):
        action = cmd if cmd != "extend" else "extend " + (args[0] if args else "toggle")
        return ask_peer(action)
    if cmd == "view":
        return run_view(cfg)
    if cmd == "show":
        return run_show(cfg)
    action = args[0] if args else "toggle"
    if action not in ("on", "off", "toggle"):
        sys.exit(__doc__)
    return run_extend(cfg, action)


if __name__ == "__main__":
    sys.exit(main())
