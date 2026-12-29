#!/usr/bin/python3
"""clipsync - mirror the X11 clipboard between two machines: PNG images, HTML, text, and
files or folders copied in a file manager.

  clipsync.py [OPTIONS]                              remote end: sync over stdin/stdout
  clipsync.py [OPTIONS] --peer SSH ARG.. REMOTE_CMD  run SSH ARG.. REMOTE_CMD and sync over its pipes

  --max-files-mb N     don't send copied files bigger than N MB in total (default 2048)
  --max-files-count N  ... or more than N files and folders (default 100000)
  --drag-edge EDGE     carry file drags to the other machine across this screen edge
                       (left, right, top or bottom; the edge Deskflow crosses)
  --drag-corner N      ... except within N pixels of its corners (default 80, Deskflow's dead corners)
  --deskflow-server    this machine runs the (patched) Deskflow server: let it cross during a drag

Whenever another app takes the clipboard on one side, its content is read and sent to the
other side, which then serves the same content as its own clipboard.

Images, HTML and text travel over the pipe. Copied files and folders are copied by the
--peer end with tar over a second SSH connection (its command without the last argument)
into ~/.cache/clipsync/files on the receiving machine. Only once they have fully arrived
does the receiving clipboard offer them, in the "copy"/"cut" form file managers use, so
pasting in Files copies them out of that folder. Originals are never deleted, even after
"cut". A cached copy is removed an hour after it arrived, once it is off the clipboard.
The latest copy on either machine always wins: it cancels any transfer still running.

Copied files are only copied over once they are pasted, unless Deskbond's Extras window says to
send them right away (files_send). Until then the other machine's clipboard offers them with no
content: a Ctrl+V (or Shift+Insert) there that asks for them starts the copy, and once they have
arrived a Ctrl+V of our own pastes them, if the same window is still in front (see PasteKeys).
Programs that read the clipboard on their own, without a paste key, get nothing and start nothing.
While files are copied, a small panel in the bottom-right corner of both machines shows
how far along the copy is, with a button to cancel it (see ProgressPanel).

With --drag-edge, a drag of files that reaches that edge is carried over: see DragRelay.

Clipboards flagged by password managers (x-kde-passwordManagerHint) are never sent.
Clipboard content and file names are never logged.

Deskbond's Extras window (a local addition to the patched Deskflow) can switch parts of
clipsync off: clipboard sync, file copy, drags and the progress panel, and picks when copied
files are sent (files_send: "paste" or "copy"). It saves the switches
in extras.json in Deskflow's config folder; the --peer end follows that file, applies it and
passes it on to the remote end, and reports how things are in the Extras window's status folder.
"""
import collections
import ctypes
import hashlib
import inspect
import json
import os
import re
import secrets
import shlex
import shutil
import signal
import socket
import stat
import struct
import subprocess
import sys
import threading
import time

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "hub"))  # -I leaves our own folders out
import config  # noqa: E402

PEER_NAME = config.load()["peer"]
MAGIC = b"CSY1"
MAX_FRAME = 64 * 1024 * 1024
MAX_SEND = 48 * 1024 * 1024
MB = 1024 * 1024
PNG = "image/png"
HTML = "text/html"
TEXT = "text"
TEXT_TARGETS = ["UTF8_STRING", "text/plain;charset=utf-8", "text/plain", "STRING", "TEXT", "COMPOUND_TEXT"]
GNOME_FILES = "x-special/gnome-copied-files"  # "copy" or "cut", then one file URI per line
URI_LIST = "text/uri-list"
SECRET_HINT = "x-kde-passwordManagerHint"
CLIP = Gdk.SELECTION_CLIPBOARD

STAGE_REL = ".cache/clipsync/files"  # relative to the home folder, on both machines
STAGE_ROOT = os.path.join(os.path.expanduser("~"), STAGE_REL)
STAGE_MAX_AGE = 3600  # seconds a cached copy is kept once it is off the clipboard
PROGRESS_EVERY = 250  # milliseconds between progress reports while files are copied
STATES = ("running", "done", "failed", "cancelled")
PASTE_KEY_WINDOW = 2.0  # seconds after Ctrl+V or Shift+Insert in which asking for waiting files is a paste
AUTO_PASTE_MAX_AGE = 15 * 60  # seconds after that paste in which files that arrive are still pasted for it

ROLE = "peer" if "--peer" in sys.argv else "remote"

EXTRAS_DIR = os.path.expanduser("~/.var/app/org.deskflow.deskflow/config/Deskflow")
EXTRAS_FILE = os.path.join(EXTRAS_DIR, "extras.json")
STATUS_DIR = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}",
                          "app/org.deskflow.deskflow/extras-status")
STATUS_FILE = os.path.join(STATUS_DIR, "clipsync.json")
# Deskflow.conf [log] file=: the Deskflow server writes 'switch from "A" to "B"' there at every crossing.
DESKFLOW_LOG = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}",
                            "app/org.deskflow.deskflow/deskflow.log")
DESKFLOW_CONF = os.path.join(EXTRAS_DIR, "Deskflow.conf")
SWITCH_RE = re.compile(r'switch from "[^"]*" to "([^"]*)"')
RELEASE_KEYS = os.path.join(ROOT, "bin/release-stuck-keys")  # used on the remote end
# The copy that is running or just ended, for the Laptops tab of the Island (deskbond).
PROGRESS_FILE = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}", "clipsync-progress.json")
FEATURES = ("clipboard", "files", "drag", "progress_panel", "auto_unstick")
CHOICES = {"files_send": ("paste", "copy")}  # the first value is the default
STATUS_EVERY = 10  # seconds between reports to the Extras window, which calls a report stale after 30


def log(msg):
    # On the remote end stderr goes back over SSH. Once that session is gone, writing to it fails,
    # and an error here must never stop a shutdown: that is how old copies used to linger.
    try:
        print(f"clipsync[{ROLE}]: {msg}", file=sys.stderr, flush=True)
    except (OSError, ValueError):
        try:
            sys.stderr = open(os.devnull, "w")
        except OSError:
            pass


DEBUG = os.environ.get("CLIPSYNC_DEBUG") == "1"


def debug(msg):
    if DEBUG:
        log(msg)


def digest(parts):
    h = hashlib.sha256()
    for name, data in parts:
        h.update(name.encode() + b"\0" + struct.pack(">I", len(data)) + data)
    return h.digest()


def human(n):
    if n < 1024:
        return f"{n} bytes"
    for unit in ("KB", "MB", "GB", "TB"):
        n /= 1024
        if n < 1024 or unit == "TB":
            return f"{n:.1f} {unit}" if n < 10 else f"{n:.0f} {unit}"


def describe(names, count=None):
    """“a”, “a” and “b”, or “a” and N more; count is the number of items when names is cut short."""
    count = len(names) if count is None else count
    if not names:
        return f"{count} items"
    if count == 1:
        return f"“{names[0]}”"
    if count == 2 and len(names) > 1:
        return f"“{names[0]}” and “{names[1]}”"
    return f"“{names[0]}” and {count - 1} more"


def duration(seconds):
    s = int(seconds + 0.5)
    if s < 60:
        return f"{max(s, 1)} s"
    if s < 600:
        return f"{s // 60} min {s % 60} s"
    if s < 3600:
        return f"{(s + 30) // 60} min"
    return f"{s // 3600} h {s % 3600 // 60} min"


def default_features():
    return dict(dict.fromkeys(FEATURES, True), **{key: values[0] for key, values in CHOICES.items()})


def read_features(current):
    """The switches saved by Deskbond's Extras window. A switch that was never saved is on; if
    the file can't be read, the switches stay as they are."""
    try:
        with open(EXTRAS_FILE, encoding="utf-8") as f:
            saved = json.load(f)
    except FileNotFoundError:
        return default_features()
    except (OSError, ValueError) as e:
        log(f"extras: could not read the switches, keeping them as they are: {e}")
        return dict(current)
    if not isinstance(saved, dict):
        log("extras: the switches file is not an object, keeping them as they are")
        return dict(current)
    result = {key: saved[key] if isinstance(saved.get(key), bool) else True for key in FEATURES}
    for key, values in CHOICES.items():
        result[key] = saved[key] if isinstance(saved.get(key), str) and saved[key] in values else values[0]
    return result


def deskflow_name():
    """This computer's name in Deskflow's screen layout (Deskflow.conf computerName)."""
    try:
        with open(DESKFLOW_CONF, encoding="utf-8") as f:
            for line in f:
                if line.startswith("computerName="):
                    return line.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    return socket.gethostname()


def clean_features(header):
    result = {key: header.get(key) is not False for key in FEATURES}
    for key, values in CHOICES.items():
        result[key] = header[key] if isinstance(header.get(key), str) and header[key] in values else values[0]
    return result


def write_json(path, data):
    """Write a small JSON file in one go, so a reader never sees half of it."""
    tmp = f"{path}.{os.getpid()}.tmp"
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, path)
    except OSError as e:
        debug(f"could not write {path}: {e}")
        try:
            os.unlink(tmp)
        except OSError:
            pass


def item_name(path):
    return os.path.basename(path.rstrip("/")) or path


def parse_gnome_files(data):
    """Parse x-special/gnome-copied-files: ("copy"|"cut", [uri, ...]) or None."""
    lines = [ln.rstrip("\r") for ln in data.decode("utf-8", "replace").split("\n")]
    if lines and lines[0] == "x-special/nautilus-clipboard":  # older Nautilus text form
        lines = lines[1:]
    if not lines or lines[0] not in ("copy", "cut"):
        return None
    return lines[0], [ln for ln in lines[1:] if ln]


def local_paths(uris):
    paths = []
    for uri in uris:
        path = Gio.File.new_for_uri(uri).get_path()  # None unless it is a local (or FUSE) file
        if path and path not in paths:
            paths.append(path)
    return paths


