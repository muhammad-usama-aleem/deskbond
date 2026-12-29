"""cliphistory.py - clipboard history for the main laptop (Super+V), loaded by the hub in extras.py.

What is copied (text and pictures) is kept in this process's memory only: never written to disk
or to the log, and forgotten when the switch goes off, on "Clear clipboard history" and when the
service restarts. Copies a password manager marks secret (x-kde-passwordManagerHint) are skipped,
and so are copied files (picking one would start a clipsync transfer to the other laptop).

Super+V runs `extras.py clipboard show`, which asks the hub to open the list. While the switch is
on, GNOME's own Super+V (the notification list) is moved off it; Super+M still opens that.
"""
import hashlib
import shlex
import subprocess
import threading
import time

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("GdkX11", "3.0")
from gi.repository import Gdk, GdkPixbuf, GdkX11, GLib, Gtk, Pango  # noqa: E402

MAX_ITEMS = 50
MAX_TEXT = 1_000_000  # characters; longer copies aren't kept
MAX_IMAGE = 32 * 1024 * 1024  # bytes of PNG for one picture
MAX_IMAGES = 64 * 1024 * 1024  # bytes of PNG for all pictures together
THUMB = 56  # pixels
SECRET_HINT = "x-kde-passwordManagerHint"
TEXT_TARGETS = {"UTF8_STRING", "text/plain;charset=utf-8", "text/plain", "STRING", "TEXT", "COMPOUND_TEXT"}
FILE_TARGETS = {"x-special/gnome-copied-files", "text/uri-list"}
PNG = "image/png"
OWN_COPY_WINDOW = 0.5  # seconds after we set the clipboard in which a change is our own
TERMINALS = ("terminal", "kitty", "alacritty", "xterm", "tilix", "terminator", "ptyxis", "kgx",
             "konsole", "wezterm", "foot", "rxvt")

KEYBINDINGS = "org.gnome.settings-daemon.plugins.media-keys"
CUSTOM = "org.gnome.settings-daemon.plugins.media-keys.custom-keybinding"
CUSTOM_PATH = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/deskbond-clipboard/"
SHELL_KEYS = "org.gnome.shell.keybindings"
SUPER_V = "<Super>v"

CSS = b"""
#clip-history-window { background-color: transparent; }
#clip-history { background-color: rgba(30, 30, 34, 0.97); border-radius: 14px;
                border: 1px solid rgba(255, 255, 255, 0.10); }
#clip-history .title { font-weight: bold; color: #f2f2f2; }
#clip-history .dim { color: #a0a0a0; font-size: 90%; }
#clip-history list { background-color: transparent; }
#clip-history row { border-radius: 9px; padding: 7px 10px; margin: 1px 8px; color: #f0f0f0; }
#clip-history row:selected { background-color: rgba(255, 255, 255, 0.13); }
#clip-history row:hover { background-color: rgba(255, 255, 255, 0.07); }
#clip-history entry { margin: 0 12px 6px 12px; background-color: rgba(255, 255, 255, 0.07); color: #f2f2f2;
                      border: 1px solid rgba(255, 255, 255, 0.14); box-shadow: none; caret-color: #f2f2f2; }
#clip-history entry:focus { border-color: rgba(255, 255, 255, 0.35); }
#clip-history entry image { color: #a0a0a0; }
#clip-history button.flat { padding: 2px 8px; color: #c8c8c8; }
"""


class Item:
    def __init__(self, kind, key, text=None, png=None, thumb=None, size=None):
        self.kind, self.key = kind, key
        self.text, self.png, self.thumb, self.size = text, png, thumb, size
        self.when = time.time()
        self.search = (text or "").casefold() if kind == "text" else "picture image"


def ago(when):
    s = int(time.time() - when)
    if s < 60:
        return "just now"
    if s < 3600:
        return f"{s // 60} min ago"
    if s < 86400:
        return f"{s // 3600} h ago"
    return time.strftime("%d %b", time.localtime(when))


def preview(text):
    flat = " ".join(line.strip() for line in text[:400].splitlines() if line.strip())
    return flat or "(spaces only)"


def thumbnail(png):
    loader = GdkPixbuf.PixbufLoader.new_with_type("png")

    def size_prepared(ldr, w, h):
        scale = min(1.0, THUMB / max(w, h, 1))
        ldr.set_size(max(1, int(w * scale)), max(1, int(h * scale)))

    loader.connect("size-prepared", size_prepared)
    loader.write(png)
    loader.close()
    return loader.get_pixbuf()


