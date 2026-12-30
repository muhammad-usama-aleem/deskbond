"""island.py - the hub's half of the Island, the live pill in the main laptop's top bar.

Loaded by the hub in extras.py (never by the other laptop's agent). The other half is the GNOME add-on
island@deskbond, which only draws. Whatever must outlive a screen lock or a GNOME restart is
here: the timer, notes, the file shelf, health readings, and what the Laptops and Clipboard tabs show.

They talk over $XDG_RUNTIME_DIR/deskbond-island.sock, one JSON object per line, both ways.
The add-on says which tab is open; a tab that is closed or switched off gets no data, and nothing
is read for it. Clipboard contents are only ever sent to that socket, never logged or saved.

The shelf remembers where files are. It never copies, moves or deletes them, and dragging one out
only offers "copy".
"""
import base64
import json
import os
import re
import socket
import subprocess
import threading
import time

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango  # noqa: E402

import desktop  # noqa: E402
import phone as phone_mod  # noqa: E402

ADDON = "island@deskbond"
PILL = ("music", "volume", "brightness", "charger", "countdown", "memory")
TABS = ("calendar", "music", "laptops", "shelf", "timer", "health", "clipboard", "notes", "lights", "phone")
PARTS = tuple(f"island_{p}" for p in PILL) + tuple(f"island_tab_{t}" for t in TABS)