def measure_tree(paths, max_bytes, max_count):
    """Size up files to copy: (bytes, count, newest mtime, too_big, tar_bytes).

    tar_bytes estimates the size of the tar streams Transfer sends them in (one per
    folder): a 512-byte header per entry, one more header and the name for names over
    99 bytes, file data in 512-byte blocks, and a 1024-byte end rounded up to 10 KB.
    Transfer also runs this function on the other machine, so it may only use os and stat.
    """
    total = count = newest = 0
    groups = {}
    for top in paths:
        top = top.rstrip("/") or top
        stack = [(top, "./" + os.path.basename(top))]
        blocks = 0
        while stack:
            p, name = stack.pop()
            st = os.lstat(p)
            count += 1
            newest = max(newest, st.st_mtime_ns)
            size = len(os.fsencode(name))
            blocks += 1
            if stat.S_ISREG(st.st_mode):
                total += st.st_size
                blocks += (st.st_size + 511) // 512
            elif stat.S_ISDIR(st.st_mode):
                size += 1  # tar stores folders as "name/"
                with os.scandir(p) as entries:
                    stack.extend((e.path, name + "/" + e.name) for e in entries)
            if size > 99:
                blocks += 1 + (size + 512) // 512
            if total > max_bytes or count > max_count:
                return total, count, newest, True, None
        folder = os.path.dirname(top)
        groups[folder] = groups.get(folder, 0) + blocks
    tar = sum((b * 512 + 1024 + 10239) // 10240 * 10240 for b in groups.values())
    return total, count, newest, False, tar


def group_by_folder(paths):
    """[(folder, [name, ...]), ...] so each tar run reads from one folder."""
    groups = {}
    for p in paths:
        p = p.rstrip("/") or p
        groups.setdefault(os.path.dirname(p), []).append(os.path.basename(p))
    return list(groups.items())


def new_stage_id():
    return time.strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(3)


def clean_stages(keep):
    """Delete cached copies older than STAGE_MAX_AGE, except the folders in keep."""
    try:
        entries = list(os.scandir(STAGE_ROOT))
    except FileNotFoundError:
        return
    now = time.time()
    for e in entries:
        try:
            if e.path in keep or now - e.stat(follow_symlinks=False).st_mtime < STAGE_MAX_AGE:
                continue
        except OSError:
            continue
        shutil.rmtree(e.path, ignore_errors=True)
        log("removed an old cached copy")


class Notifier:
    """Desktop notifications over D-Bus; each tag reuses (replaces) its own notification."""

    def __init__(self):
        self.ids = {}
        self.bus = None

    def show(self, tag, summary, body, transient=False, icon="edit-paste"):
        log(f"notification: {summary}")
        try:
            if self.bus is None:
                self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            hints = {"transient": GLib.Variant("b", True)} if transient else {}
            reply = self.bus.call_sync(
                "org.freedesktop.Notifications", "/org/freedesktop/Notifications",
                "org.freedesktop.Notifications", "Notify",
                GLib.Variant("(susssasa{sv}i)", ("Clipboard sync", self.ids.get(tag, 0), icon, summary, body,
                                                 [], hints, -1)),
                GLib.VariantType("(u)"), Gio.DBusCallFlags.NONE, 2000, None)
            self.ids[tag] = reply.unpack()[0]
        except GLib.Error as e:
            log(f"could not show a notification: {e.message}")

    def close(self, tag):
        nid = self.ids.pop(tag, 0)
        if nid and self.bus is not None:
            try:
                self.bus.call_sync(
                    "org.freedesktop.Notifications", "/org/freedesktop/Notifications",
                    "org.freedesktop.Notifications", "CloseNotification", GLib.Variant("(u)", (nid,)),
                    None, Gio.DBusCallFlags.NONE, 2000, None)
            except GLib.Error:
                pass


def progress_info(h):
    """Check a "progress" message from the other side; returns the panel's view of it."""
    if h["state"] not in STATES or h["sender"] not in ("peer", "remote") or h["kind"] not in ("clip", "drag"):
        raise ValueError("bad progress message")
    total, error = h.get("total"), h.get("error")
    return {"id": str(h["id"]), "kind": h["kind"], "sender": h["sender"], "state": h["state"],
            "names": [str(n) for n in h["names"]][:2], "count": int(h["count"]),
            "done": int(h["done"]), "total": None if total is None else int(total),
            "rate": float(h.get("rate") or 0), "error": None if error is None else str(error)[:300]}


class ProgressPanel:
    """A small box in the bottom-right corner with a row for each file transfer.

    Both machines show it: the --peer end, which runs the transfers, updates its own panel
    and sends the same updates to the remote end. A row only appears once its transfer has
    run for SHOW_AFTER seconds, so quick copies never flash it, and it goes a little while
    after the transfer ends. The window never takes the keyboard focus.
    """

    SHOW_AFTER = 0.5
    LINGER = {"done": 2.5, "failed": 8.0, "cancelled": 1.5}  # seconds an ended row stays
    WIDTH = 360
    MARGIN = 16
    CSS = b"""
    .clipsync-progress-window { background-color: transparent; }
    .clipsync-progress { background-color: @theme_bg_color; color: @theme_fg_color;
                         border: 1px solid alpha(@theme_fg_color, 0.18); padding: 12px 10px 12px 14px; }
    .clipsync-progress.rounded { border-radius: 12px; }
    .clipsync-progress-title { font-weight: bold; }
    .clipsync-progress-detail { font-size: smaller; }
    .clipsync-progress progressbar progress, .clipsync-progress progressbar trough { min-height: 6px; }
    """

    def __init__(self, on_cancel):
        self.on_cancel = on_cancel  # called with the id of a running transfer
        self.rows = {}  # id -> row
        self.ended = collections.deque(maxlen=50)  # ids already gone, so a late update can't bring them back
        self.win = self.box = None
        self.enabled = True

    def set_enabled(self, on):
        """Switched in Deskbond's Extras window. Off: no panel at all; transfers carry on."""
        self.enabled = on
        if not on:
            for tid in list(self.rows):
                self.drop(tid)

    def ensure_window(self):
        if self.win is not None:
            return
        provider = Gtk.CssProvider()
        provider.load_from_data(self.CSS)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), provider,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.win = Gtk.Window(type=Gtk.WindowType.POPUP)
        self.win.set_accept_focus(False)
        self.win.set_size_request(self.WIDTH, -1)
        self.win.get_style_context().add_class("clipsync-progress-window")
        screen = self.win.get_screen()
        rounded = screen.is_composited() and screen.get_rgba_visual() is not None
        if rounded:  # transparent corners need a compositor
            self.win.set_visual(screen.get_rgba_visual())
            self.win.set_app_paintable(True)
            self.win.connect("draw", self.on_draw)
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self.box.get_style_context().add_class("clipsync-progress")
        if rounded:
            self.box.get_style_context().add_class("rounded")
        self.win.add(self.box)
        self.box.show()

    @staticmethod
    def on_draw(_win, cr):
        cr.set_operator(0)  # CAIRO_OPERATOR_CLEAR, so only the rounded box shows
        cr.paint()
        cr.set_operator(2)  # CAIRO_OPERATOR_OVER for the children
        return False

    def update(self, info):
        if not self.enabled:
            return
        tid = info["id"]
        row = self.rows.get(tid)
        if row is None:
            if info["state"] != "running" or tid in self.ended:
                return  # it ended before it was worth showing
            row = self.rows[tid] = {"id": tid, "widgets": None, "remove_timer": None}
            row["show_timer"] = GLib.timeout_add(int(self.SHOW_AFTER * 1000), self.show_row, tid)
        row["info"] = info
        if info["state"] != "running":
            if row["widgets"] is None:
                self.drop(tid)
                return
            if row["remove_timer"] is None:
                row["remove_timer"] = GLib.timeout_add(int(self.LINGER[info["state"]] * 1000), self.expire, tid)
        if row["widgets"] is not None:
            self.render(row)

    def mark_pasted(self, tid):
        row = self.rows.get(tid)
        if row is not None and row["info"]["state"] == "done":
            row["info"] = dict(row["info"], pasted=True)
            if row["widgets"] is not None:
                self.render(row)

    def show_row(self, tid):
        row = self.rows.get(tid)
        if row is None:
            return False
        row["show_timer"] = None
        if row["info"]["state"] != "running":
            self.drop(tid)
            return False
        self.ensure_window()
        w = {}
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        top = Gtk.Box(spacing=8)
        w["icon"] = Gtk.Image()
        w["title"] = Gtk.Label(xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END)
        w["title"].get_style_context().add_class("clipsync-progress-title")
        w["button"] = Gtk.Button.new_from_icon_name("window-close-symbolic", Gtk.IconSize.MENU)
        w["button"].set_relief(Gtk.ReliefStyle.NONE)
        w["button"].set_can_focus(False)
        w["button"].connect("clicked", self.on_button, tid)
        top.pack_start(w["icon"], False, False, 0)
        top.pack_start(w["title"], True, True, 0)
        top.pack_end(w["button"], False, False, 0)
        w["names"] = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.MIDDLE)
        w["bar"] = Gtk.ProgressBar()
        w["bar"].set_pulse_step(0.08)
        w["detail"] = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
        w["detail"].get_style_context().add_class("clipsync-progress-detail")
        w["detail"].get_style_context().add_class("dim-label")
        for child in (top, w["names"], w["bar"], w["detail"]):
            outer.pack_start(child, False, False, 0)
        w["outer"] = outer
        row["widgets"] = w
        self.box.pack_start(outer, False, False, 0)
        outer.show_all()
        self.render(row)
        self.place()
        self.win.show()
        return False

    def render(self, row):
        info, w = row["info"], row["widgets"]
        state, sending = info["state"], info["sender"] == ROLE
        w["icon"].set_from_icon_name("document-send-symbolic" if sending else "folder-download-symbolic",
                                     Gtk.IconSize.MENU)
        if state == "failed":
            w["title"].set_text("Couldn't copy to the other laptop" if sending
                                else "Couldn't copy from the other laptop")
        else:
            w["title"].set_text("Sending to the other laptop" if sending else "Receiving from the other laptop")
        w["names"].set_text(describe(info["names"], info["count"]))
        done, total, rate = info["done"], info["total"], info["rate"]
        w["button"].set_tooltip_text("Cancel" if state == "running" else "Close")
        w["detail"].set_tooltip_text(None)
        if state == "running":
            if total is None:
                w["bar"].pulse()
                text = f"{human(done)} so far"
            else:
                w["bar"].set_fraction(done / total if total else 0.0)
                text = f"{human(done)} of {human(total)}"
            if rate > 0:
                text += f" · {human(rate)}/s"
                if total is not None:
                    text += f" · {duration(max(total - done, 0) / rate)} left"
        elif state == "done":
            w["bar"].set_fraction(1.0)
            if info["kind"] == "drag":
                text = "Done"
            elif info.get("pasted"):
                text = "Pasted on the other laptop" if sending else "Pasted"
            else:
                text = "Ready to paste on the other laptop" if sending else "Ready to paste — Ctrl+V"
        elif state == "failed":
            text = (info["error"] or "The copy failed").splitlines()[0]
            w["detail"].set_tooltip_text(info["error"])
        else:
            text = info["error"] or "Cancelled"
        w["detail"].set_text(text)

    def on_button(self, _button, tid):
        row = self.rows.get(tid)
        if row is None:
            return
        if row["info"]["state"] == "running":
            self.on_cancel(tid)
        else:
            self.drop(tid)

    def expire(self, tid):
        row = self.rows.get(tid)
        if row is not None:
            row["remove_timer"] = None  # this timer is ending
        return self.drop(tid)

    def drop(self, tid):
        row = self.rows.pop(tid, None)
        self.ended.append(tid)
        if row is None:
            return False
        for timer in ("show_timer", "remove_timer"):
            if row.get(timer):
                GLib.source_remove(row[timer])
        if row["widgets"] is not None:
            row["widgets"]["outer"].destroy()
            if any(r["widgets"] for r in self.rows.values()):
                self.place()
            else:
                self.win.hide()
        return False

    def place(self):
        """Size the window to its rows and put it in the bottom-right corner of the primary screen."""
        _min, nat = self.win.get_preferred_size()
        height = max(nat.height, 1)
        self.win.resize(self.WIDTH, height)
        display = Gdk.Display.get_default()
        monitor = display.get_primary_monitor() or display.get_monitor(0)
        area = monitor.get_workarea()
        self.win.move(area.x + area.width - self.WIDTH - self.MARGIN, area.y + area.height - height - self.MARGIN)


class Cancelled(Exception):
    pass