def png_size(png):
    if len(png) >= 24 and png[:8] == b"\x89PNG\r\n\x1a\n":
        return int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")
    return None


def run(cmd, timeout=2):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def run_ok(cmd, timeout=2):
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0 and "not support" not in done.stderr


def active_window():
    """The window that has the keyboard now: (id, WM_CLASS text), or None."""
    wid = run(["xdotool", "getactivewindow"])
    if not wid.isdigit():
        return None
    return wid, run(["xprop", "-id", wid, "WM_CLASS"]).lower()


class ClipboardHistory:
    def __init__(self, log, owned, command, changed):
        self.log, self.owned, self.changed = log, owned, changed
        self.command = command  # what Super+V runs
        self.items = []  # newest first
        self.on = None  # None until the first apply
        self.mode = "paste"
        self.clipboard = None
        self.handler = None
        self.read_timer = None
        self.reading = False
        self.again = False
        self.own_copy_at = 0.0
        self.popup = None
        self.problem = ""

    # ---- on and off ----
    def apply(self, on, mode):
        self.mode = mode
        if on == self.on:
            return
        first, self.on = self.on is None, on
        if on:
            self.problem = ""
            if Gdk.Display.get_default() is None:
                self.problem = "Needs the desktop (no display)"
                return
            self.clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
            self.handler = self.clipboard.connect("owner-change", self.on_owner_change)
            try:
                self.bind_keys()
            except Exception as e:  # noqa: BLE001 - shown in the Extras window
                self.problem = f"Couldn't set up Super+V: {e}"
                self.log(f"clipboard history: {self.problem}")
            self.log("clipboard history: on")
        else:
            self.disconnect()
            self.clear()
            try:
                self.unbind_keys()
            except Exception as e:  # noqa: BLE001
                self.problem = f"Couldn't give Super+V back: {e}"
                self.log(f"clipboard history: {self.problem}")
            if not first:
                self.log("clipboard history: off (forgotten)")

    def bind_keys(self):
        owned = self.owned
        custom = owned.settings(CUSTOM, CUSTOM_PATH)
        custom.set_string("name", "Clipboard history (Deskbond)")
        custom.set_string("command", self.command)
        custom.set_string("binding", SUPER_V)
        owned.list_remove(SHELL_KEYS, "toggle-message-tray", SUPER_V)
        owned.list_add(KEYBINDINGS, "custom-keybindings", CUSTOM_PATH)

    def unbind_keys(self):
        owned = self.owned
        owned.list_unadd(KEYBINDINGS, "custom-keybindings")
        if CUSTOM_PATH not in owned.settings(KEYBINDINGS).get_strv("custom-keybindings"):
            custom = owned.settings(CUSTOM, CUSTOM_PATH)
            for key in ("name", "command", "binding"):
                custom.reset(key)
        owned.list_restore(SHELL_KEYS, "toggle-message-tray")

    def disconnect(self):
        if self.clipboard is not None and self.handler is not None:
            self.clipboard.disconnect(self.handler)
        self.handler = None
        if self.read_timer is not None:
            GLib.source_remove(self.read_timer)
            self.read_timer = None
        if self.popup is not None:
            self.popup.hide()

    def stop(self):
        self.disconnect()
        self.items = []

    def clear(self):
        self.items = []
        if self.popup is not None and self.popup.visible():
            self.popup.refill()
        self.changed()

    def status(self):
        if not self.on:
            return {"text": self.problem or "Off", "problem": bool(self.problem)}
        if self.problem:
            return {"text": self.problem, "problem": True}
        n = len(self.items)
        return {"text": f"On: {n} item{'s' if n != 1 else ''}" if n else "On: nothing copied yet", "problem": False}

    # ---- recording ----
    def on_owner_change(self, _clipboard, _event):
        if not self.on:
            return
        if time.monotonic() - self.own_copy_at < OWN_COPY_WINDOW:
            return
        if self.read_timer is not None:
            GLib.source_remove(self.read_timer)
        self.read_timer = GLib.timeout_add(150, self.read)  # apps sometimes set it twice in a row

    def read(self):
        self.read_timer = None
        if self.reading:
            self.again = True
            return False
        self.reading = True
        self.clipboard.request_contents(Gdk.Atom.intern("TARGETS", False), self.on_targets)
        return False

    def done_reading(self):
        self.reading = False
        if self.again and self.on:
            self.again = False
            self.read()

    def on_targets(self, _clipboard, selection, *_args):
        if not self.on:
            self.done_reading()
            return
        found, atoms = selection.get_targets() if selection is not None else (False, [])
        names = {a.name() for a in atoms} if found and atoms else set()
        if not names or SECRET_HINT in names or names & FILE_TARGETS:
            self.done_reading()  # nothing, a password, or files: not kept
            return
        if names & TEXT_TARGETS:
            self.clipboard.request_text(self.on_text)
        elif PNG in names:
            self.clipboard.request_contents(Gdk.Atom.intern(PNG, False), self.on_png)
        elif any(n.startswith("image/") for n in names):
            self.clipboard.request_image(self.on_image)
        else:
            self.done_reading()

    def on_text(self, _clipboard, text, *_args):
        if self.on and text and len(text) <= MAX_TEXT and text.strip():
            key = hashlib.sha1(text.encode("utf-8", "surrogatepass")).hexdigest()
            self.add(Item("text", key, text=text))
        self.done_reading()

    def on_png(self, _clipboard, selection, *_args):
        data = selection.get_data() if selection is not None else None
        if self.on and data and len(data) <= MAX_IMAGE:
            self.add_png(bytes(data))
        else:
            self.done_reading()

    def on_image(self, _clipboard, pixbuf, *_args):
        if not self.on or pixbuf is None:
            self.done_reading()
            return

        def encode():
            try:
                ok, data = pixbuf.save_to_bufferv("png", ["compression"], ["3"])
            except GLib.Error:
                ok, data = False, b""
            GLib.idle_add(self.encoded, bytes(data) if ok else b"")

        threading.Thread(target=encode, daemon=True).start()

    def encoded(self, data):
        if self.on and data and len(data) <= MAX_IMAGE:
            self.add_png(data)
        else:
            self.done_reading()
        return False

    def add_png(self, data):
        def work():
            key = hashlib.sha1(data).hexdigest()
            try:
                thumb = thumbnail(data)
            except GLib.Error:
                thumb = None
            GLib.idle_add(self.add_picture, key, data, thumb)

        threading.Thread(target=work, daemon=True).start()

    def add_picture(self, key, data, thumb):
        if self.on and thumb is not None:
            self.add(Item("image", key, png=data, thumb=thumb, size=png_size(data)))
        self.done_reading()
        return False

    def add(self, item):
        self.items = [item] + [i for i in self.items if i.key != item.key]
        del self.items[MAX_ITEMS:]
        total = 0
        kept = []
        for i in self.items:
            if i.kind == "image":
                if total + len(i.png) > MAX_IMAGES:
                    continue
                total += len(i.png)
            kept.append(i)
        self.items = kept
        if self.popup is not None and self.popup.visible():
            self.popup.refill()
        self.changed()

    # ---- using an item ----
    def use(self, item):
        self.own_copy_at = time.monotonic()
        if item.kind == "text":
            self.clipboard.set_text(item.text, -1)
        else:
            loader = GdkPixbuf.PixbufLoader.new_with_type("png")
            loader.write(item.png)
            loader.close()
            self.clipboard.set_image(loader.get_pixbuf())
        item.when = time.time()
        self.items = [item] + [i for i in self.items if i is not item]
        self.changed()

    def remove(self, item):
        self.items = [i for i in self.items if i is not item]
        self.changed()

    def show(self, timestamp=0):
        """Super+V: open the list, or close it if it is open."""
        if not self.on:
            return "off"
        if self.popup is not None and self.popup.visible():
            self.popup.hide()
            return "closed"
        if self.popup is None:
            self.popup = Popup(self, self.forget_popup)
        self.popup.open(active_window(), timestamp)
        return "shown"

    def forget_popup(self):
        """The list closed: its window is destroyed, so it holds no memory between uses."""
        self.popup = None
        GLib.timeout_add(500, trim_memory)

    def picked(self, item, target):
        self.use(item)
        if self.mode != "paste" or target is None:
            return
        wid, wm_class = target
        keys = "ctrl+shift+v" if any(t in wm_class for t in TERMINALS) else "ctrl+v"

        def paste():
            # Off the main loop: the app reads the clipboard from this process while it pastes.
            time.sleep(0.15)
            if not run_ok(["xdotool", "windowactivate", "--sync", wid], timeout=1.5):
                run(["xdotool", "windowfocus", "--sync", wid], timeout=1.5)
            time.sleep(0.05)
            run(["xdotool", "key", "--clearmodifiers", keys])

        threading.Thread(target=paste, daemon=True).start()