RUNTIME = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
SOCKET_PATH = os.path.join(RUNTIME, "deskbond-island.sock")
CLIPSYNC_STATUS = os.path.join(RUNTIME, "app/org.deskflow.deskflow/extras-status/clipsync.json")
CLIPSYNC_PROGRESS = os.path.join(RUNTIME, "clipsync-progress.json")
NOTES_FILE = os.path.join(desktop.STATE_DIR, "island-notes.txt")
STATE_FILE = os.path.join(desktop.STATE_DIR, "island.json")
# The EXTRAS_* variables are only for tests.
PROC = os.environ.get("EXTRAS_PROC") or "/proc"
SYS = os.environ.get("EXTRAS_SYS") or "/sys"
PEER_SCREEN = json.loads(os.environ["EXTRAS_SCREEN"]) if os.environ.get("EXTRAS_SCREEN") else [
    "systemd-run", "--user", "--quiet", "--collect", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bin/second-screen"), "view"]
ALARM = json.loads(os.environ["EXTRAS_ALARM"]) if os.environ.get("EXTRAS_ALARM") else [
    "canberra-gtk-play", "-i", "alarm-clock-elapsed"]

MAX_LINE = 2 * 1024 * 1024  # bytes in one message from the add-on
MAX_NOTES = 200_000  # characters
MAX_SHELF = 60
MAX_TIMER = 24 * 3600  # seconds
CLIPS_SHOWN = 20
HEALTH_EVERY = 2  # seconds, while the Health tab is open
LAPTOPS_EVERY = 3  # seconds, while the Laptops tab is open
LIGHTS_EVERY = 120  # milliseconds, while the Lights tab is open: its keyboard moves with the real one
MEMORY_EVERY = int(os.environ.get("EXTRAS_MEMORY_EVERY") or 15)  # seconds
DESKFLOW_PORT = 24800
GB = 1024 ** 3
# Nearly full: little left, or apps already waiting for memory. It clears only with clear room again.
LOW, LOW_CLEAR = 1.0 * GB, 1.6 * GB
PRESSURE, PRESSURE_CLEAR = 25.0, 10.0  # /proc/pressure/memory, "some avg10", percent


def read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return ""


def read_number(path):
    try:
        return float(read(path))
    except ValueError:
        return None


def open_socket(path, backlog=2):
    """A listening unix socket at path (in place of an old one), only the user may connect to."""
    try:
        os.unlink(path)
    except OSError:
        pass
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        old = os.umask(0o177)
        try:
            sock.bind(path)
        finally:
            os.umask(old)
        sock.listen(backlog)
    except OSError:
        sock.close()
        raise
    return sock


def save_private(path, text):
    """Replace a file in one go, readable only by the user."""
    tmp = f"{path}.{os.getpid()}.tmp"
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", errors="surrogatepass") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


# ---- readings ----
def memory():
    info = {}
    for line in read(f"{PROC}/meminfo").splitlines():
        name, _, value = line.partition(":")
        info[name] = int(value.split()[0]) * 1024 if value.split() and value.split()[0].isdigit() else 0
    return info


def memory_pressure():
    m = re.search(r"^some avg10=([\d.]+)", read(f"{PROC}/pressure/memory"), re.M)
    return float(m.group(1)) if m else 0.0


def unit_name(unit):
    """The app behind a systemd unit's name: app-gnome-google\\x2dchrome-8390.scope -> Google Chrome."""
    base = re.sub(r"\.(scope|service|slice)$", "", unit)
    base = re.sub(r"\\x([0-9a-f]{2})", lambda m: f"\0{chr(int(m.group(1), 16))}", base)  # \0: escaped, part of the name
    if base.startswith(("vte-spawn-", "gnome-terminal-server")):
        return "Terminal"
    if base.startswith("org.gnome.Shell@"):
        return "GNOME desktop"
    if base == "dbus":
        return "Background services"  # whatever was started over D-Bus
    m = re.match(r"app-(?:(?:gnome|flatpak|dbus)-)?(.+?)(?:-\d+|@.*)?$", base) or re.match(r"snap\.([^.]+)\.", base)
    ident = (m.group(1) if m else base).replace("\0", "")
    for candidate in (ident, f"{ident}_{ident}"):  # snaps name theirs snap_app
        try:
            info = Gio.DesktopAppInfo.new(f"{candidate}.desktop")
        except TypeError:  # PyGObject's way of saying there is none
            info = None
        if info is not None:
            return info.get_display_name()
    ident = ident.split("@")[0]
    if re.fullmatch(r"(?:run|session|dbus-:).*", ident):
        return "Background tasks"
    return ident.rsplit(".", 1)[-1].replace("-", " ").strip().capitalize() or "Other"


def apps_by_memory(count):
    """What each app really holds (its own memory plus what was swapped out), biggest first."""
    root = os.path.join(SYS, f"fs/cgroup/user.slice/user-{os.getuid()}.slice/user@{os.getuid()}.service")
    totals = {}

    def add(folder, depth):
        try:
            names = [e.name for e in os.scandir(folder) if e.is_dir()]
        except OSError:
            return
        for name in names:
            path = os.path.join(folder, name)
            if name.endswith(".slice") and depth < 3:
                add(path, depth + 1)
            elif name.endswith((".scope", ".service")):
                held = sum(int(m) for m in re.findall(r"^(?:anon|shmem) (\d+)$", read(f"{path}/memory.stat"), re.M))
                held += int(read_number(f"{path}/memory.swap.current") or 0)
                if held > 20 * 1024 * 1024:
                    label = unit_name(name)
                    totals[label] = totals.get(label, 0) + held

    add(root, 0)
    return sorted(totals.items(), key=lambda i: -i[1])[:count]


def cpu_times():
    fields = [int(v) for v in read(f"{PROC}/stat").split("\n", 1)[0].split()[1:] if v.isdigit()]
    return (sum(fields[:8]), fields[3] + fields[4]) if len(fields) >= 8 else None


def sensors():
    """(processor temperature in °C or None, [fan speeds in rpm])"""
    temp, fans = None, []
    base = f"{SYS}/class/hwmon"
    try:
        folders = [os.path.join(base, n) for n in sorted(os.listdir(base))]
    except OSError:
        folders = []
    for folder in folders:
        name = read(f"{folder}/name")
        if name in ("coretemp", "k10temp"):
            value = read_number(f"{folder}/temp1_input")
            temp = value / 1000 if value is not None else temp
        for n in (1, 2, 3):
            value = read_number(f"{folder}/fan{n}_input")
            if value is not None:
                fans.append(int(value))
    return temp, fans


def battery():
    base = f"{SYS}/class/power_supply"
    try:
        names = sorted(n for n in os.listdir(base) if n.startswith("BAT"))
    except OSError:
        names = []
    for name in names:
        percent = read_number(f"{base}/{name}/capacity")
        if percent is not None:
            watts = read_number(f"{base}/{name}/power_now")
            if watts is None:
                amps, volts = read_number(f"{base}/{name}/current_now"), read_number(f"{base}/{name}/voltage_now")
                watts = amps * volts / 1e6 if amps is not None and volts is not None else None
            return {"percent": int(percent), "state": read(f"{base}/{name}/status"),
                    "watts": round(watts / 1e6, 1) if watts else None}
    return None


def graphics():
    """The NVIDIA card. nvidia-smi would wake a sleeping card, so it only runs when the card is up."""
    base = f"{SYS}/bus/pci/devices"
    try:
        names = os.listdir(base)
    except OSError:
        names = []
    for name in names:
        if read(f"{base}/{name}/vendor") == "0x10de" and read(f"{base}/{name}/class").startswith("0x03"):
            if read(f"{base}/{name}/power/runtime_status") not in ("active", ""):
                return {"asleep": True}
            try:
                out = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu",
                                      "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=4).stdout
                use, used, total, temp = [float(v) for v in out.splitlines()[0].split(",")]
                return {"asleep": False, "use": use, "used": used * 1024 ** 2, "total": total * 1024 ** 2, "temp": temp}
            except (OSError, subprocess.SubprocessError, ValueError, IndexError):
                return None
    return None


def deskflow_connected():
    """Is the other laptop's Deskflow on the line? An established connection to our port says so."""
    for line in read(f"{PROC}/net/tcp").splitlines()[1:]:
        parts = line.split()
        if len(parts) > 3 and parts[3] == "01" and parts[1].endswith(f":{DESKFLOW_PORT:04X}"):
            return True
    return False


class AddOn(desktop.AddOn):
    uuid, name = ADDON, "island"
    missing = "One step left: press Alt+F2, type r and press Enter, so GNOME finds it (or log out and in)"


# ---- the file shelf's window, inside the island's panel ----
class Shelf:
    """The add-on can't take dropped files (GNOME Shell never accepts an X11 drop), so this window
    sits exactly where its Shelf tab is. It must not be typed as a menu: GNOME switches off clicks
    on its own add-ons while a menu window is open."""

    CSS = b"""
    .island-shelf, .island-shelf flowbox, .island-shelf scrolledwindow, .island-shelf viewport { background: transparent; }
    .island-shelf label { color: #e9e9ee; font-size: 12px; }
    .island-shelf label.island-hint { color: #9a9aa6; font-size: 13px; }
    .island-shelf label.gone { color: #77777f; text-decoration: line-through; }
    .island-shelf flowboxchild { border-radius: 14px; padding: 0; border: none; outline: none; }
    .island-shelf flowboxchild:hover { background-color: rgba(255,255,255,0.08); }
    .island-shelf .drop-zone { border-radius: 18px; border: 2px dashed rgba(255,255,255,0.14); }
    .island-shelf .drop-zone.over { border-color: rgba(255,255,255,0.6); background-color: rgba(255,255,255,0.06); }
    .island-shelf button { background: rgba(255,255,255,0.10); border: none; box-shadow: none; text-shadow: none;
                           border-radius: 99px; padding: 2px; min-height: 18px; min-width: 18px; color: #e9e9ee; }
    .island-shelf button:hover { background: rgba(255,255,255,0.22); }
    .island-shelf button.clear { padding: 3px 14px; }
    """
    TARGETS = [Gtk.TargetEntry.new("text/uri-list", 0, 0)]

    def __init__(self, files, on_change):
        self.files, self.on_change = list(files), on_change
        self.win = None
        self.dragging = False
        self.hide_after_drag = False
        self.note_timer = None

    def build(self):
        screen = Gdk.Screen.get_default()
        if screen is None:
            return False
        provider = Gtk.CssProvider()
        provider.load_from_data(self.CSS)
        Gtk.StyleContext.add_provider_for_screen(screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        win = self.win = Gtk.Window(type=Gtk.WindowType.POPUP)
        win.set_type_hint(Gdk.WindowTypeHint.UTILITY)
        win.set_accept_focus(False)
        win.set_title("Island shelf")
        win.get_style_context().add_class("island-shelf")
        if screen.get_rgba_visual() is not None:
            win.set_visual(screen.get_rgba_visual())
            win.set_app_paintable(True)
            win.connect("draw", self.clear_background)
        self.zone = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_start=18, margin_end=18, margin_bottom=18)
        self.zone.get_style_context().add_class("drop-zone")
        self.hint = Gtk.Label(label="Drop files here to park them.\nDrag them out again whenever you need them.",
                              justify=Gtk.Justification.CENTER)
        self.hint.get_style_context().add_class("island-hint")
        self.flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True, max_children_per_line=12,
                                row_spacing=4, column_spacing=4, valign=Gtk.Align.START, margin=8)
        self.scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.scroll.add(self.flow)
        self.foot = Gtk.Box(margin_start=14, margin_end=10, margin_bottom=8)
        self.count = Gtk.Label(xalign=0)
        self.count.get_style_context().add_class("island-hint")
        clear = Gtk.Button(label="Clear shelf", relief=Gtk.ReliefStyle.NONE, tooltip_text="Forgets them here. Your files stay where they are.")
        clear.get_style_context().add_class("clear")
        clear.connect("clicked", lambda _b: self.set_files([]))
        self.foot.pack_start(self.count, True, True, 0)
        self.foot.pack_end(clear, False, False, 0)
        self.zone.pack_start(self.hint, True, True, 0)
        self.zone.pack_start(self.scroll, True, True, 0)
        self.zone.pack_start(self.foot, False, False, 0)
        win.add(self.zone)
        win.drag_dest_set(Gtk.DestDefaults.ALL, self.TARGETS,
                          Gdk.DragAction.COPY | Gdk.DragAction.MOVE | Gdk.DragAction.LINK)
        win.connect("drag-motion", lambda *_: self.zone.get_style_context().add_class("over"))
        win.connect("drag-leave", lambda *_: self.zone.get_style_context().remove_class("over"))
        win.connect("drag-data-received", self.on_drop)
        self.zone.show_all()
        return True

    @staticmethod
    def clear_background(_win, cr):
        cr.set_operator(0)  # CAIRO_OPERATOR_CLEAR: the island's own panel shows through
        cr.paint()
        cr.set_operator(2)  # CAIRO_OPERATOR_OVER
        return False

    def show(self, rect):
        if self.win is None and not self.build():
            return
        self.hide_after_drag = False
        x, y, w, h = rect
        self.win.set_size_request(w, h)
        self.win.resize(w, h)
        self.win.move(x, y)
        self.fill()
        self.win.show()

    def hide(self):
        if self.win is None:
            return
        if self.dragging:  # the drag needs this window until it ends
            self.hide_after_drag = True
            self.win.move(-5000, -5000)
            return
        if self.note_timer is not None:
            GLib.source_remove(self.note_timer)
            self.note_timer = None
        self.win.destroy()
        self.win = None

    def fill(self):
        if self.win is None:
            return
        for child in self.flow.get_children():
            child.destroy()
        for path in self.files:
            self.flow.add(self.tile(path))
        self.flow.show_all()
        self.hint.set_visible(not self.files)
        self.scroll.set_visible(bool(self.files))
        self.foot.set_visible(bool(self.files))
        self.say()

    def say(self, note=None):
        n = len(self.files)
        self.count.set_text(note or f"{n} item{'s' if n != 1 else ''}")
        if note and not self.files:
            self.hint.set_text(note)
        if note:
            if self.note_timer is not None:
                GLib.source_remove(self.note_timer)
            self.note_timer = GLib.timeout_add_seconds(4, self.end_note)

    def end_note(self):
        self.note_timer = None
        if self.win is not None:
            self.hint.set_text("Drop files here to park them.\nDrag them out again whenever you need them.")
            self.say()
        return False

    def tile(self, path):
        child = Gtk.FlowBoxChild(can_focus=False)
        box = Gtk.EventBox(visible_window=False, tooltip_text=path)
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin=6)
        image = Gtk.Image(pixel_size=48)
        image.set_size_request(92, 52)
        image.set_from_icon_name("text-x-generic", Gtk.IconSize.DIALOG)
        label = Gtk.Label(label=os.path.basename(path) or path, ellipsize=Pango.EllipsizeMode.MIDDLE, max_width_chars=12)
        over = Gtk.Overlay()
        over.add(image)
        remove = Gtk.Button.new_from_icon_name("window-close-symbolic", Gtk.IconSize.MENU)
        remove.set_halign(Gtk.Align.END)
        remove.set_valign(Gtk.Align.START)
        remove.set_tooltip_text("Take it off the shelf (the file stays where it is)")
        remove.get_accessible().set_name("Take off the shelf")
        remove.connect("clicked", lambda _b: self.set_files([f for f in self.files if f != path]))
        over.add_overlay(remove)
        col.pack_start(over, False, False, 0)
        col.pack_start(label, False, False, 0)
        box.add(col)
        child.add(box)
        box.drag_source_set(Gdk.ModifierType.BUTTON1_MASK, self.TARGETS, Gdk.DragAction.COPY)
        box.connect("drag-begin", self.on_drag_begin, image)
        box.connect("drag-data-get", lambda _w, _c, sel, _i, _t: sel.set_uris([GLib.filename_to_uri(path, None)]))
        box.connect("drag-end", self.on_drag_end)
        box.connect("button-press-event", self.on_click, path)
        # Looked up off the main loop: the file may be on a disk that is slow or gone.
        Gio.File.new_for_path(path).query_info_async(
            "standard::icon,standard::content-type,standard::size", Gio.FileQueryInfoFlags.NONE, GLib.PRIORITY_DEFAULT, None,
            self.on_info, path, box, image, label)
        return child

    def on_info(self, gfile, result, path, box, image, label):
        try:
            info = gfile.query_info_finish(result)
        except GLib.Error:
            label.get_style_context().add_class("gone")
            label.set_tooltip_text("This file was moved or deleted")
            box.drag_source_unset()
            return
        image.set_from_gicon(info.get_icon(), Gtk.IconSize.DIALOG)
        image.set_pixel_size(48)
        if (info.get_content_type() or "").startswith("image/") and info.get_size() < 40 * 1024 * 1024:
            gfile.read_async(GLib.PRIORITY_DEFAULT, None, self.on_picture, image)

    @staticmethod
    def on_picture(gfile, result, image):
        def loaded(_source, done):
            try:
                image.set_from_pixbuf(GdkPixbuf.Pixbuf.new_from_stream_finish(done))
            except GLib.Error:
                pass  # keeps its icon

        try:
            stream = gfile.read_finish(result)
            GdkPixbuf.Pixbuf.new_from_stream_at_scale_async(stream, 92, 52, True, None, loaded)
        except GLib.Error:
            pass

    def on_click(self, _box, event, path):
        if event.type == Gdk.EventType.DOUBLE_BUTTON_PRESS and event.button == 1:
            Gio.AppInfo.launch_default_for_uri_async(GLib.filename_to_uri(path, None), None, None, None)
        return False

    def on_drag_begin(self, _box, context, image):
        self.dragging = True
        if image.get_storage_type() == Gtk.ImageType.PIXBUF:
            Gtk.drag_set_icon_pixbuf(context, image.get_pixbuf(), 8, 8)
        elif image.get_storage_type() == Gtk.ImageType.GICON:
            Gtk.drag_set_icon_gicon(context, image.get_gicon()[0], 8, 8)

    def on_drag_end(self, *_args):
        self.dragging = False
        if self.hide_after_drag:
            self.hide_after_drag = False
            GLib.idle_add(self.hide)

    def on_drop(self, _win, _context, _x, _y, selection, _info, _time):
        uris = selection.get_uris() or []
        paths = []
        for uri in uris:
            path = Gio.File.new_for_uri(uri).get_path()
            if path and os.path.isabs(path) and uri.startswith("file:"):
                paths.append(os.path.normpath(path))
        fresh = [p for p in dict.fromkeys(paths) if p not in self.files]
        room = MAX_SHELF - len(self.files)
        if fresh[:room]:
            self.set_files(self.files + fresh[:room])
        if len(fresh) > room:
            self.say(f"The shelf is full ({MAX_SHELF} items)")
        elif uris and not paths:
            self.say("Only files and folders can be parked here")
        elif uris and not fresh:
            self.say("Already on the shelf")

    def set_files(self, files):
        if self.dragging:
            return  # a tile being dragged mustn't disappear under the pointer
        self.files = files
        self.on_change()
        self.fill()