class Transfer:
    """Copy files to or from the remote machine with tar over SSH, in a worker thread.

    pull: remote paths -> ~/.cache/clipsync/files/ID/K/ here.
    push: local paths  -> ~/.cache/clipsync/files/ID/K/ on the remote machine.

    kind is "clip" for a copy and paste, "drag" for a drag carried across. tar_total is
    measure_tree's estimate of the tar bytes; when it is not given, the files are measured
    while they are copied, and progress has no total until then.
    """

    def __init__(self, sync, direction, op, paths, total, has_text, remote_seq,
                 done=None, limit=None, kind="clip", tar_total=None):
        self.sync, self.direction, self.op = sync, direction, op
        self.paths, self.total, self.has_text = paths, total, has_text
        self.remote_seq = remote_seq
        self.done = done or sync.transfer_done  # called as done(transfer, error) on the main thread
        self.limit = limit  # stop with an error once more than this many bytes have gone through
        self.kind, self.tar_total = kind, tar_total
        self.token = None  # paste mode: the announcement a paste asked for
        self.id = secrets.token_hex(4)
        self.names = [item_name(p) for p in paths]
        self.stage_id = new_stage_id()
        self.groups = group_by_folder(paths)
        self.items = []  # paths of the copied items, relative to the stage folder
        self.sent = 0
        self.samples = collections.deque()  # (time, bytes sent), for the rate
        self.started = time.monotonic()
        self.cancelled = False
        self.user_cancelled = False  # cancelled with the progress panel's button
        self.procs = []
        self.measure_proc = None
        self.lock = threading.Lock()
        threading.Thread(target=self.run, daemon=True).start()

    @property
    def local_stage(self):
        return os.path.join(STAGE_ROOT, self.stage_id)

    def cancel(self):
        with self.lock:
            self.cancelled = True
            for p in self.procs + [self.measure_proc]:
                if p is not None and p.poll() is None:
                    p.kill()

    def measure(self):
        """Find the total size (worker thread, alongside the copy), for the progress bar."""
        try:
            if self.direction == "push":
                result = measure_tree(self.paths, float("inf"), float("inf"))
                total, tar = result[0], result[4]
            else:
                with self.lock:
                    if self.cancelled:
                        return
                    self.measure_proc = subprocess.Popen(
                        self.sync.ssh + [f"/usr/bin/python3 -I -c {shlex.quote(remote_measure_source())} "
                                         + " ".join(shlex.quote(p) for p in self.paths)],
                        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                out, _ = self.measure_proc.communicate(timeout=120)
                if self.measure_proc.returncode != 0:
                    raise RuntimeError(f"exit code {self.measure_proc.returncode}")
                total, tar = (int(v) for v in json.loads(out))
        except Exception as e:  # noqa: BLE001 - without a total the bar just pulses
            if not self.cancelled:
                log(f"could not measure the files being copied ({type(e).__name__}: {e})")
            return
        self.total, self.tar_total = total, tar

    def snapshot(self, state="running", error=None):
        """Progress for the panels on both machines (main thread)."""
        now, sent, total, tar = time.monotonic(), self.sent, self.total, self.tar_total
        self.samples.append((now, sent))
        while len(self.samples) > 2 and now - self.samples[1][0] >= 2.0:
            self.samples.popleft()
        then, before = self.samples[0]
        rate = (sent - before) / (now - then) if now - then >= 0.5 else 0.0
        if tar:
            # tar adds headers and padding: show the share of the stream as a share of the files.
            fraction = 1.0 if state == "done" else min(sent / tar, 0.99)
            done, rate = int(fraction * total), rate * total / tar
        else:
            done, total = sent, None
        return {"id": self.id, "kind": self.kind, "sender": "peer" if self.direction == "push" else "remote",
                "names": self.names[:2], "count": len(self.names), "done": done, "total": total,
                "rate": int(rate), "state": state, "error": error}

    def run(self):
        q = shlex.quote
        if self.tar_total is None:
            threading.Thread(target=self.measure, daemon=True).start()
        try:
            for k, (folder, names) in enumerate(self.groups):
                members = ["./" + n for n in names]
                if self.direction == "pull":
                    dest = os.path.join(self.local_stage, str(k))
                    os.makedirs(dest, exist_ok=True)
                    src = self.sync.ssh + [f"tar -cf - -C {q(folder)} " + " ".join(q(m) for m in members)]
                    dst = ["tar", "-xf", "-", "-C", dest]
                else:
                    rel = f"{STAGE_REL}/{self.stage_id}/{k}"
                    src = ["tar", "-cf", "-", "-C", folder] + members
                    dst = self.sync.ssh + [f"mkdir -p {q(rel)} && tar -xf - -C {q(rel)}"]
                self.pipe(src, dst)
                self.items += [f"{k}/{n}" for n in names]
            error = None
        except Cancelled:
            error = Cancelled()
        except Exception as e:  # noqa: BLE001 - report every failure to the user
            error = e
        with self.lock:
            if self.measure_proc is not None and self.measure_proc.poll() is None:
                self.measure_proc.kill()  # no use for a total any more
        GLib.idle_add(self.done, self, error)

    def pipe(self, src_cmd, dst_cmd):
        with self.lock:
            if self.cancelled:
                raise Cancelled()
            src = subprocess.Popen(src_cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE)
            dst = subprocess.Popen(dst_cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.PIPE)
            self.procs = [src, dst]
        errors = {}

        def drain(name, stream):
            errors[name] = stream.read()

        readers = [threading.Thread(target=drain, args=(n, p.stderr), daemon=True)
                   for n, p in (("src", src), ("dst", dst))]
        for t in readers:
            t.start()
        try:
            while True:
                chunk = src.stdout.read1(1 << 20)
                if not chunk:
                    break
                dst.stdin.write(chunk)
                self.sent += len(chunk)
                if self.limit is not None and self.sent > self.limit:
                    src.kill()
                    dst.kill()
                    break
        except (BrokenPipeError, ValueError):
            src.kill()  # the receiving side stopped; its exit status says why
        finally:
            try:
                dst.stdin.close()
            except OSError:
                pass
        src.wait()
        dst.wait()
        for t in readers:
            t.join(5)
        if self.cancelled:
            raise Cancelled()
        if self.limit is not None and self.sent > self.limit:
            raise RuntimeError(f"bigger than {human(self.limit)}, too much to carry across")
        # tar exits 1 when a file changed while it was read; the copy is still complete.
        if src.returncode not in (0, 1) or dst.returncode != 0:
            log(f"transfer failed (exit codes {src.returncode}/{dst.returncode})")
            msg = (errors.get("dst") or errors.get("src") or b"").decode("utf-8", "replace")
            lines = [ln.removeprefix("tar: ").strip() for ln in msg.splitlines()
                     if ln.strip() and "Exiting with failure status" not in ln]
            raise RuntimeError(lines[0] if lines else "the copy stopped unexpectedly")


_REMOTE_MEASURE = None


def remote_measure_source():
    """A python3 -c script that runs measure_tree on the other machine and prints [bytes, tar]."""
    global _REMOTE_MEASURE
    if _REMOTE_MEASURE is None:
        _REMOTE_MEASURE = ("import json, os, stat, sys\n" + inspect.getsource(measure_tree)
                           + "r = measure_tree(sys.argv[1:], float('inf'), float('inf'))\n"
                           + "print(json.dumps([r[0], r[4]]))\n")
    return _REMOTE_MEASURE


class ClipSync:
    def __init__(self, rfd, wfd, ssh, max_bytes, max_count):
        self.rfd, self.wfd = rfd, wfd
        self.ssh = ssh  # SSH command prefix for file transfers (peer end only)
        self.max_bytes, self.max_count = max_bytes, max_count
        self.buf = bytearray()
        self.served = {}
        self.served_files = None  # (op, paths, uris, has_text) while we offer files
        self.served_stage = None
        self.last_hash = None
        self.offered_seq = None  # remote end: local_seq of the last files_offer
        self.reading = False
        self.timer = None
        self.ready = False
        self.local_seq = 0  # bumped whenever another app takes the clipboard here
        self.remote_seq = 0  # the other side's latest local_seq (peer end)
        self.measure_gen = 0
        self.transfer = None
        self.drag = None  # DragRelay, when --drag-edge is given
        self.notifier = Notifier()
        self.control = None  # remote end: socket for second-screen's requests
        self.closing = False
        self.panel = ProgressPanel(self.panel_cancel)
        self.progress_timer = None
        self.features = default_features()  # switches from Deskbond's Extras window
        self.announced = None  # paste mode: files copied here, for when the other side asks for them
        self.waiting = None  # paste mode: files copied over there, offered here before they are fetched
        self.auto_paste = None  # the paste that asked for the waiting files: {"token", "window", "time"}
        self.keys = None  # PasteKeys, while files wait here
        self.x11 = None  # X11, made when first needed (None after it failed)
        self.x11_failed = False
        self.remote_features = None  # peer end: what the remote end last said it applied
        self.home_name = None  # peer end beside the Deskflow server: our name in Deskflow's layout
        self.switch_log = None  # (inode, offset) read so far in Deskflow's log
        self.cursor_home = True
        self.unstick_gen = 0
        self.features_timer = None
        self.features_monitor = None

        self.clipboard = Gtk.Clipboard.get(CLIP)
        self.clipboard.connect("owner-change", self.on_owner_change)
        self.owner = Gtk.Invisible()
        self.owner.realize()
        self.owner.connect("selection-get", self.on_selection_get)
        self.owner.connect("selection-clear-event", self.on_selection_clear)

        GLib.io_add_watch(rfd, GLib.PRIORITY_DEFAULT, GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR, self.on_input)
        # Ignore clipboard events right after start, so the two sides never swap clipboards on connect.
        GLib.timeout_add(1000, self.set_ready)
        self.clean()
        GLib.timeout_add_seconds(600, self.clean)

    def set_ready(self):
        self.ready = True
        return False

    # ---- switches from Deskbond's Extras window ----
    def watch_features(self):
        """Peer end: follow extras.json, apply it here and pass it on to the remote end."""
        self.apply_features(read_features(self.features))
        self.send_frame({"type": "features", **self.features})
        self.follow_features()
        self.write_status()
        GLib.timeout_add_seconds(STATUS_EVERY, self.write_status)

    def follow_features(self):
        """Watch Deskflow's config folder for changes to the switches. If it isn't there (Deskflow
        not installed yet), this is tried again with every status report."""
        if self.features_monitor is not None or not os.path.isdir(EXTRAS_DIR):
            return
        try:
            self.features_monitor = Gio.File.new_for_path(EXTRAS_DIR).monitor_directory(
                Gio.FileMonitorFlags.WATCH_MOVES, None)
        except GLib.Error as e:
            log(f"extras: not following the switches: {e.message}")
            return
        self.features_monitor.connect("changed", self.on_features_file)
        self.reload_features()  # it may have been written before we watched

    def on_features_file(self, _monitor, file, other, _event):
        names = {f.get_basename() for f in (file, other) if f is not None}
        if os.path.basename(EXTRAS_FILE) not in names:
            return
        if self.features_timer:
            GLib.source_remove(self.features_timer)
        self.features_timer = GLib.timeout_add(200, self.reload_features)

    def reload_features(self):
        self.features_timer = None
        new = read_features(self.features)
        if new != self.features:
            self.apply_features(new)
            self.send_frame({"type": "features", **self.features})
            self.write_status()
        return False

    def apply_features(self, new):
        old, self.features = self.features, dict(new)
        if old == self.features:
            return
        log("switches: " + ", ".join(f"{k} {'on' if v is True else 'off' if v is False else v}"
                                     for k, v in self.features.items()))
        if old["files"] and not self.features["files"] and self.transfer:
            self.cancel_transfer("file copy was turned off")
        if old["drag"] and not self.features["drag"] and self.drag:
            self.drag.turned_off()
        self.panel.set_enabled(self.features["progress_panel"])

    def write_status(self):
        """Peer end: tell Deskbond's Extras window how each switch stands."""
        if self.closing:
            return False
        self.follow_features()
        rows = {}
        for key in FEATURES:
            on = self.features[key]
            problem = False
            if key == "drag" and self.drag is None:
                text = "Not set up (no --drag-edge)"
            elif key == "auto_unstick" and self.home_name is None:
                text = "Not set up (no --deskflow-server)"
            elif key == "auto_unstick" and on and not os.path.exists(DESKFLOW_LOG):
                text, problem = "Deskflow isn't writing its log file, so this can't see the cursor come back", True
            elif self.remote_features is None:
                text = ("On" if on else "Off") + f", but {PEER_NAME} isn't connected"
            elif self.remote_features.get(key) != on:
                text = "Switching…"
            else:
                text = "On" if on else "Off"
            rows[key] = {"text": text, "problem": problem}
        write_json(STATUS_FILE, {"updated": time.time(), "connected": self.remote_features is not None, "rows": rows})
        return True

    # ---- auto unstick: the peer end sits beside the Deskflow server ----
    def watch_switches(self):
        """Follow Deskflow's log. When the cursor comes back here, the remote end releases keys that
        Deskflow's virtual keyboard left held down there (a stuck Alt turns every click into a window move)."""
        self.home_name = deskflow_name()
        GLib.timeout_add(500, self.read_switches)

    def read_switches(self):
        if self.closing:
            return False
        try:
            st = os.stat(DESKFLOW_LOG)
        except OSError:
            self.switch_log = (None, 0)  # when it appears, it is read from the top
            return True
        if self.switch_log is None:
            self.switch_log = (st.st_ino, st.st_size)  # at start: only crossings from now on
        elif self.switch_log[0] != st.st_ino or st.st_size < self.switch_log[1]:
            self.switch_log = (st.st_ino, 0)  # a new log, or Deskflow rotated it at 1 MB
        ino, offset = self.switch_log
        if st.st_size <= offset:
            return True
        try:
            with open(DESKFLOW_LOG, "rb") as f:
                f.seek(offset)
                chunk = f.read(min(st.st_size - offset, 1 << 20))
        except OSError:
            return True
        whole = chunk[:chunk.rfind(b"\n") + 1]  # a line still being written is read next time
        self.switch_log = (ino, offset + len(whole))
        found = SWITCH_RE.findall(whole.decode("utf-8", "replace"))
        if found:
            self.cursor_home = found[-1] == self.home_name
            self.unstick_gen += 1
            if self.cursor_home:
                for delay in (300, 2000):  # again later, for key presses Deskflow was still delivering
                    GLib.timeout_add(delay, self.send_unstick, self.unstick_gen)
        return True

    def send_unstick(self, gen):
        self.read_switches()  # the cursor may have just gone back over
        if gen == self.unstick_gen and self.cursor_home and self.features["auto_unstick"]:
            self.send_frame({"type": "release_keys"})
        return False

    def release_stuck_keys(self):
        """Remote end: the cursor is back on the other laptop, so no key should be held down here."""
        try:
            proc = subprocess.Popen([RELEASE_KEYS], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, start_new_session=True)
        except OSError as e:
            log(f"auto unstick: could not run {RELEASE_KEYS}: {e.strerror or e}")
            return

        def done(_pid, _status):
            with proc.stdout:
                out = proc.stdout.read().decode("utf-8", "replace").strip()
            if out.startswith("Released"):
                log(f"auto unstick: {out}")
            else:
                debug(f"auto unstick: {out}")

        GLib.child_watch_add(GLib.PRIORITY_DEFAULT, proc.pid, done)

    # ---- second-screen requests (remote end) ----
    def open_control(self):
        """Listen for second-screen on this machine asking the other one to start a screen session."""
        try:
            os.unlink(CONTROL_SOCKET)
        except FileNotFoundError:
            pass
        try:
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            sock.bind(CONTROL_SOCKET)
            os.chmod(CONTROL_SOCKET, 0o600)
            sock.listen(4)
        except OSError as e:
            log(f"second-screen requests off: {e.strerror or e}")
            return
        self.control = sock
        self.control_ino = os.stat(CONTROL_SOCKET).st_ino
        GLib.io_add_watch(sock.fileno(), GLib.PRIORITY_DEFAULT, GLib.IO_IN, self.on_control)

    def on_control(self, _fd, _cond):
        try:
            conn, _addr = self.control.accept()
        except OSError:
            return True
        with conn:
            try:
                conn.settimeout(2)
                req = json.loads(conn.recv(4096).decode("utf-8", "replace").strip() or "{}")
                action = req.get("screen") if isinstance(req, dict) else None
                if action not in SCREEN_ACTIONS:
                    reply = "unknown request"
                elif self.send_frame({"type": "screen", "action": action}):
                    log(f"screen: asked the other laptop for {action}")
                    reply = "ok"
                else:
                    reply = "not connected"
                conn.sendall(reply.encode() + b"\n")
            except (OSError, ValueError):
                pass
        return True

    def run_second_screen(self, action):
        """Peer end: start second-screen for a request from the other laptop, in its own systemd
        unit so it is not stopped along with clipsync."""
        cmd = ["systemd-run", "--user", "--collect", "--quiet", "--", SECOND_SCREEN, "from-peer", *action.split()]
        try:
            proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    start_new_session=True)
        except OSError as e:
            log(f"screen: could not start second-screen: {e.strerror or e}")
            return

        def started(_pid, status):
            if os.waitstatus_to_exitcode(status) == 0:
                log(f"screen: started {action} for the other laptop")
            else:
                log(f"screen: could not start second-screen {action} (systemd-run failed)")
                self.send_frame({"type": "notify", "tag": "screen", "summary": "Couldn't start the screen",
                                 "body": "The other laptop could not start second-screen.", "transient": False,
                                 "icon": "dialog-warning"})

        GLib.child_watch_add(GLib.PRIORITY_DEFAULT, proc.pid, started)

    def clean(self):
        keep = {self.served_stage}
        for t in (self.transfer, self.drag and self.drag.transfer):
            if t and t.direction == "pull":
                keep.add(t.local_stage)
        clean_stages(keep)
        return True

    def shutdown(self):
        # Runs once; whatever a cleanup step does, the main loop still ends.
        if self.closing:
            return False
        self.closing = True
        try:
            if self.control is not None:
                self.control.close()
                self.control = None
                try:
                    # Only our own socket: a newer clipsync may already have taken over the path.
                    if os.stat(CONTROL_SOCKET).st_ino == self.control_ino:
                        os.unlink(CONTROL_SOCKET)
                except OSError:
                    pass
            if self.drag:
                self.drag.stop()
            self.stop_keys()
            if self.transfer:
                self.transfer.cancel()
                self.transfer = None
            if ROLE == "peer":
                # systemd starts us again soon after a lost connection; until then (and for 30 s
                # after a real stop, when the report goes stale) the Extras window says why.
                write_json(STATUS_FILE, {"updated": time.time(), "rows": {
                    key: {"text": f"Not connected to {PEER_NAME}", "problem": False} for key in FEATURES}})
        except Exception as e:  # noqa: BLE001 - nothing may keep us from quitting
            log(f"cleanup on exit failed: {type(e).__name__}: {e}")
        finally:
            Gtk.main_quit()
        return False

    # ---- local clipboard changed -> send ----
    def we_own_clipboard(self):
        win = Gdk.selection_owner_get(CLIP)
        return win is not None and win == self.owner.get_window()

    def on_owner_change(self, _clipboard, _event):
        if not self.ready or self.we_own_clipboard():
            return
        self.local_seq += 1
        self.auto_paste = None
        self.cancel_transfer()  # the newest copy wins
        if ROLE == "remote":
            # Even a change that is never sent (a password, say) must stop a transfer that is
            # still heading here, and keep older files from landing on top of it.
            self.send_frame({"type": "changed", "seq": self.local_seq})
        if self.timer:
            GLib.source_remove(self.timer)
        self.timer = GLib.timeout_add(150, self.read_and_send)

    def read_and_send(self):
        self.timer = None
        if self.reading:
            self.timer = GLib.timeout_add(150, self.read_and_send)
            return False
        if self.we_own_clipboard():
            return False
        if not (self.features["clipboard"] or self.features["files"]):
            return False  # both switched off: don't even read it
        self.reading = True
        try:
            kind, content = self.read_clipboard()
        finally:
            self.reading = False
        if kind == "files":
            if self.features["files"]:
                self.measure_files(*content)
            else:
                log("copied files not sent: file copy is switched off")
        elif kind == "parts":
            if self.features["clipboard"]:
                self.send_parts(content)
            else:
                debug("clipboard not sent: clipboard sync is switched off")
        return False

    def read_clipboard(self):
        ok, atoms = self.clipboard.wait_for_targets()
        if not ok or not atoms:
            return None, None
        names = {a.name() for a in atoms}
        if SECRET_HINT in names:
            log("skipped a clipboard marked secret by a password manager")
            return None, None
        has_text = bool(names.intersection(TEXT_TARGETS))

        # Files from a file manager. A plain URI list only counts when there is no image,
        # because some apps offer an image together with the address of its file.
        files = None
        if GNOME_FILES in names:
            sd = self.clipboard.wait_for_contents(Gdk.Atom.intern(GNOME_FILES, False))
            data = sd.get_data() if sd is not None else None
            files = parse_gnome_files(bytes(data)) if data else None
        if files is None and URI_LIST in names and PNG not in names:
            uris = self.clipboard.wait_for_uris()
            files = ("copy", list(uris)) if uris else None
        if files:
            paths = local_paths(files[1])
            if paths:
                return "files", (files[0], paths, has_text)

        parts = []
        for target in (PNG, HTML):
            if target in names:
                sd = self.clipboard.wait_for_contents(Gdk.Atom.intern(target, False))
                data = sd.get_data() if sd is not None else None
                if data:
                    parts.append((target, bytes(data)))
        if has_text:
            text = self.clipboard.wait_for_text()
            if text:
                parts.append((TEXT, text.encode("utf-8")))
        return "parts", parts

    def send_parts(self, parts):
        if not parts:
            return
        h = digest(parts)
        if h == self.last_hash:
            return
        size = sum(len(d) for _, d in parts)
        if size > MAX_SEND:
            log(f"skipped a {size // 1024} KB clipboard (over the {MAX_SEND // MB} MB limit)")
            return
        self.last_hash = h
        self.announced = None
        if self.send_frame({"parts": [[n, len(d)] for n, d in parts]}, [d for _, d in parts]):
            log("sent " + ", ".join(f"{n} ({len(d) // 1024 or 1} KB)" for n, d in parts))

    def measure_files(self, op, paths, has_text):
        """Size up copied files in a thread (folders can be big), then offer or push them."""
        self.measure_gen += 1
        gen = self.measure_gen

        def work():
            try:
                result = measure_tree(paths, self.max_bytes, self.max_count)
                error = None
            except OSError as e:
                result, error = None, e.strerror or str(e)
            GLib.idle_add(self.files_measured, gen, op, paths, has_text, result, error)

        threading.Thread(target=work, daemon=True).start()

    def files_measured(self, gen, op, paths, has_text, result, error):
        if gen != self.measure_gen or self.we_own_clipboard():
            return False  # a newer copy came along
        names = [item_name(p) for p in paths]
        if error:
            log(f"could not read the copied files: {error}")
            self.notifier.show("files", "Files not sent to the other laptop",
                               f"{describe(names)} could not be read: {error}", icon="dialog-warning")
            return False
        total, count, newest, too_big, tar = result
        if too_big:
            limit = (f"more than {self.max_count:,} files and folders" if count > self.max_count
                     else f"bigger than {human(self.max_bytes)}")
            log(f"skipped {len(paths)} copied item(s): {limit}")
            self.notifier.show("files", "Files not sent to the other laptop",
                               f"{describe(names)} is {limit}, too much to send through the clipboard.",
                               icon="dialog-information")
            return False
        h = hashlib.sha256(json.dumps([op, paths, total, count, newest]).encode()).digest()
        if h == self.last_hash:
            return False
        self.last_hash = h
        log(f"copied {len(paths)} item(s), {count} file(s) and folder(s), {human(total)}")
        if self.features["files_send"] == "paste":
            self.announce(op, paths, total, has_text, tar)
            return False
        self.announced = None
        if ROLE == "remote":
            self.offered_seq = self.local_seq
            self.send_frame({"type": "files_offer", "op": op, "paths": paths, "bytes": total, "tar": tar,
                             "text": has_text, "seq": self.local_seq})
        else:
            self.start_transfer("push", op, paths, total, has_text, tar)
        return False

    def announce(self, op, paths, total, has_text, tar):
        """Paste mode: tell the other side which files are on the clipboard here. They are copied
        over only when it asks for them, for a paste over there (see send_announced)."""
        token = secrets.token_hex(8)
        self.announced = {"token": token, "op": op, "paths": paths, "total": total, "text": has_text, "tar": tar}
        header = {"type": "files_waiting", "token": token, "op": op, "paths": paths, "bytes": total, "tar": tar,
                  "text": has_text}
        if ROLE == "remote":
            self.offered_seq = header["seq"] = self.local_seq
        self.send_frame(header)

    def send_frame(self, header, blobs=()):
        header = json.dumps(header).encode()
        body = struct.pack(">I", len(header)) + header + b"".join(blobs)
        if len(body) > MAX_FRAME:
            log("skipped a message that is too large to send")
            return False
        frame = MAGIC + struct.pack(">I", len(body)) + body
        try:
            view = memoryview(frame)
            while view:
                n = os.write(self.wfd, view)
                view = view[n:]
        except OSError as e:
            log(f"connection lost while sending: {e}")
            self.shutdown()
            return False
        return True

    # ---- file transfers (peer end) ----
    def start_transfer(self, direction, op, paths, total, has_text, tar_total=None, token=None):
        self.cancel_transfer()
        self.transfer = Transfer(self, direction, op, paths, total, has_text, self.remote_seq,
                                 tar_total=tar_total)
        self.transfer.token = token
        log(f"{direction}: started, {human(total)}")
        self.track(self.transfer)

    def cancel_transfer(self, why="cancelled by a newer copy"):
        t, self.transfer = self.transfer, None
        if t:
            t.cancel()
            log(f"{t.direction}: {why}")
            self.report(t, "cancelled")
            self.forget_sent(t)
            self.fetch_ended(t)

    def forget_sent(self, t):
        """Files that never arrived may be copied again: don't skip them as already sent."""
        if t.direction == "push":
            self.last_hash = None

    # ---- progress on both machines (transfers run on the peer end) ----
    def track(self, t):
        self.report(t)
        if self.progress_timer is None:
            self.progress_timer = GLib.timeout_add(PROGRESS_EVERY, self.progress_tick)

    def progress_tick(self):
        active = [t for t in (self.transfer, self.drag and self.drag.transfer) if t]
        for t in active:
            self.report(t)
        if not active:
            self.progress_timer = None
        return bool(active)

    def report(self, t, state="running", error=None):
        info = t.snapshot(state, error)
        self.panel.update(info)
        self.send_frame(dict(info, type="progress"))
        if ROLE == "peer":
            write_json(PROGRESS_FILE, dict(info, at=time.time()))

    def panel_cancel(self, transfer_id):
        if ROLE == "remote":
            self.send_frame({"type": "progress_cancel", "id": transfer_id})
        else:
            self.cancel_by_id(transfer_id)

    def cancel_by_id(self, transfer_id):
        if self.transfer and self.transfer.id == transfer_id:
            self.cancel_transfer("cancelled from the progress panel")
        elif self.drag and self.drag.transfer and self.drag.transfer.id == transfer_id:
            self.drag.cancel_transfer()

    def notice(self, t, summary, body="", transient=True, icon="edit-paste"):
        """Show (or with summary None, close) a transfer notification on the receiving machine."""
        if t.direction == "pull":
            if summary is None:
                self.notifier.close("transfer")
            else:
                self.notifier.show("transfer", summary, body, transient, icon)
        else:
            self.send_frame({"type": "notify", "tag": "transfer", "summary": summary, "body": body,
                             "transient": transient, "icon": icon})

    def transfer_done(self, t, error):
        if t is not self.transfer:
            if t.direction == "pull":
                shutil.rmtree(t.local_stage, ignore_errors=True)
            return False  # cancelled
        self.transfer = None
        if error:
            if t.direction == "pull":
                shutil.rmtree(t.local_stage, ignore_errors=True)
            self.forget_sent(t)
            self.fetch_ended(t)
            if isinstance(error, Cancelled):
                self.report(t, "cancelled")
                return False
            log(f"{t.direction}: failed")
            self.report(t, "failed", str(error)[:300])
            self.notice(t, "Couldn't copy files from the other laptop", f"{describe(t.names)}: {error}",
                        transient=False, icon="dialog-warning")
            return False
        log(f"{t.direction}: done, {human(t.sent)} in {time.monotonic() - t.started:.1f} s")
        if t.direction == "pull":
            self.serve_files(t.op, [os.path.join(t.local_stage, i) for i in t.items], t.has_text, t.local_stage,
                             t.token, t.id)
        else:
            self.send_frame({"type": "files_ready", "op": t.op, "stage": f"{STAGE_REL}/{t.stage_id}",
                             "items": t.items, "text": t.has_text, "seq": t.remote_seq, "token": t.token,
                             "id": t.id})
        self.report(t, "done")
        return False

    # ---- remote clipboard arrived -> serve it locally ----
    def on_input(self, fd, cond):
        try:
            chunk = os.read(fd, 1 << 20)
        except OSError:
            chunk = b""
        if not chunk:
            log("peer closed the connection")
            self.shutdown()
            return False
        self.buf += chunk
        while len(self.buf) >= 8:
            if self.buf[:4] != MAGIC:
                log("protocol error: bad frame")
                self.shutdown()
                return False
            (blen,) = struct.unpack(">I", self.buf[4:8])
            if blen > MAX_FRAME:
                log("protocol error: frame too large")
                self.shutdown()
                return False
            if len(self.buf) < 8 + blen:
                break
            body = bytes(self.buf[8: 8 + blen])
            del self.buf[: 8 + blen]
            try:
                self.dispatch(body)
            except (ValueError, KeyError, TypeError, IndexError) as e:
                log(f"ignored a malformed message ({type(e).__name__})")
        return True

    def dispatch(self, body):
        (hlen,) = struct.unpack(">I", body[:4])
        header = json.loads(body[4: 4 + hlen])
        kind = header.get("type", "clip")
        if "seq" in header and ROLE == "peer":
            self.remote_seq = int(header["seq"])
        if kind == "changed":
            if ROLE == "peer":
                self.cancel_transfer()
        elif kind == "clip":
            if ROLE == "peer":
                self.cancel_transfer()  # the other side's clipboard changed
            if self.features["clipboard"]:
                self.apply_parts(header, body[4 + hlen:])
            else:
                debug("ignored a clipboard: clipboard sync is switched off")
        elif kind == "files_offer" and ROLE == "peer":
            self.cancel_transfer()
            if not self.features["files"]:
                log("ignored copied files from the other side: file copy is switched off")
                return
            paths = [str(p) for p in header["paths"]]
            tar = header.get("tar")
            if paths:
                self.start_transfer("pull", header["op"] if header["op"] in ("copy", "cut") else "copy",
                                    paths, int(header["bytes"]), bool(header.get("text")),
                                    int(tar) if tar else None)
        elif kind == "files_waiting":
            if ROLE == "peer":
                self.cancel_transfer()  # the other side's clipboard changed
            if not self.features["files"]:
                log("ignored copied files from the other side: file copy is switched off")
                return
            self.offer_waiting(header)
        elif kind == "files_request" and ROLE == "peer":
            self.send_announced(str(header["token"]))
        elif kind == "files_gone" and ROLE == "remote":
            self.waiting_gone(str(header["token"]))
        elif kind == "files_failed" and ROLE == "remote":
            self.fetch_failed(str(header["token"]))
        elif kind == "pasted":
            self.panel.mark_pasted(str(header["id"]))
        elif kind == "files_ready" and ROLE == "remote":
            if int(header["seq"]) != self.local_seq:
                log("ignored files that arrived after a newer local copy")
                return
            stage = os.path.normpath(os.path.join(os.path.expanduser("~"), header["stage"]))
            paths = [os.path.normpath(os.path.join(stage, i)) for i in header["items"]]
            if os.path.dirname(stage) != os.path.normpath(STAGE_ROOT) or not paths or not all(
                    os.path.dirname(os.path.dirname(p)) == stage for p in paths):
                log("ignored files outside the cache folder")
                return
            token, tid = header.get("token"), header.get("id")
            self.serve_files(header["op"] if header["op"] in ("copy", "cut") else "copy", paths,
                             bool(header.get("text")), stage, None if token is None else str(token),
                             None if tid is None else str(tid))
        elif kind == "screen" and ROLE == "peer":
            action = header.get("action")
            if action in SCREEN_ACTIONS:
                self.run_second_screen(action)
        elif kind.startswith("drag_") and self.drag is not None:
            self.drag.on_message(kind, header)
        elif kind == "progress" and ROLE == "remote":
            info = progress_info(header)
            self.panel.update(info)
            # Our files never arrived over there, and nothing was copied here since: the same
            # files may be copied again, so don't skip them as already sent.
            if (info["sender"] == "remote" and info["kind"] == "clip" and info["state"] in ("cancelled", "failed")
                    and self.offered_seq == self.local_seq):
                self.last_hash = None
        elif kind == "progress_cancel" and ROLE == "peer":
            self.cancel_by_id(str(header["id"]))
        elif kind == "features" and ROLE == "remote":
            self.apply_features(clean_features(header))
            self.send_frame({"type": "features_applied", **self.features})
        elif kind == "release_keys" and ROLE == "remote":
            self.release_stuck_keys()
        elif kind == "features_applied" and ROLE == "peer":
            self.remote_features = clean_features(header)
            self.write_status()
        elif kind == "notify" and ROLE == "remote":
            if header["summary"] is None:
                self.notifier.close(str(header["tag"]))
            else:
                self.notifier.show(str(header["tag"]), str(header["summary"]), str(header["body"]),
                                   bool(header.get("transient")), str(header.get("icon") or "edit-paste"))

    def apply_parts(self, header, blob):
        parts, off = [], 0
        for name, length in header["parts"]:
            if name not in (PNG, HTML, TEXT):
                return
            parts.append((name, blob[off: off + length]))
            off += length
        if not parts:
            return
        self.last_hash = digest(parts)
        served = dict(parts)
        targets = []
        if PNG in served:
            targets.append(PNG)
        if HTML in served:
            targets.append(HTML)
        if TEXT in served:
            targets.extend(TEXT_TARGETS)
        self.auto_paste = None
        if self.take_clipboard(targets):
            self.served = served
            log("received " + ", ".join(f"{n} ({len(d) // 1024 or 1} KB)" for n, d in parts))

    def serve_files(self, op, paths, has_text, stage, token=None, transfer_id=None):
        uris = [Gio.File.new_for_path(p).get_uri() for p in paths]
        self.last_hash = hashlib.sha256(json.dumps(["served", op, paths]).encode()).digest()
        targets = [GNOME_FILES, URI_LIST] + (TEXT_TARGETS if has_text else [])
        paste, self.auto_paste = self.auto_paste, None
        if self.take_clipboard(targets):
            self.served_files = (op, paths, uris, has_text)
            self.served_stage = stage
            log(f"received {len(paths)} copied item(s)")
            if paste is not None and token is not None and paste["token"] == token:
                paste["transfer"], paste["tries"] = transfer_id, 0
                GLib.timeout_add(100, self.paste_now, paste)

    # ---- paste mode: files wait here until a paste asks for them ----
    def offer_waiting(self, header):
        """Offer the other side's copied files on the clipboard here, without fetching them yet."""
        paths = [str(p) for p in header["paths"]]
        if not paths:
            return
        tar = header.get("tar")
        waiting = {"token": str(header["token"]), "op": header["op"] if header["op"] in ("copy", "cut") else "copy",
                   "paths": paths, "total": int(header["bytes"]), "tar": int(tar) if tar else None,
                   "text": bool(header.get("text")), "fetching": False, "gone": False}
        self.auto_paste = None
        if self.take_clipboard([GNOME_FILES, URI_LIST]):
            self.waiting = waiting
            self.last_hash = hashlib.sha256(json.dumps(["waiting", waiting["token"]]).encode()).digest()
            self.start_keys()
            log(f"{len(paths)} copied item(s) on the other laptop: they come over when pasted here")

    def paste_asked(self):
        """A program asked for the waiting files. Only with a paste key just before is it a paste:
        then fetch them, and remember the window to paste them into once they are here."""
        w = self.waiting
        if not self.paste_key_pressed():
            debug("a program asked for the waiting files without a paste key: not fetched")
            return
        if w["gone"] or not self.features["files"]:
            self.notifier.show("files", "Nothing to paste", "The files are no longer on the other laptop's "
                               "clipboard. Copy them there again.", transient=True, icon="dialog-information")
            return
        x11 = self.get_x11()
        self.auto_paste = {"token": w["token"], "window": x11.active_window() if x11 else 0,
                           "time": time.monotonic()}
        if w["fetching"]:
            return
        w["fetching"] = True
        log(f"paste: fetching {len(w['paths'])} item(s) from the other laptop")
        if ROLE == "remote":
            self.send_frame({"type": "files_request", "token": w["token"], "seq": self.local_seq})
        else:
            self.start_transfer("pull", w["op"], w["paths"], w["total"], w["text"], w["tar"], w["token"])

    def paste_key_pressed(self):
        if self.keys is not None:
            return self.keys.pressed_within(PASTE_KEY_WINDOW)
        x11 = self.get_x11()  # without XInput 2: Ctrl or Shift is held right now
        return bool(x11 and x11.paste_modifier_held())

    def send_announced(self, token):
        """Peer end: the other side pastes files announced from here: copy them over now."""
        a = self.announced
        if a is None or a["token"] != token or not self.features["files"]:
            log("paste: the other laptop asked for files that are no longer on the clipboard here")
            self.send_frame({"type": "files_gone", "token": token})
            return
        self.start_transfer("push", a["op"], a["paths"], a["total"], a["text"], a["tar"], token)

    def waiting_gone(self, token):
        if self.waiting is not None and self.waiting["token"] == token:
            self.waiting["gone"] = True
            self.waiting["fetching"] = False
            self.notifier.show("files", "Nothing to paste", "The files are no longer on the other laptop's "
                               "clipboard. Copy them there again.", transient=True, icon="dialog-information")
        self.fetch_failed(token)

    def fetch_ended(self, t):
        """A copy a paste asked for stopped before the files arrived: the next paste tries again."""
        if t.token is None:
            return
        if t.direction == "push":
            self.send_frame({"type": "files_failed", "token": t.token})
        else:
            self.fetch_failed(t.token)

    def fetch_failed(self, token):
        if self.waiting is not None and self.waiting["token"] == token:
            self.waiting["fetching"] = False
        if self.auto_paste is not None and self.auto_paste["token"] == token:
            self.auto_paste = None

    def paste_now(self, paste):
        """Files a Ctrl+V asked for have arrived: paste them as that Ctrl+V would have, if the same
        window is still in front. Runs on a timer while keys are held down, for up to 3 s."""
        if self.closing or self.served_files is None or not self.we_own_clipboard():
            return False
        x11 = self.get_x11()
        if x11 is None:
            return False
        if time.monotonic() - paste["time"] > AUTO_PASTE_MAX_AGE:
            log("paste: the files took too long to arrive; paste them with Ctrl+V")
            return False
        if not paste["window"] or x11.active_window() != paste["window"]:
            log("paste: another window is in front now; paste the files there with Ctrl+V")
            return False
        if x11.pointer_grabbed():  # a menu, the lock screen, or Deskflow on the other laptop
            log("paste: the mouse and keyboard are in use; paste the files with Ctrl+V")
            return False
        if x11.keys_down():
            paste["tries"] += 1
            if paste["tries"] < 30:
                return True
            log("paste: keys were held down; paste the files with Ctrl+V")
            return False
        x11.press_paste()
        log("paste: pasted the files that arrived")
        tid = paste.get("transfer")
        if tid:
            self.panel.mark_pasted(tid)
            self.send_frame({"type": "pasted", "id": tid})
        return False

    def get_x11(self):
        if self.x11 is None and not self.x11_failed:
            try:
                self.x11 = X11()
            except OSError as e:
                self.x11_failed = True
                log(f"paste: no X display access ({e})")
        return self.x11

    def start_keys(self):
        if self.keys is None:
            try:
                self.keys = PasteKeys()
            except OSError as e:
                log(f"paste keys: {e}; Ctrl or Shift held is taken as a paste instead")

    def stop_keys(self):
        if self.keys is not None:
            self.keys.stop()
            self.keys = None

    def drop_waiting(self):
        self.waiting = None
        self.stop_keys()

    def take_clipboard(self, targets):
        self.drop_waiting()
        Gtk.selection_clear_targets(self.owner, CLIP)
        for i, t in enumerate(targets):
            Gtk.selection_add_target(self.owner, CLIP, Gdk.Atom.intern(t, False), i)
        self.served, self.served_files, self.served_stage = {}, None, None
        if Gtk.selection_owner_set(self.owner, CLIP, Gdk.CURRENT_TIME):
            return True
        log("could not take the clipboard")
        return False

    def on_selection_get(self, _widget, sel, _info, _time):
        target = sel.get_target().name()
        if self.waiting is not None:
            if target in (GNOME_FILES, URI_LIST):
                self.paste_asked()
            return  # nothing to give until the files have arrived
        if self.served_files:
            op, paths, uris, has_text = self.served_files
            if target == GNOME_FILES:
                sel.set(sel.get_target(), 8, "\n".join([op] + uris).encode())
            elif target == URI_LIST:
                sel.set_uris(uris)
            elif target in TEXT_TARGETS and has_text:
                sel.set_text("\n".join(paths), -1)
        elif target in (PNG, HTML) and target in self.served:
            sel.set(sel.get_target(), 8, self.served[target])
        elif target in TEXT_TARGETS and TEXT in self.served:
            sel.set_text(self.served[TEXT].decode("utf-8"), -1)

    def on_selection_clear(self, _widget, _event):
        self.served = {}
        self.served_files = None
        self.served_stage = None
        self.auto_paste = None
        self.drop_waiting()
        return False