STYLE = None


def trim_memory():
    try:
        import ctypes
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except (OSError, AttributeError):
        pass
    return False


class Popup:
    def __init__(self, history, on_closed):
        self.history = history
        self.on_closed = on_closed
        self.closed = False
        self.target = None
        self.had_focus = False
        global STYLE
        if STYLE is None:  # once per process
            STYLE = Gtk.CssProvider()
            STYLE.load_from_data(CSS)
            Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), STYLE,
                                                     Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
        win = self.win = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
        win.set_name("clip-history-window")
        win.set_title("Clipboard history")
        win.set_role("deskbond-clipboard")
        win.set_decorated(False)
        win.set_resizable(False)
        win.set_skip_taskbar_hint(True)
        win.set_skip_pager_hint(True)
        win.set_keep_above(True)
        win.set_type_hint(Gdk.WindowTypeHint.DIALOG)
        visual = win.get_screen().get_rgba_visual()
        if visual is not None:
            win.set_visual(visual)
        win.set_app_paintable(True)
        win.set_default_size(460, -1)

        frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        frame.set_name("clip-history")
        win.add(frame)
        head = Gtk.Box(spacing=6, margin_start=16, margin_end=8, margin_top=10, margin_bottom=6)
        title = Gtk.Label(label="Clipboard history", xalign=0)
        title.get_style_context().add_class("title")
        head.pack_start(title, True, True, 0)
        clear = Gtk.Button(label="Clear all")
        clear.get_style_context().add_class("flat")
        clear.set_relief(Gtk.ReliefStyle.NONE)
        clear.set_can_focus(False)
        clear.connect("clicked", self.on_clear)
        head.pack_end(clear, False, False, 0)
        frame.pack_start(head, False, False, 0)

        self.search = Gtk.SearchEntry(placeholder_text="Search")
        self.search.connect("search-changed", self.on_search)
        frame.pack_start(self.search, False, False, 0)

        self.list = Gtk.ListBox()
        self.list.set_selection_mode(Gtk.SelectionMode.BROWSE)
        self.list.set_activate_on_single_click(True)
        self.list.set_filter_func(self.matches)
        self.list.connect("row-activated", lambda _l, row: self.pick(row))
        self.list.set_can_focus(False)
        self.empty = Gtk.Label(label="Nothing copied yet", margin_top=18, margin_bottom=18)
        self.empty.get_style_context().add_class("dim")
        self.list.set_placeholder(self.empty)
        self.empty.show()
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_propagate_natural_height(True)
        scroll.set_max_content_height(420)
        scroll.add(self.list)
        frame.pack_start(scroll, True, True, 0)

        hint = Gtk.Label(label="Enter: " + ("paste" if history.mode == "paste" else "copy")
                         + "   ·   Delete: remove   ·   Esc: close", margin_top=6, margin_bottom=10)
        hint.get_style_context().add_class("dim")
        self.hint = hint
        frame.pack_start(hint, False, False, 0)

        win.connect("key-press-event", self.on_key)
        win.connect("focus-in-event", self.on_focus_in)
        win.connect("focus-out-event", self.on_focus_out)
        win.connect("delete-event", lambda *_a: self.hide() or True)
        frame.show_all()

    def visible(self):
        return not self.closed and self.win.get_visible()

    def refill(self):
        for row in self.list.get_children():
            self.list.remove(row)
        for item in self.history.items:
            self.list.add(self.make_row(item))
        self.list.show_all()
        self.list.invalidate_filter()
        self.select_first()

    def make_row(self, item):
        row = Gtk.ListBoxRow()
        row.item = item
        box = Gtk.Box(spacing=10)
        if item.kind == "image":
            box.pack_start(Gtk.Image.new_from_pixbuf(item.thumb), False, False, 0)
            w, h = item.size or ("?", "?")
            text = f"Picture, {w}×{h}"
        else:
            text = preview(item.text)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        rtl = Pango.find_base_dir(text, -1) == Pango.Direction.RTL  # Urdu, Arabic: lined up on the right
        label = Gtk.Label(label=text, xalign=1 if rtl else 0)
        label.set_line_wrap(True)
        label.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        label.set_lines(2)
        label.set_ellipsize(Pango.EllipsizeMode.END)
        label.set_max_width_chars(48)
        label.set_width_chars(48)
        texts.pack_start(label, False, False, 0)
        when = Gtk.Label(label=ago(item.when), xalign=0)
        when.get_style_context().add_class("dim")
        texts.pack_start(when, False, False, 0)
        box.pack_start(texts, True, True, 0)
        row.add(box)
        return row

    def matches(self, row):
        query = self.search.get_text().strip().casefold()
        return not query or all(word in row.item.search for word in query.split())

    def shown_rows(self):
        return [r for r in self.list.get_children() if r.get_child_visible()]

    def select_first(self):
        rows = self.shown_rows()
        if rows:
            self.list.select_row(rows[0])
        self.empty.set_text("No matches" if self.history.items else "Nothing copied yet")

    def on_search(self, _entry):
        self.list.invalidate_filter()
        self.select_first()

    def move(self, step):
        rows = self.shown_rows()
        if not rows:
            return
        current = self.list.get_selected_row()
        i = rows.index(current) if current in rows else -1
        row = rows[max(0, min(len(rows) - 1, i + step))]
        self.list.select_row(row)
        adj = self.list.get_parent().get_vadjustment() if hasattr(self.list.get_parent(), "get_vadjustment") else None
        if adj is not None:
            alloc = row.get_allocation()
            if alloc.y < adj.get_value():
                adj.set_value(alloc.y)
            elif alloc.y + alloc.height > adj.get_value() + adj.get_page_size():
                adj.set_value(alloc.y + alloc.height - adj.get_page_size())

    def on_key(self, _win, event):
        key = event.keyval
        if key == Gdk.KEY_Escape:
            self.hide()
            return True
        if key in (Gdk.KEY_Down, Gdk.KEY_KP_Down):
            self.move(1)
            return True
        if key in (Gdk.KEY_Up, Gdk.KEY_KP_Up):
            self.move(-1)
            return True
        if key in (Gdk.KEY_Page_Down, Gdk.KEY_Page_Up):
            self.move(5 if key == Gdk.KEY_Page_Down else -5)
            return True
        if key in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_ISO_Enter):
            row = self.list.get_selected_row()
            if row is None:
                rows = self.shown_rows()
                row = rows[0] if rows else None
            if row is not None:
                self.pick(row)
            return True
        if key in (Gdk.KEY_Delete, Gdk.KEY_KP_Delete) and not self.search.get_text():
            row = self.list.get_selected_row()
            if row is not None:
                rows = self.shown_rows()
                i = rows.index(row) if row in rows else 0
                self.history.remove(row.item)
                self.list.remove(row)
                rows = self.shown_rows()
                if rows:
                    self.list.select_row(rows[min(i, len(rows) - 1)])
                self.empty.set_text("No matches" if self.history.items else "Nothing copied yet")
            return True
        return False  # typing goes to the search box

    def on_clear(self, _button):
        self.history.clear()
        self.search.set_text("")
        self.search.grab_focus()

    def pick(self, row):
        target = self.target
        self.hide()
        self.history.picked(row.item, target)

    def on_focus_in(self, *_args):
        self.had_focus = True
        return False

    def on_focus_out(self, *_args):
        if self.had_focus:
            GLib.timeout_add(120, self.close_if_away)
        return False

    def close_if_away(self):
        if self.visible() and not self.win.is_active():
            self.hide()
        return False

    def open(self, target, timestamp=0):
        self.target = target
        self.had_focus = False
        self.hint.set_text("Enter: " + ("paste" if self.history.mode == "paste" else "copy")
                           + "   ·   Delete: remove   ·   Esc: close")
        self.search.set_text("")
        self.refill()
        # On the monitor with the mouse pointer, a little above the middle.
        display = Gdk.Display.get_default()
        _screen, x, y = display.get_default_seat().get_pointer().get_position()
        monitor = display.get_monitor_at_point(x, y) or display.get_primary_monitor() or display.get_monitor(0)
        area = monitor.get_workarea()
        self.win.realize()
        width = max(460, self.win.get_preferred_width()[1])
        height = min(560, max(200, self.win.get_preferred_height()[1]))
        self.win.move(area.x + (area.width - width) // 2, area.y + max(0, (area.height - height) // 3))
        self.win.show()
        gdk_win = self.win.get_window()
        when = timestamp or (GdkX11.x11_get_server_time(gdk_win) if isinstance(gdk_win, GdkX11.X11Window) else 0)
        self.win.present_with_time(when)
        self.search.grab_focus()

    def hide(self):
        if self.closed:
            return
        self.closed = True
        self.target = None
        self.win.hide()
        self.win.destroy()
        self.on_closed()


def shortcut_command(python, script):
    return f"{shlex.quote(python)} -I {shlex.quote(script)} clipboard show"