class Client:
    """The add-on's end of the socket."""

    def __init__(self, conn, pipe_class, on_message, on_gone):
        self.conn, self.on_message, self.on_gone = conn, on_message, on_gone
        self.pipe = pipe_class(conn, "island")
        self.buf = bytearray()
        self.watch = GLib.io_add_watch(conn.fileno(), GLib.PRIORITY_DEFAULT,
                                       GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR, self.on_input)

    def send(self, message):
        self.pipe.send(json.dumps(message).encode() + b"\n")

    def on_input(self, fd, _cond):
        try:
            data = os.read(fd, 65536)
        except BlockingIOError:
            return True
        except OSError:
            data = b""
        self.buf += data
        if not data or len(self.buf) > MAX_LINE:
            self.watch = None
            self.close()
            self.on_gone(self)
            return False
        while b"\n" in self.buf:
            line, _, rest = bytes(self.buf).partition(b"\n")
            self.buf = bytearray(rest)
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if isinstance(message, dict):
                self.on_message(message)
        return True

    def close(self):
        if self.watch is not None:
            GLib.source_remove(self.watch)
            self.watch = None
        self.pipe.close()


class Island:
    def __init__(self, hub, log, pipe_class):
        self.hub, self.log, self.pipe_class = hub, log, pipe_class
        self.addon = AddOn(hub.desktop)
        self.on = False
        self.parts = dict.fromkeys(PARTS, False)  # what is really on: the part's switch and the master
        self.client = self.server = None
        self.tab = None  # the tab that is open now
        self.tab_timer = None
        self.reading = False
        self.cpu = None
        self.full = False  # memory is nearly full
        self.memory_timer = self.timer_source = None
        self.progress_monitor = None
        self.problem = ""
        state = self.load_state()
        self.timer = state["timer"]
        self.shelf = Shelf(state["shelf"], self.shelf_changed)
        self.phone_drop = phone_mod.DropZone(self.phone_files)

    # ---- what is kept between runs ----
    def load_state(self):
        state = {"shelf": [], "timer": None}
        try:
            with open(STATE_FILE, encoding="utf-8", errors="surrogatepass") as f:
                saved = json.load(f)
            state["shelf"] = [p for p in saved.get("shelf", []) if isinstance(p, str) and os.path.isabs(p)][:MAX_SHELF]
            t = saved.get("timer")
            if isinstance(t, dict) and t.get("kind") in ("countdown", "stopwatch"):
                state["timer"] = {"kind": t["kind"], "start": float(t["start"]), "total": int(t.get("total", 0))}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as e:
            self.log(f"island: the saved shelf and timer can't be read, starting empty: {e}")
        return state

    def save_state(self):
        try:
            save_private(STATE_FILE, json.dumps({"shelf": self.shelf.files, "timer": self.timer}, indent=1))
        except OSError as e:
            self.log(f"island: couldn't save {STATE_FILE}: {e.strerror or e}")

    # ---- switches ----
    def apply(self, is_on):
        was, self.on = self.on, is_on("island")
        parts = {p: self.on and is_on(p) for p in PARTS}
        changed, self.parts = parts != self.parts, parts
        if self.on and self.server is None:
            self.listen()
        self.addon.apply(self.on)
        if not self.on and was:
            self.unlisten()
        if not self.on and was:
            self.hub.lights.poke(song=None, full=False)
        self.watch_memory(parts["island_memory"] or self.lights_want_memory())
        if not changed and self.on == was:
            return
        if self.tab and not parts.get(f"island_tab_{self.tab}"):
            self.open_tab(None)
        if not parts["island_tab_shelf"]:
            self.shelf.hide()
        if not parts["island_tab_timer"] and self.timer:
            self.set_timer(None)
        elif self.timer and self.timer_source is None:
            self.timer_tick()  # kept from before a restart of this service

    def status_rows(self):
        rows = {"island": dict(self.addon.status)}
        if self.on and self.problem:
            rows["island"] = {"text": self.problem, "problem": True}
        for part in PARTS:
            if self.hub.is_on(part):
                text = "On" if self.on else "On, but the Island is off"
            else:
                text = "Off"
            rows[part] = {"text": text, "problem": False}
        return rows

    def resumed(self):
        if self.timer:
            self.timer_tick()

    # ---- the socket ----
    def listen(self):
        try:
            sock = open_socket(SOCKET_PATH)
        except OSError as e:
            self.problem = f"Can't open its connection: {e.strerror or e}"
            self.log(f"island: {self.problem}")
            return
        self.problem = ""
        watch = GLib.io_add_watch(sock.fileno(), GLib.PRIORITY_DEFAULT, GLib.IO_IN, self.on_connect)
        self.server = (sock, watch, os.stat(SOCKET_PATH).st_ino)

    def unlisten(self):
        self.drop_client()
        if self.server is None:
            return
        sock, watch, ino = self.server
        self.server = None
        GLib.source_remove(watch)
        sock.close()
        try:
            if os.stat(SOCKET_PATH).st_ino == ino:
                os.unlink(SOCKET_PATH)
        except OSError:
            pass

    def on_connect(self, _fd, _cond):
        try:
            conn, _addr = self.server[0].accept()
        except OSError:
            return True
        self.drop_client()  # GNOME restarted: its older connection is dead
        self.client = Client(conn, self.pipe_class, self.on_message, self.client_gone)
        self.send_timer()
        self.send_memory()
        return True

    def drop_client(self):
        if self.client is not None:
            self.client.close()
            self.client = None
        self.open_tab(None)

    def client_gone(self, client):
        if client is self.client:
            self.client = None
            self.hub.lights.poke(song=None)
            self.open_tab(None)

    def send(self, kind, **fields):
        if self.client is not None:
            self.client.send({"t": kind, **fields})

    def on_message(self, message):
        do = message.get("do")
        handler = {
            "tab": self.on_tab, "timer": self.on_timer, "notes": self.on_notes, "captions": self.on_captions,
            "peer-screen": self.on_peer_screen, "unstick": self.on_unstick, "clip": self.on_clip,
            "clip-remove": self.on_clip_remove, "clip-on": self.on_clip_on,
            "lights": self.on_lights, "song": self.on_song, "open-lights": self.on_open_lights, "phone": self.on_phone,
        }.get(do)
        if handler is None:
            self.log(f"island: unknown request {str(do)[:40]!r}")
            return
        try:
            handler(message)
        except (KeyError, TypeError, ValueError) as e:
            self.log(f"island: bad {do} request ({type(e).__name__})")

    # ---- which tab is open: only that one gets data ----
    def on_tab(self, message):
        tab = message.get("tab")
        if tab is not None and not self.parts.get(f"island_tab_{tab}"):
            tab = None
        rect = [int(v) for v in message["rect"]] if tab in ("shelf", "phone") and "rect" in message else None
        if tab == "shelf" and rect is None:
            raise ValueError("shelf size")
        if rect is not None and (len(rect) != 4 or not (50 < rect[2] < 4000 and 50 < rect[3] < 4000)):
            raise ValueError(f"{tab} size")
        self.open_tab(tab, rect)

    def open_tab(self, tab, rect=None):
        if tab != "shelf":
            self.shelf.hide()
        if tab != "phone" or rect is None:
            self.phone_drop.hide()
        if self.tab_timer is not None:
            GLib.source_remove(self.tab_timer)
            self.tab_timer = None
        if self.progress_monitor is not None:
            self.progress_monitor.cancel()
            self.progress_monitor = None
        self.tab = tab
        if tab == "shelf":
            self.shelf.show(rect)
        elif tab == "health":
            self.cpu = cpu_times()
            self.read_health()
            self.tab_timer = GLib.timeout_add_seconds(HEALTH_EVERY, self.read_health)
        elif tab == "laptops":
            self.progress_monitor = Gio.File.new_for_path(CLIPSYNC_PROGRESS).monitor_file(
                Gio.FileMonitorFlags.WATCH_MOVES, None)
            self.progress_monitor.set_rate_limit(200)
            self.progress_monitor.connect("changed", lambda *_: self.send_laptops())
            self.send_laptops()
            self.tab_timer = GLib.timeout_add_seconds(LAPTOPS_EVERY, self.send_laptops)
        elif tab == "clipboard":
            self.send_clipboard()
        elif tab == "notes":
            self.send("notes", text=self.notes())
        elif tab == "timer":
            self.send_timer()
        elif tab == "lights":
            self.send_lights()
            self.tab_timer = GLib.timeout_add(LIGHTS_EVERY, self.send_lights)
        elif tab == "phone":
            self.send_phone()
            if rect is not None and self.hub.phone is not None:
                self.phone_drop.show(rect, self.drop_text())

    # ---- timer ----
    def on_timer(self, message):
        if not self.parts["island_tab_timer"]:
            return
        kind = message.get("kind")
        if kind is None:
            self.set_timer(None)
        elif kind == "stopwatch":
            self.set_timer({"kind": kind, "start": time.time(), "total": 0})
        else:
            seconds = int(message["seconds"])
            if not 1 <= seconds <= MAX_TIMER:
                raise ValueError("timer length")
            self.set_timer({"kind": "countdown", "start": time.time(), "total": seconds})

    def set_timer(self, timer):
        self.timer = timer
        if self.timer_source is not None:
            GLib.source_remove(self.timer_source)
            self.timer_source = None
        self.save_state()
        self.send_timer()
        if timer:
            self.timer_tick()

    def timer_tick(self):
        """Checks the clock on the wall, so sleep and restarts don't stretch a timer."""
        if self.timer_source is not None:
            GLib.source_remove(self.timer_source)
            self.timer_source = None
        if not self.timer or self.timer["kind"] != "countdown":
            return False
        left = self.timer["start"] + self.timer["total"] - time.time()
        if left <= 0:
            self.timer_over(-left)
            return False
        self.timer_source = GLib.timeout_add(int(min(left, 20) * 1000) + 10, self.on_timer_source)
        return False

    def on_timer_source(self):
        self.timer_source = None
        return self.timer_tick()

    def timer_over(self, late):
        total = self.timer["total"]
        self.set_timer(None)
        length = f"{total // 60} min" if total % 60 == 0 else f"{total // 60}:{total % 60:02}"
        body = f"Your {length} timer is done."
        if late > 90:
            body += f" It ended {int(late // 60)} min ago, while the laptop was asleep."
        self.log("island: timer done")
        self.hub.lights.flash()
        try:
            subprocess.Popen(ALARM, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as e:
            self.log(f"island: no alarm sound: {e.strerror or e}")
        if self.hub.desktop.session is not None:
            self.hub.desktop.session.call(
                "org.freedesktop.Notifications", "/org/freedesktop/Notifications", "org.freedesktop.Notifications", "Notify",
                GLib.Variant("(susssasa{sv}i)", ("Timer", 0, "alarm-symbolic", "Time's up", body, [],
                                                 {"urgency": GLib.Variant("y", 2)}, 0)),
                None, Gio.DBusCallFlags.NONE, 5000, None, None)

    def send_timer(self):
        self.send("timer", timer=self.timer, now=time.time())

    # ---- memory warning ----
    def watch_memory(self, on):
        if on and self.memory_timer is None:
            self.memory_timer = GLib.timeout_add_seconds(MEMORY_EVERY, self.check_memory)
            self.check_memory()
        elif not on and self.memory_timer is not None:
            GLib.source_remove(self.memory_timer)
            self.memory_timer = None
            self.full = False
            self.send_memory()
            self.hub.lights.poke(full=False)

    def check_memory(self):
        info = memory()
        if not info.get("MemAvailable"):
            return True
        free, pressure = info["MemAvailable"], memory_pressure()
        full = (free < LOW_CLEAR or pressure > PRESSURE_CLEAR) if self.full else (free < LOW or pressure > PRESSURE)
        if full != self.full:
            self.full = full
            self.log(f"island: memory {'nearly full' if full else 'fine again'} "
                     f"({free / GB:.1f} GB free, pressure {pressure:.0f}%)")
            self.send_memory()
            self.hub.lights.poke(full=full)
        return True

    def send_memory(self):
        top = apps_by_memory(1) if self.full else []
        self.send("memory", full=self.full, app=top[0][0] if top else "", bytes=top[0][1] if top else 0)

    # ---- health ----
    def read_health(self):
        if self.reading:
            return True  # the graphics card is slow to answer
        self.reading = True
        before = self.cpu

        def work():
            info, now = memory(), cpu_times()
            use = None
            if before and now and now[0] > before[0]:
                use = 100 * (1 - (now[1] - before[1]) / (now[0] - before[0]))
            temp, fans = sensors()
            reading = {"total": info.get("MemTotal", 0), "free": info.get("MemAvailable", 0),
                       "swap": info.get("SwapTotal", 0) - info.get("SwapFree", 0), "cpu": use, "temp": temp,
                       "fans": fans, "battery": battery(), "gpu": graphics(), "apps": apps_by_memory(5)}
            GLib.idle_add(self.health_read, reading, now)

        threading.Thread(target=work, daemon=True).start()
        return True

    def health_read(self, reading, now):
        self.reading, self.cpu = False, now or self.cpu
        if self.tab == "health":
            self.send("health", **reading)
        return False

    # ---- laptops ----
    def send_laptops(self):
        hub = self.hub
        try:
            status = json.loads(read(CLIPSYNC_STATUS) or "{}")
            fresh = time.time() - float(status.get("updated", 0)) < 30
            sync = "on" if fresh and status.get("connected") else "off" if fresh else "stopped"
        except (ValueError, TypeError, AttributeError):
            sync = "stopped"
        copy = None
        try:
            info = json.loads(read(CLIPSYNC_PROGRESS) or "null")
            if info and time.time() - float(info["at"]) < (10 if info["state"] == "running" else 6):
                copy = {k: info.get(k) for k in ("names", "count", "done", "total", "rate", "state", "sender", "error")}
        except (ValueError, TypeError, KeyError):
            pass
        self.send("laptops", names={"here": desktop.CFG["here"], "peer": desktop.CFG["peer"]}, deskflow=deskflow_connected(), sync=sync, link=hub.link.connected, copy=copy,
                  captions={m: hub.is_on("captions", m) for m in ("here", "peer")},
                  captions_text={m: hub.captions_status(m)["text"] for m in ("here", "peer")},
                  screen=hub.is_on("peer_screen"), unstick=hub.results.get("unstick-keys"))
        return True

    def on_captions(self, message):
        machine = message["machine"]
        if machine in ("here", "peer") and self.tab == "laptops":
            self.hub.toggle_captions(machine)
            self.send_laptops()

    def on_peer_screen(self, _message):
        if self.tab != "laptops":
            return
        try:
            subprocess.Popen(PEER_SCREEN, stdin=subprocess.DEVNULL, start_new_session=True)
        except OSError as e:
            self.log(f"island: the other laptop's screen didn't start: {e.strerror or e}")

    def on_unstick(self, _message):
        if self.tab == "laptops":
            self.hub.run_action("unstick-keys")
            self.send_laptops()

    # ---- clipboard ----
    def send_clipboard(self):
        history = self.hub.history
        items = []
        for item in history.items[:CLIPS_SHOWN] if history.on else []:
            entry = {"id": item.key, "kind": item.kind, "when": int(item.when)}
            if item.kind == "text":
                entry["text"] = self.hub.clip_preview(item.text)
            else:
                if not hasattr(item, "thumb_png"):
                    ok, data = item.thumb.save_to_bufferv("png", [], [])
                    item.thumb_png = base64.b64encode(data).decode() if ok else ""
                entry.update(png=item.thumb_png, w=item.thumb.get_width(), h=item.thumb.get_height(), size=item.size)
            items.append(entry)
        self.send("clipboard", on=bool(history.on), items=items)

    def history_changed(self):
        if self.tab == "clipboard":
            self.send_clipboard()

    def clip(self, message):
        if self.tab != "clipboard":
            return None
        return next((i for i in self.hub.history.items if i.key == message["id"]), None)

    def on_clip(self, message):
        item = self.clip(message)
        if item is not None:
            self.hub.paste_clip(item)

    def on_clip_remove(self, message):
        item = self.clip(message)
        if item is not None:
            self.hub.history.remove(item)

    def on_clip_on(self, _message):
        if self.tab == "clipboard":
            self.hub.set_switches({"clipboard_history": True})
            self.send_clipboard()

    # ---- keyboard lights ----
    def lights_want_memory(self):
        return self.on and self.hub.is_on("lights") and self.hub.is_on("lights_memory")

    def send_lights(self):
        self.lights_sent = getattr(self, "lights_sent", 0) + 1
        if self.lights_sent % (2000 // LIGHTS_EVERY) == 1:
            self.hub.lights.look_again()
        self.send("lights", **self.hub.lights.report())
        return True

    def lights_changed(self):
        if self.tab == "lights":
            self.send_lights()

    def on_lights(self, message):
        if self.tab != "lights":
            return
        if message.get("on") is True:
            self.hub.set_switches({"lights": True})
        else:
            self.hub.lights.set(message)
            self.hub.apply_look()  # desktop colours may follow the keyboard's
            self.hub.status_soon()  # Deskbond's window takes the new colours
        self.send_lights()

    # ---- the phone (phone.py) ----
    def send_phone(self):
        phone = self.hub.phone
        self.send("phone", **(phone.report() if phone is not None else
                              {"name": "", "connected": False, "battery": None, "charging": False, "problem": "no-gsconnect"}))

    def drop_text(self):
        report = self.hub.phone.report()
        return (f"Drop files here to send them to {report['name']}" if report["connected"]
                else "Files can be dropped here once the phone is connected")

    def phone_changed(self):
        if self.tab == "phone":
            self.send_phone()
            self.phone_drop.say(self.drop_text())

    def on_phone(self, message):
        phone, action = self.hub.phone, message.get("action")
        if self.tab != "phone" or phone is None:
            return
        do = {"ring": phone.ring, "clipboard": phone.send_clipboard, "mirror": phone.mirror}.get(action)
        if do is None:
            raise ValueError(action)
        problem = do()
        name = phone.report()["name"] or "the phone"
        self.send("phone-said", text=problem or {"ring": f"Ringing {name}…", "clipboard": f"Sent the clipboard to {name}",
                                                  "mirror": "Opening the phone mirror…"}[action])

    def phone_files(self, paths):
        phone = self.hub.phone
        if phone is None or self.tab != "phone":
            return
        sent, folders, extra, problem = phone.send_files(paths)
        name = phone.report()["name"] or "the phone"
        text = problem or (f"Sending {sent} file{'s' if sent != 1 else ''} to {name}" if sent else "Nothing to send")
        if folders:
            text += f" (folders can't be sent: {folders} left out)"
        if extra:
            text += f" (only {phone_mod.MAX_FILES} at a time: {extra} left out)"
        self.send("phone-said", text=text)
        self.phone_drop.say(text)

    def on_open_lights(self, _message):
        if self.parts["island_tab_lights"]:
            self.hub.open_lights()

    def on_song(self, message):
        color = message.get("color")
        self.hub.lights.poke(song=color if self.hub.lights_mod.valid(color) else None)

    # ---- notes ----
    @staticmethod
    def notes():
        try:
            with open(NOTES_FILE, encoding="utf-8", errors="replace") as f:
                return f.read(MAX_NOTES)
        except OSError:
            return ""

    def on_notes(self, message):
        text = message["text"]
        if not isinstance(text, str) or len(text) > MAX_NOTES or not self.parts["island_tab_notes"]:
            raise ValueError("notes")
        try:
            save_private(NOTES_FILE, text)
            self.send("notes-saved", ok=True)
        except OSError as e:
            self.log(f"island: couldn't save the notes: {e.strerror or e}")
            self.send("notes-saved", ok=False, why=e.strerror or str(e))

    # ---- shelf ----
    def shelf_changed(self):
        self.save_state()

    # ---- the service stops ----
    def stop(self):
        self.shelf.dragging = False
        self.unlisten()
        self.addon.stop()