XDND = "XdndSelection"
# The patched Deskflow lets the cursor leave this computer with a mouse button held while this
# file is fresh (it lives in Deskflow's Flatpak runtime folder, which the sandbox can see).
RUNTIME_DIR = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
# second-screen's extra monitor is on: the other laptop's screen shows this one, Deskflow is paused.
SCREEN_EXTENDED = os.path.join(RUNTIME_DIR, "second-screen", "extended")
CONTROL_SOCKET = os.path.join(RUNTIME_DIR, "clipsync.sock")  # remote end: second-screen's requests
SECOND_SCREEN = os.path.join(ROOT, "bin/second-screen")
SCREEN_ACTIONS = {"view", "show", "extend", "extend toggle", "extend on", "extend off"}
HANDOFF_FLAG = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}",
                            "app", "org.deskflow.deskflow", "drag-handoff")


class X11:
    """The few raw Xlib/XTest calls GTK doesn't offer: a grab check and fake key/button presses."""

    GRAB_SUCCESS = 0
    ASYNC = 1

    def __init__(self):
        x = ctypes.CDLL("libX11.so.6")
        t = ctypes.CDLL("libXtst.so.6")
        vp, ul, ui, i = ctypes.c_void_p, ctypes.c_ulong, ctypes.c_uint, ctypes.c_int
        x.XOpenDisplay.argtypes, x.XOpenDisplay.restype = [ctypes.c_char_p], vp
        x.XDefaultRootWindow.argtypes, x.XDefaultRootWindow.restype = [vp], ul
        x.XKeysymToKeycode.argtypes, x.XKeysymToKeycode.restype = [vp, ul], ctypes.c_ubyte
        x.XInternAtom.argtypes, x.XInternAtom.restype = [vp, ctypes.c_char_p, i], ul
        x.XGetSelectionOwner.argtypes, x.XGetSelectionOwner.restype = [vp, ul], ul
        x.XGrabPointer.argtypes = [vp, ul, i, ui, i, i, ul, ul, ul]
        x.XUngrabPointer.argtypes = [vp, ul]
        x.XUnmapWindow.argtypes = [vp, ul]
        x.XSync.argtypes = [vp, i]
        x.XGetWindowProperty.argtypes = [vp, ul, ul, ctypes.c_long, ctypes.c_long, i, ul, ctypes.POINTER(ul),
                                         ctypes.POINTER(i), ctypes.POINTER(ul), ctypes.POINTER(ul),
                                         ctypes.POINTER(vp)]
        x.XFree.argtypes = [vp]
        x.XQueryKeymap.argtypes = [vp, ctypes.c_char_p]
        t.XTestFakeKeyEvent.argtypes = [vp, ui, i, ul]
        t.XTestFakeButtonEvent.argtypes = [vp, ui, i, ul]
        self.x, self.t = x, t
        self.dpy = x.XOpenDisplay(None)
        if not self.dpy:
            raise OSError("cannot open the X display")
        self.root = x.XDefaultRootWindow(self.dpy)
        self.escape = x.XKeysymToKeycode(self.dpy, 0xFF1B)
        self.xdnd = x.XInternAtom(self.dpy, XDND.encode(), False)
        self.active = x.XInternAtom(self.dpy, b"_NET_ACTIVE_WINDOW", False)
        code = lambda keysym: x.XKeysymToKeycode(self.dpy, keysym)  # noqa: E731
        self.control, self.v = code(0xFFE3), code(0x76)
        self.modifiers = {code(k) for k in (0xFFE3, 0xFFE4, 0xFFE1, 0xFFE2)} - {0}  # Control_L/R, Shift_L/R

    def flush(self):
        self.x.XSync(self.dpy, False)

    def pointer_grabbed(self):
        """True while another program holds the pointer (an app's drag, or Deskflow)."""
        if self.x.XGrabPointer(self.dpy, self.root, False, 0, self.ASYNC, self.ASYNC, 0, 0, 0) != self.GRAB_SUCCESS:
            return True
        self.x.XUngrabPointer(self.dpy, 0)
        self.flush()
        return False

    def active_window(self):
        """The window in front, as the window manager says (_NET_ACTIVE_WINDOW), or 0."""
        ul = ctypes.c_ulong
        kind, fmt, n, after, prop = ul(), ctypes.c_int(), ul(), ul(), ctypes.c_void_p()
        if self.x.XGetWindowProperty(self.dpy, self.root, self.active, 0, 1, False, 0, ctypes.byref(kind),
                                     ctypes.byref(fmt), ctypes.byref(n), ctypes.byref(after),
                                     ctypes.byref(prop)) != 0 or not prop.value:
            return 0
        try:
            return ctypes.cast(prop, ctypes.POINTER(ul))[0] if n.value and fmt.value == 32 else 0
        finally:
            self.x.XFree(prop)

    def keymap(self):
        buf = ctypes.create_string_buffer(32)
        self.x.XQueryKeymap(self.dpy, buf)
        return buf.raw

    def keys_down(self):
        return any(self.keymap())

    def paste_modifier_held(self):
        keys = self.keymap()
        return any(keys[k >> 3] & (1 << (k & 7)) for k in self.modifiers)

    def press_paste(self):
        for code, down in ((self.control, True), (self.v, True), (self.v, False), (self.control, False)):
            self.t.XTestFakeKeyEvent(self.dpy, code, down, 0)
        self.flush()

    def press_escape(self):
        self.t.XTestFakeKeyEvent(self.dpy, self.escape, True, 0)
        self.t.XTestFakeKeyEvent(self.dpy, self.escape, False, 0)
        self.flush()

    def button(self, down):
        self.t.XTestFakeButtonEvent(self.dpy, 1, down, 0)
        self.flush()

    def hide_drag_window(self):
        """Unmap the window that owns the current drag. GTK 4 then ends the drag."""
        owner = self.x.XGetSelectionOwner(self.dpy, self.xdnd)
        if owner:
            self.x.XUnmapWindow(self.dpy, owner)
            self.flush()


