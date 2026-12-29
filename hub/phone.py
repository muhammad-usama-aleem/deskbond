"""phone.py - the phone (paired in GSConnect) for the Island's Phone tab and the battery
widget. It reads whether the phone is connected, its name and its battery; it asks GSConnect only when a button
is pressed: ring the phone, send it the clipboard, send it files. Nothing on the phone is changed, and GSConnect
is never started from here (if it isn't running, the tab says so).

Loaded by extras.py; the Island tab is island.py's, the drop window here."""
import os
import subprocess

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

import desktop  # noqa: E402

# The EXTRAS_* variables are only for tests.
SERVICE = os.environ.get("EXTRAS_GSCONNECT") or "org.gnome.Shell.Extensions.GSConnect"
ROOT = "/org/gnome/Shell/Extensions/GSConnect"
DEVICE = "org.gnome.Shell.Extensions.GSConnect.Device"
ACTIONS = "org.gtk.Actions"
MIRROR = [os.environ.get("EXTRAS_PHONE_MIRROR") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bin/phone-mirror")]
MAX_FILES = 20
NO_START = Gio.DBusCallFlags.NO_AUTO_START


class Phone:
    def __init__(self, conn, log, changed):
        self.conn, self.log, self.changed = conn, log, changed
        self.running = False  # GSConnect is
        self.devices = {}  # object path -> {"name", "connected", "paired"}
        self.path = None  # the phone shown: the connected paired one, else a paired one
        self.battery = None  # (percent, charging) once GSConnect tells
        self.subs, self.watch = [], 0

    # ---- following GSConnect ----
    def start(self):
        if self.conn is None or self.watch:
            return
        self.watch = Gio.bus_watch_name_on_connection(self.conn, SERVICE, Gio.BusNameWatcherFlags.NONE,
                                                      self.on_appeared, self.on_vanished)
        for iface, member, path in (("org.freedesktop.DBus.ObjectManager", "InterfacesAdded", ROOT),
                                    ("org.freedesktop.DBus.ObjectManager", "InterfacesRemoved", ROOT),
                                    ("org.freedesktop.DBus.Properties", "PropertiesChanged", None),
                                    (ACTIONS, "Changed", None)):
            self.subs.append(self.conn.signal_subscribe(
                SERVICE, iface, member, path, None,
                Gio.DBusSignalFlags.NONE, self.on_signal))

    def stop(self):
        if self.conn is not None:
            for sub in self.subs:
                self.conn.signal_unsubscribe(sub)
        self.subs = []
        if self.watch:
            Gio.bus_unwatch_name(self.watch)
            self.watch = 0

    def on_appeared(self, *_args):
        self.running = True
        self.reload()

    def on_vanished(self, *_args):
        self.running = False
        self.devices, self.path, self.battery = {}, None, None
        self.changed()

    def reload(self):
        self.conn.call(SERVICE, ROOT, "org.freedesktop.DBus.ObjectManager", "GetManagedObjects", None,
                       GLib.VariantType.new("(a{oa{sa{sv}}})"), NO_START, 3000, None, self.on_objects)

    def on_objects(self, conn, result):
        try:
            objects = conn.call_finish(result).unpack()[0]
        except GLib.Error as e:
            self.log(f"phone: GSConnect didn't answer: {e.message}")
            objects = {}
        self.devices = {}
        for path, ifaces in objects.items():
            props = ifaces.get(DEVICE)
            if props is not None:
                self.devices[path] = {"name": str(props.get("Name", "")), "connected": bool(props.get("Connected")),
                                      "paired": bool(props.get("Paired"))}
        self.pick()

    def pick(self):
        paired = [p for p, d in self.devices.items() if d["paired"]]
        connected = [p for p in paired if self.devices[p]["connected"]]
        path = (connected or paired or [None])[0]
        if path != self.path:
            self.path, self.battery = path, None
        if self.path and self.devices[self.path]["connected"]:
            self.read_battery()
        else:
            self.battery = None
        self.changed()

    def read_battery(self):
        self.conn.call(SERVICE, self.path, ACTIONS, "Describe", GLib.Variant("(s)", ("battery",)),
                       GLib.VariantType.new("((bgav))"), NO_START, 3000, None, self.on_battery, self.path)

    def on_battery(self, conn, result, path):
        try:
            _enabled, _type, state = conn.call_finish(result).unpack()[0]
        except GLib.Error:
            state = []  # its battery plugin is off: no battery shown
        if path == self.path:
            self.battery = self.battery_of(state[0] if state else None)
            self.changed()

    @staticmethod
    def battery_of(state):
        """GSConnect's battery state (charging, icon, percent, time) -> (percent, charging), or None."""
        try:
            charging, _icon, level, _time = state
        except (TypeError, ValueError):
            return None
        return (int(level), bool(charging)) if isinstance(level, int) and 0 <= level <= 100 else None

    def on_signal(self, _conn, _sender, path, iface, member, params):
        if member in ("InterfacesAdded", "InterfacesRemoved"):
            self.reload()
        elif member == "PropertiesChanged" and params.unpack()[0] == DEVICE and path in self.devices:
            changes = params.unpack()[1]
            dev = self.devices[path]
            dev.update({k: v for k, v in (("name", changes.get("Name")), ("connected", changes.get("Connected")),
                                          ("paired", changes.get("Paired"))) if v is not None})
            self.pick()
        elif iface == ACTIONS and member == "Changed" and path == self.path:
            states = params.unpack()[2]
            if "battery" in states:
                self.battery = self.battery_of(states["battery"])
                self.changed()

    # ---- what the tab and the widget show ----
    def report(self):
        dev = self.devices.get(self.path)
        if not self.running:
            problem = "no-gsconnect"
        elif dev is None:
            problem = "no-phone"
        elif not dev["connected"]:
            problem = "away"
        else:
            problem = ""
        return {"name": dev["name"] if dev else "", "connected": bool(dev and dev["connected"]),
                "battery": self.battery[0] if self.battery else None,
                "charging": self.battery[1] if self.battery else False, "problem": problem}

    # ---- asked from the tab (each returns "" or what is wrong) ----
    def ready(self):
        dev = self.devices.get(self.path)
        if not self.running:
            return "GSConnect isn't running"
        if dev is None:
            return "No phone is paired in GSConnect"
        if not dev["connected"]:
            return f"{dev['name']} is out of reach"
        return ""

    def activate(self, action, parameter=None):
        params = GLib.Variant("(sava{sv})", (action, [parameter] if parameter is not None else [], {}))
        self.conn.call(SERVICE, self.path, ACTIONS, "Activate", params, None, NO_START, 5000, None,
                       lambda c, r: self.finished(c, r, action))

    def finished(self, conn, result, action):
        try:
            conn.call_finish(result)
        except GLib.Error as e:
            self.log(f"phone: {action} didn't work: {e.message}")

    def ring(self):
        problem = self.ready()
        if not problem:
            self.activate("ring")
        return problem

    def send_clipboard(self):
        problem = self.ready()
        if not problem:
            self.activate("clipboardPush")
        return problem

    def send_files(self, paths):
        """-> (sent, folders left out, too many left out, problem)"""
        problem = self.ready()
        if problem:
            return 0, 0, 0, problem
        files = [p for p in paths if os.path.isfile(p)]
        folders = sum(1 for p in paths if os.path.isdir(p))
        for path in files[:MAX_FILES]:
            self.activate("shareFile", GLib.Variant("(sb)", (GLib.filename_to_uri(path, None), False)))
        return min(len(files), MAX_FILES), folders, max(0, len(files) - MAX_FILES), ""

    def mirror(self):
        try:
            subprocess.Popen(MIRROR, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
        except OSError as e:
            return f"The phone mirror couldn't start: {e.strerror or e}"
        return ""


class DropZone:
    """GNOME Shell never takes an X11 drop, so this window lies over the Phone tab's drop area (only that, so
    the tab's buttons stay clickable). Like the shelf, it is a utility window, not a menu."""

    CSS = b"""
    .phone-drop { background: transparent; }
    .phone-drop .zone { border-radius: 16px; border: 2px dashed rgba(255,255,255,0.16); }
    .phone-drop .zone.over { border-color: rgba(255,255,255,0.65); background-color: rgba(255,255,255,0.06); }
    .phone-drop label { color: #a9a9b4; font-size: 13px; }
    """
    TARGETS = [Gtk.TargetEntry.new("text/uri-list", 0, 0)]

    def __init__(self, on_drop):
        self.on_drop = on_drop
        self.win = self.label = None
        self.text = ""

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
        win.set_title("Island phone drop")
        win.get_style_context().add_class("phone-drop")
        if screen.get_rgba_visual() is not None:
            win.set_visual(screen.get_rgba_visual())
            win.set_app_paintable(True)
            win.connect("draw", self.clear)
        self.zone = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.zone.get_style_context().add_class("zone")
        self.label = Gtk.Label(label=self.text, justify=Gtk.Justification.CENTER)
        self.zone.pack_start(self.label, True, True, 0)
        win.add(self.zone)
        win.drag_dest_set(Gtk.DestDefaults.ALL, self.TARGETS, Gdk.DragAction.COPY | Gdk.DragAction.LINK)
        win.connect("drag-motion", lambda *_: self.zone.get_style_context().add_class("over"))
        win.connect("drag-leave", lambda *_: self.zone.get_style_context().remove_class("over"))
        win.connect("drag-data-received", self.dropped)
        self.zone.show_all()
        return True

    @staticmethod
    def clear(_win, cr):
        cr.set_operator(0)  # the island's own panel shows through
        cr.paint()
        cr.set_operator(2)
        return False

    def show(self, rect, text):
        self.text = text
        if self.win is None and not self.build():
            return
        self.label.set_text(text)
        x, y, w, h = rect
        self.win.set_size_request(w, h)
        self.win.resize(w, h)
        self.win.move(x, y)
        self.win.show()

    def say(self, text):
        if self.label is not None:
            self.label.set_text(text)

    def hide(self):
        if self.win is not None:
            self.win.destroy()
            self.win = self.label = None

    def dropped(self, _win, ctx, _x, _y, data, _info, time):
        paths = []
        for uri in data.get_uris() or []:
            try:
                path, _host = GLib.filename_from_uri(uri)
            except GLib.Error:
                continue  # not a local file
            paths.append(path)
        self.zone.get_style_context().remove_class("over")
        Gtk.drag_finish(ctx, bool(paths), False, time)
        if paths:
            self.on_drop(paths)