class XIEventMask(ctypes.Structure):
    _fields_ = [("deviceid", ctypes.c_int), ("mask_len", ctypes.c_int), ("mask", ctypes.POINTER(ctypes.c_ubyte))]


class XGenericEventCookie(ctypes.Structure):
    _fields_ = [("type", ctypes.c_int), ("serial", ctypes.c_ulong), ("send_event", ctypes.c_int),
                ("display", ctypes.c_void_p), ("extension", ctypes.c_int), ("evtype", ctypes.c_int),
                ("cookie", ctypes.c_uint), ("data", ctypes.c_void_p)]


class XIRawEvent(ctypes.Structure):  # only the start of it: the valuators that follow aren't needed
    _fields_ = [("type", ctypes.c_int), ("serial", ctypes.c_ulong), ("send_event", ctypes.c_int),
                ("display", ctypes.c_void_p), ("extension", ctypes.c_int), ("evtype", ctypes.c_int),
                ("time", ctypes.c_ulong), ("deviceid", ctypes.c_int), ("sourceid", ctypes.c_int),
                ("detail", ctypes.c_int), ("flags", ctypes.c_int)]


class PasteKeys:
    """Notice Ctrl+V and Shift+Insert while files from the other machine wait on the clipboard here.

    It reads XInput 2 raw key presses on its own X connection, which come for this keyboard and for
    the keys Deskflow types here alike, and keeps only the time of the last paste key: never which
    other keys were pressed. It only runs while files wait (ClipSync.start_keys/stop_keys).
    """

    GENERIC_EVENT = 35
    RAW_KEY_PRESS = 13
    ALL_MASTER_DEVICES = 1

    def __init__(self):
        x = ctypes.CDLL("libX11.so.6")
        try:
            xi = ctypes.CDLL("libXi.so.6")
        except OSError:
            raise OSError("no libXi") from None
        vp, ul, i, ptr = ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.POINTER
        x.XOpenDisplay.argtypes, x.XOpenDisplay.restype = [ctypes.c_char_p], vp
        x.XCloseDisplay.argtypes = [vp]
        x.XDefaultRootWindow.argtypes, x.XDefaultRootWindow.restype = [vp], ul
        x.XKeysymToKeycode.argtypes, x.XKeysymToKeycode.restype = [vp, ul], ctypes.c_ubyte
        x.XQueryExtension.argtypes = [vp, ctypes.c_char_p, ptr(i), ptr(i), ptr(i)]
        x.XConnectionNumber.argtypes = [vp]
        x.XFlush.argtypes = [vp]
        x.XPending.argtypes = [vp]
        x.XNextEvent.argtypes = [vp, vp]
        x.XGetEventData.argtypes = [vp, ptr(XGenericEventCookie)]
        x.XFreeEventData.argtypes = [vp, ptr(XGenericEventCookie)]
        x.XQueryKeymap.argtypes = [vp, ctypes.c_char_p]
        xi.XIQueryVersion.argtypes = [vp, ptr(i), ptr(i)]
        xi.XISelectEvents.argtypes = [vp, ul, ptr(XIEventMask), i]
        self.x = x
        self.dpy = x.XOpenDisplay(None)
        if not self.dpy:
            raise OSError("cannot open the X display")
        try:
            opcode, first_event, first_error = i(), i(), i()
            if not x.XQueryExtension(self.dpy, b"XInputExtension", ctypes.byref(opcode), ctypes.byref(first_event),
                                     ctypes.byref(first_error)):
                raise OSError("no XInput extension")
            major, minor = i(2), i(2)
            if xi.XIQueryVersion(self.dpy, ctypes.byref(major), ctypes.byref(minor)) != 0:
                raise OSError("no XInput 2")
            self.opcode = opcode.value
            bits = (ctypes.c_ubyte * 4)()
            bits[self.RAW_KEY_PRESS >> 3] |= 1 << (self.RAW_KEY_PRESS & 7)
            mask = XIEventMask(self.ALL_MASTER_DEVICES, len(bits), ctypes.cast(bits, ctypes.POINTER(ctypes.c_ubyte)))
            xi.XISelectEvents(self.dpy, x.XDefaultRootWindow(self.dpy), ctypes.byref(mask), 1)
            x.XFlush(self.dpy)
            code = lambda keysym: x.XKeysymToKeycode(self.dpy, keysym)  # noqa: E731
            self.v, self.insert = code(0x76), code(0xFF63)
            self.control = {code(0xFFE3), code(0xFFE4)} - {0}
            self.shift = {code(0xFFE1), code(0xFFE2)} - {0}
        except Exception:
            x.XCloseDisplay(self.dpy)
            raise
        self.last = None
        self.event = (ctypes.c_byte * 192)()  # an XEvent: a union of 24 longs
        self.watch = GLib.io_add_watch(x.XConnectionNumber(self.dpy), GLib.PRIORITY_HIGH,
                                       GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR, self.on_ready)

    def on_ready(self, _fd, cond):
        if cond & (GLib.IO_HUP | GLib.IO_ERR):
            self.watch = None
            return False
        self.poll()
        return True

    def poll(self):
        """Read every key press waiting on the connection."""
        x = self.x
        while self.dpy and x.XPending(self.dpy) > 0:
            x.XNextEvent(self.dpy, self.event)
            cookie = XGenericEventCookie.from_buffer(self.event)
            if cookie.type != self.GENERIC_EVENT or cookie.extension != self.opcode:
                continue
            if not x.XGetEventData(self.dpy, ctypes.byref(cookie)):
                continue
            try:
                if cookie.evtype == self.RAW_KEY_PRESS:
                    key = ctypes.cast(cookie.data, ctypes.POINTER(XIRawEvent)).contents.detail
                    if (key == self.v and self.held(self.control)) or (key == self.insert and self.held(self.shift)):
                        self.last = time.monotonic()
            finally:
                x.XFreeEventData(self.dpy, ctypes.byref(cookie))

    def held(self, codes):
        buf = ctypes.create_string_buffer(32)
        self.x.XQueryKeymap(self.dpy, buf)
        return any(buf.raw[k >> 3] & (1 << (k & 7)) for k in codes)

    def pressed_within(self, seconds):
        self.poll()  # a paste key typed just before this request may not have been read yet
        return self.last is not None and time.monotonic() - self.last <= seconds

    def stop(self):
        if self.watch is not None:
            GLib.source_remove(self.watch)
            self.watch = None
        if self.dpy:
            self.x.XCloseDisplay(self.dpy)
            self.dpy = None


class DragRelay:
    """Carry a drag of files from one computer to the other, across the Deskflow edge.

    Deskflow keeps the cursor on one computer while a mouse button is held. When a drag of
    files reaches the edge that leads to the other computer, this ends the drag here without
    dropping it and tells the other side, and the computer running the Deskflow server keeps
    HANDOFF_FLAG fresh so its patched Deskflow lets the cursor cross. When the cursor arrives,
    the other side starts its own drag of the same files under it, so they can be dropped
    anywhere there. The --peer end copies the files over while the cursor travels; a drop
    that comes before they have arrived waits for them (and if it can't wait long enough,
    the files land on the clipboard instead once they are there).
    """

    POLL_MS = 40
    ARRIVAL_TIMEOUT = 8.0  # seconds the cursor has to reach the other computer
    DATA_TIMEOUT = 25.0  # seconds a drop waits for files that are still being copied
    WINDOW = 64  # size of the invisible window that starts a drag under the cursor

    def __init__(self, sync, edge, corner, server):
        self.sync, self.edge, self.corner, self.server = sync, edge, corner, server
        self.x11 = X11()
        self.xdnd_atom = Gdk.Atom.intern(XDND, False)
        self.xdnd = Gtk.Clipboard.get(self.xdnd_atom)
        self.xdnd.connect("owner-change", self.on_xdnd_owner_change)
        self.watching = None  # the local drag of files being watched for the edge
        self.poll_id = None
        self.incoming = None  # a drag handed to us, until the cursor arrives
        self.own = None  # the drag we run to carry handed-over files
        self.handoffs = {}  # id -> state, for files that arrive after the drag started
        self.transfer = None  # peer end: copy of the current handoff's files
        self.flag_until = 0.0
        self.flag_timer = None
        self.button_timer = None
        self.quiet_until = 0.0  # ignore new drags until then, right after a handoff
        self.clear_flag()
        log(f"drag handoff across the {edge} edge" + (", Deskflow server here" if server else ""))

    # ---- where the pointer is ----
    def pointer(self):
        seat = Gdk.Display.get_default().get_default_seat()
        _w, x, y, mask = Gdk.get_default_root_window().get_device_position(seat.get_pointer())
        return x, y, bool(mask & Gdk.ModifierType.BUTTON1_MASK)

    def edge_distance(self, x, y):
        root = Gdk.get_default_root_window()
        w, h = root.get_width(), root.get_height()
        return {"left": x, "right": w - 1 - x, "top": y, "bottom": h - 1 - y}[self.edge]

    def in_corner(self, x, y):
        root = Gdk.get_default_root_window()
        along, length = (y, root.get_height()) if self.edge in ("left", "right") else (x, root.get_width())
        return along < self.corner or along >= length - self.corner

    # ---- a drag of files starting here ----
    def owned_by_us(self):
        # GDK wraps other programs' windows too (as "foreign" windows), so check the type.
        owner = Gdk.selection_owner_get(self.xdnd_atom)
        return owner is not None and owner.get_window_type() != Gdk.WindowType.FOREIGN

    def on_xdnd_owner_change(self, _clipboard, _event):
        if not self.sync.features["drag"]:
            return
        if self.own is not None or self.owned_by_us() or time.monotonic() < self.quiet_until:
            return
        debug("drag: another program started a drag")
        GLib.idle_add(self.check_new_drag)

    def check_new_drag(self):
        if self.own is not None or self.owned_by_us() or not self.pointer()[2]:
            debug("drag: selection changed, but no button is held")
            return False
        ok, atoms = self.xdnd.wait_for_targets()
        if not ok or not atoms or URI_LIST not in {a.name() for a in atoms}:
            debug("drag: started, but not a drag of files")
            return False
        paths = local_paths(self.xdnd.wait_for_uris() or [])
        debug(f"drag: started with {len(paths)} local item(s)")
        if paths:
            self.watch({"paths": paths, "origin": ROLE, "origin_paths": paths, "own": False})
        return False

    def watch(self, drag):
        x, y, _down = self.pointer()
        drag["armed"] = self.edge_distance(x, y) > 8  # it has to come away from the edge first
        self.watching = drag
        if self.poll_id is None:
            self.poll_id = GLib.timeout_add(self.POLL_MS, self.poll)

    def poll(self):
        drag = self.watching
        x, y, down = self.pointer()
        if drag is None or not down:
            self.watching = self.poll_id = None
            return False
        distance = self.edge_distance(x, y)
        if not drag["armed"]:
            drag["armed"] = distance > 8
        elif distance <= 0 and not self.in_corner(x, y):
            if os.path.exists(SCREEN_EXTENDED):
                return True  # the extra monitor is on: there is no Deskflow crossing to hand over to
            debug("drag: reached the edge")
            self.watching = self.poll_id = None
            self.end_local_drag(drag)
            return False
        return True

    def end_local_drag(self, drag):
        """Stop the drag here without dropping it, then hand it to the other computer."""
        if drag["own"]:
            if self.own is None or self.own["context"] is None:
                return
            self.own["handed_off"] = True
            Gtk.drag_cancel(self.own["context"])
        else:
            # GTK 3, Qt and most toolkits cancel a drag on Escape. GTK 4 ignores the keyboard
            # during an X11 drag, so if the drag goes on, hide its drag window, which ends it.
            # (GTK 3 reuses that window for later drags, so it must only be hidden for GTK 4.)
            self.x11.press_escape()
            drag["hidden"] = False
        GLib.timeout_add(30, self.finish_handoff, drag, time.monotonic())

    def finish_handoff(self, drag, started):
        if self.x11.pointer_grabbed():
            waited = time.monotonic() - started
            if not drag["own"] and not drag["hidden"] and waited > 0.3:
                debug("drag: Escape did not end it, hiding its drag window")
                drag["hidden"] = True
                self.x11.hide_drag_window()
            if waited < 0.8:
                return True
            log("drag: the app kept hold of its drag, so it was not handed over")
            return False
        if not self.server:
            # Deskflow's client never releases the button it pressed for the drag when the
            # cursor leaves, so release it here. Nothing is being dragged any more.
            self.x11.button(False)
        self.quiet_until = time.monotonic() + 1.0
        msg = {"type": "drag_cross", "id": secrets.token_hex(4), "paths": drag["paths"],
               "origin": drag["origin"], "origin_paths": drag["origin_paths"]}
        log(f"drag: handing {len(drag['origin_paths'])} item(s) to the other computer")
        if ROLE == "peer":
            self.copy_for(msg, outgoing=True)
            self.set_flag()
        self.sync.send_frame(msg)
        return False

    # ---- copying the files (peer end) ----
    def copy_for(self, msg, outgoing):
        back = msg["origin"] == ("remote" if outgoing else "peer")  # going back to the originals
        old, self.transfer = self.transfer, None
        if old:
            old.cancel()
            self.sync.report(old, "cancelled", "Not needed: the files came back" if back else None)
        if back:
            return
        t = Transfer(self.sync, "push" if outgoing else "pull", "copy", msg["paths"], 0, False, 0,
                     done=self.copy_done, limit=self.sync.max_bytes, kind="drag")
        t.drag_id = msg["id"]
        self.transfer = t
        self.sync.track(t)

    def cancel_transfer(self):
        """The progress panel's cancel button: stop copying, and tell the drop it is off."""
        if self.transfer:
            log("drag: copying cancelled from the progress panel")
            self.transfer.user_cancelled = True
            self.transfer.cancel()

    def copy_done(self, t, error):
        if t is not self.transfer:
            if t.direction == "pull":
                shutil.rmtree(t.local_stage, ignore_errors=True)
            return False
        self.transfer = None
        if error and t.direction == "pull":
            shutil.rmtree(t.local_stage, ignore_errors=True)
        if isinstance(error, Cancelled):
            self.sync.report(t, "cancelled")
            if t.user_cancelled:
                error = "the copy was cancelled"
            else:
                return False
        elif error:
            log("drag: copying the files failed")
            self.sync.report(t, "failed", str(error)[:300])
        if error:
            if t.direction == "pull":
                self.files_failed(t.drag_id, str(error))
            else:
                self.sync.send_frame({"type": "drag_failed", "id": t.drag_id, "error": str(error)})
            return False
        log(f"drag: files copied, {human(t.sent)} in {time.monotonic() - t.started:.1f} s")
        if t.direction == "pull":
            self.files_ready(t.drag_id, [os.path.join(t.local_stage, i) for i in t.items], t.local_stage)
        else:
            self.sync.send_frame({"type": "drag_ready", "id": t.drag_id,
                                  "stage": f"{STAGE_REL}/{t.stage_id}", "items": t.items})
        self.sync.report(t, "done")
        return False

    def files_ready(self, drag_id, paths, stage):
        state = self.handoffs.get(drag_id)
        if state is None:
            return
        state["paths"], state["stage"] = paths, stage
        if state["fallback"]:
            self.sync.serve_files("copy", paths, False, stage)
            self.sync.notifier.show("drag", "Files arrived",
                                    f"{describe(state['names'])} is on the clipboard: paste it with Ctrl+V.")

    def files_failed(self, drag_id, error):
        state = self.handoffs.get(drag_id)
        if state is None:
            return
        state["error"] = error
        self.sync.notifier.show("drag", "Couldn't carry files to this laptop",
                                f"{describe(state['names'])}: {error}", icon="dialog-warning")

    # ---- a drag arriving here ----
    def expect(self, msg):
        here = msg["origin"] == ROLE
        state = {"id": msg["id"], "names": [item_name(p) for p in msg["origin_paths"]],
                 "origin": msg["origin"], "origin_paths": msg["origin_paths"],
                 "paths": msg["origin_paths"] if here else None, "stage": None, "error": None,
                 "fallback": False, "deadline": time.monotonic() + self.ARRIVAL_TIMEOUT,
                 "window": None, "context": None, "handed_off": False, "pressed": False, "dropping": False}
        self.handoffs[state["id"]] = state
        for old in list(self.handoffs)[:-5]:
            del self.handoffs[old]
        state["parked"] = self.pointer()[:2]  # where the cursor waits while it is away
        self.incoming = state
        GLib.timeout_add(self.POLL_MS, self.wait_for_arrival, state)

    def wait_for_arrival(self, state):
        if self.incoming is not state:
            return False
        x, y, down = self.pointer()
        if time.monotonic() > state["deadline"] or (self.server and not down):
            log("drag: the cursor did not come over")
            self.incoming = None
            return False
        if self.server:
            # While the cursor is on the other computer, the Deskflow server holds this one's
            # pointer; it lets go the moment the cursor comes back.
            if self.x11.pointer_grabbed():
                return True
        elif (x, y) == state["parked"] or self.edge_distance(x, y) > 200:
            return True  # the Deskflow client has not brought the cursor in yet
        self.incoming = None
        self.start_own_drag(state, x, y)
        return False

    def start_own_drag(self, state, x, y):
        win = Gtk.Window(type=Gtk.WindowType.POPUP)
        visual = win.get_screen().get_rgba_visual()
        if visual is not None:
            win.set_visual(visual)
        win.set_app_paintable(True)
        win.set_default_size(self.WINDOW, self.WINDOW)
        win.move(x - self.WINDOW // 2, y - self.WINDOW // 2)
        Gtk.Widget.set_opacity(win, 0.0)
        win.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        win.connect("draw", self.on_draw)
        win.connect("drag-begin", self.on_drag_begin)
        win.connect("drag-data-get", self.on_drag_data_get)
        win.connect("drag-end", self.on_drag_end)
        if self.server:
            # The button is physically held on this computer: start dragging right away.
            win.connect("map-event", lambda *_: GLib.timeout_add(20, self.begin_drag, state, None) and False)
        else:
            # Deskflow's client has not pressed the button here: press it on our window.
            win.connect("button-press-event", lambda _w, event: self.begin_drag(state, event) or True)
            win.connect("map-event", lambda *_: GLib.timeout_add(20, self.press_under_cursor, state) and False)
        state["window"] = win
        self.own = state
        win.show()
        if ROLE == "remote":
            self.sync.send_frame({"type": "drag_arrived", "id": state["id"]})
        else:
            self.clear_flag()  # here now: hold the cursor on this computer again

    @staticmethod
    def on_draw(_win, cr):
        cr.set_operator(0)  # CAIRO_OPERATOR_CLEAR: fully transparent
        cr.paint()
        return True

    def press_under_cursor(self, state):
        if self.own is not state:
            return False
        x, y, _down = self.pointer()
        state["window"].move(x - self.WINDOW // 2, y - self.WINDOW // 2)
        GLib.timeout_add(20, self.inject_press, state)
        return False

    def inject_press(self, state):
        if self.own is state and state["context"] is None:
            state["pressed"] = True
            self.x11.button(True)
        return False

    def begin_drag(self, state, event):
        if self.own is not state or state["context"] is not None:
            return False
        targets = Gtk.TargetList.new([])
        targets.add_uri_targets(0)
        ctx = state["window"].drag_begin_with_coordinates(targets, Gdk.DragAction.COPY, 1, event, -1, -1)
        if ctx is None:
            log("drag: could not start the drag here")
            self.end_own_drag(state)
            return False
        state["context"] = ctx
        log("drag: carrying the files here")
        paths = state["origin_paths"] if state["origin"] == ROLE else state["paths"]
        self.watch({"paths": paths, "origin": state["origin"], "origin_paths": state["origin_paths"], "own": True})
        return False

    @staticmethod
    def on_drag_begin(_win, ctx):
        Gtk.drag_set_icon_name(ctx, "text-x-generic", 0, 0)

    def on_drag_data_get(self, win, _ctx, sel, _info, _time):
        state = next((s for s in self.handoffs.values() if s["window"] is win), None)
        if state is None:
            return
        state["dropping"] = True  # the button is up and a drop is under way: leave it alone
        if state["paths"] is None and state["error"] is None:
            self.sync.notifier.show("drag", "Copying files from the other laptop…",
                                    f"{describe(state['names'])} will drop as soon as it has arrived.", transient=True)
            loop, deadline = GLib.MainContext.default(), time.monotonic() + self.DATA_TIMEOUT
            while state["paths"] is None and state["error"] is None and time.monotonic() < deadline:
                if not loop.iteration(False):
                    time.sleep(0.02)
            self.sync.notifier.close("drag")
        if state["paths"]:
            sel.set_uris([Gio.File.new_for_path(p).get_uri() for p in state["paths"]])
            log(f"drag: dropped {len(state['paths'])} item(s)")
        elif state["error"] is None:
            state["fallback"] = True
            self.sync.notifier.show("drag", "Files still on their way",
                                    f"{describe(state['names'])} will be on the clipboard when it arrives.")

    def on_drag_end(self, win, _ctx):
        state = self.own
        GLib.idle_add(win.destroy)
        if state is None or state["window"] is not win:
            return
        self.end_own_drag(state)

    def end_own_drag(self, state):
        if self.own is state:
            self.own = None
        if self.watching and self.watching["own"]:
            self.watching = None
        if ROLE == "remote" and not state["handed_off"]:
            self.sync.send_frame({"type": "drag_done", "id": state["id"]})

    # ---- the Deskflow flag and the physical button (Deskflow server end) ----
    def set_flag(self):
        if not self.server:
            return
        self.flag_until = time.monotonic() + self.ARRIVAL_TIMEOUT
        self.touch_flag()
        if self.flag_timer is None:
            self.flag_timer = GLib.timeout_add(1000, self.on_flag_timer)
        if self.button_timer is None:
            self.button_timer = GLib.timeout_add(100, self.on_button_timer)

    def touch_flag(self):
        try:
            os.makedirs(os.path.dirname(HANDOFF_FLAG), exist_ok=True)
            with open(HANDOFF_FLAG, "a"):
                pass
            os.utime(HANDOFF_FLAG)
        except OSError as e:
            log(f"drag: could not signal Deskflow: {e.strerror}")

    def on_flag_timer(self):
        if time.monotonic() < self.flag_until:
            self.touch_flag()
            return True
        self.flag_timer = None
        self.clear_flag()
        return False

    def clear_flag(self):
        self.flag_until = 0.0
        if self.flag_timer is not None:
            GLib.source_remove(self.flag_timer)
            self.flag_timer = None
        try:
            os.unlink(HANDOFF_FLAG)
        except FileNotFoundError:
            pass
        except OSError as e:
            log(f"drag: could not clear the Deskflow signal: {e.strerror}")

    def on_button_timer(self):
        if self.pointer()[2]:
            return True
        self.button_timer = None
        self.clear_flag()
        if ROLE == "peer":
            self.sync.send_frame({"type": "drag_released"})
        return False

    def on_released(self):
        """Remote end: the user let go of the button (on the Deskflow server's mouse)."""
        self.incoming = None
        if self.own is not None:
            GLib.timeout_add(1500, self.release_stuck, self.own)

    def release_stuck(self, state):
        if self.own is not state or state["dropping"]:
            return False  # it was dropped, or is being dropped
        log("drag: the button was let go elsewhere, so the drag here was ended")
        if state["context"] is not None:
            Gtk.drag_cancel(state["context"])
        if state["pressed"]:
            self.x11.button(False)
        return False

    # ---- messages from the other side ----
    def on_message(self, kind, msg):
        if kind == "drag_cross":
            if not (isinstance(msg.get("origin_paths"), list) and all(isinstance(p, str) for p in msg["origin_paths"])
                    and msg.get("origin") in ("peer", "remote")):
                raise ValueError("bad drag_cross")
            msg["paths"] = [p for p in (msg.get("paths") or []) if isinstance(p, str)]
            if ROLE == "peer":
                self.copy_for(msg, outgoing=False)
                self.set_flag()
            self.expect(msg)
        elif kind == "drag_ready" and ROLE == "remote":
            stage = os.path.normpath(os.path.join(os.path.expanduser("~"), msg["stage"]))
            paths = [os.path.normpath(os.path.join(stage, i)) for i in msg["items"]]
            if os.path.dirname(stage) != os.path.normpath(STAGE_ROOT) or not paths or not all(
                    os.path.dirname(os.path.dirname(p)) == stage for p in paths):
                log("ignored dragged files outside the cache folder")
                return
            self.files_ready(msg["id"], paths, stage)
        elif kind == "drag_failed" and ROLE == "remote":
            self.files_failed(msg["id"], str(msg["error"]))
        elif kind == "drag_arrived" and ROLE == "peer":
            self.clear_flag()
        elif kind == "drag_released" and ROLE == "remote":
            self.on_released()

    def stop(self):
        if self.transfer:
            self.transfer.cancel()
        self.clear_flag()

    def turned_off(self):
        """Switched off in Deskbond's Extras window: stop watching for drags to hand over. A drag
        already on its way to the other computer is allowed to finish."""
        self.watching = None
        if self.poll_id is not None:
            GLib.source_remove(self.poll_id)
            self.poll_id = None


def parse_args(argv):
    opts = {"max_bytes": 2048 * MB, "max_count": 100_000, "peer": None,
            "drag_edge": None, "drag_corner": 80, "deskflow_server": False}
    i = 1
    while i < len(argv):
        arg = argv[i]
        if arg == "--peer" and len(argv) - i - 1 >= 2:
            opts["peer"] = argv[i + 1:]
            break
        if arg == "--deskflow-server":
            opts["deskflow_server"] = True
            i += 1
            continue
        if arg == "--drag-edge" and i + 1 < len(argv) and argv[i + 1] in ("left", "right", "top", "bottom"):
            opts["drag_edge"] = argv[i + 1]
            i += 2
            continue
        if arg == "--drag-corner" and i + 1 < len(argv) and argv[i + 1].isdigit():
            opts["drag_corner"] = int(argv[i + 1])
            i += 2
            continue
        if arg in ("--max-files-mb", "--max-files-count") and i + 1 < len(argv) and argv[i + 1].isdigit():
            n = int(argv[i + 1])
            if arg == "--max-files-mb":
                opts["max_bytes"] = n * MB
            else:
                opts["max_count"] = n
            i += 2
            continue
        sys.exit(__doc__)
    return opts


def older_remotes():
    """Other remote-end clipsyncs of this user: copies left by SSH sessions that are gone."""
    found = []
    for entry in os.listdir("/proc"):
        if not entry.isdigit() or int(entry) == os.getpid():
            continue
        try:
            if os.stat(f"/proc/{entry}").st_uid != os.getuid():
                continue
            with open(f"/proc/{entry}/cmdline", "rb") as f:
                args = [a.decode(errors="replace") for a in f.read().split(b"\0") if a]
        except OSError:
            continue
        if any(os.path.basename(a) == "clipsync.py" for a in args[:3]) and "--peer" not in args:
            found.append(int(entry))
    return found


def replace_older_remotes():
    """Only one remote end may run: the newest SSH session is the live one, so stop the rest."""
    found = older_remotes()
    for pid in found:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    pids = found
    deadline = time.monotonic() + 3
    while pids and time.monotonic() < deadline:
        time.sleep(0.1)
        pids = [p for p in pids if os.path.exists(f"/proc/{p}")]
    for pid in pids:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
    if found:
        log(f"stopped {len(found)} older copies ({len(pids)} had to be killed)")


def watch_parent(sync):
    """Remote end: quit when the SSH session that started us goes away, even if stdin stays open."""
    parent = os.getppid()

    def check():
        if os.getppid() != parent:
            log("the SSH session is gone")
            sync.shutdown()
            return False
        return True

    GLib.timeout_add_seconds(5, check)


def main():
    opts = parse_args(sys.argv)
    if ROLE == "remote":
        replace_older_remotes()
    if opts["peer"]:
        cmd = opts["peer"]
        child = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        rfd, wfd = child.stdout.fileno(), child.stdin.fileno()
        ssh = cmd[:-1]  # the same SSH command, for running tar on the other machine
    else:
        child = None
        rfd, wfd = sys.stdin.fileno(), sys.stdout.fileno()
        ssh = None

    if not Gtk.init_check()[0]:
        log("no X display")
        sys.exit(2)
    sync = ClipSync(rfd, wfd, ssh, opts["max_bytes"], opts["max_count"])
    if ROLE == "remote":
        sync.open_control()
        watch_parent(sync)
    if opts["drag_edge"]:
        try:
            sync.drag = DragRelay(sync, opts["drag_edge"], opts["drag_corner"], opts["deskflow_server"])
        except OSError as e:
            log(f"drag handoff off: {e}")
    if ROLE == "peer" and opts["deskflow_server"]:
        sync.watch_switches()
    if ROLE == "peer":
        sync.watch_features()  # after DragRelay, so the switches apply to it too
    for sig in (signal.SIGTERM, signal.SIGINT):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, sync.shutdown)
    log("running")
    if not sync.closing:  # a failed first send already shut down; Gtk.main_quit() is a no-op before the loop
        Gtk.main()
    if child:
        child.terminate()
        try:
            child.wait(5)
        except subprocess.TimeoutExpired:
            child.kill()
    sys.exit(1)  # always exit non-zero so systemd restarts us after a disconnect


if __name__ == "__main__":
    main()
