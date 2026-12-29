"""desktop.py - the main laptop's screen and look switches in Deskbond's Extras window.

Loaded by the hub in extras.py (never by the other laptop's agent):

  SmoothScreen        the fastest rate on the charger and 60 Hz on battery, through Mutter's display API.
                      Only temporary configurations are applied, so GNOME's saved monitors.xml is
                      never rewritten and no "Keep these changes?" question appears.
  Fonts               Inter for the desktop, JetBrains Mono for terminals and code views.
  RoundedCorners      switches the "Rounded Window Corners Reborn" GNOME add-on on and off.
  StartupDesktop      switches our add-on startup@deskbond, which keeps GNOME from opening the
                      overview after login when add-ons that start before Ubuntu's dock make the dock late.
  DayNightWallpaper   two pictures that fade into each other around sunrise and sunset,
                      using GNOME's own timed-slideshow wallpaper format.

Every change to the user's GNOME settings goes through OwnedSettings, which keeps the value it
replaced in ~/.local/state/deskbond/desktop.json and puts it back on switch-off, unless
the user has changed that setting since (then their change stays).
"""
import datetime
import hashlib
import json
import math
import os
import subprocess
import sys
import threading
import time
from xml.sax.saxutils import escape

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, Gio, GLib, Pango  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # -I leaves our own folder out
import config  # noqa: E402

HOME = os.path.expanduser("~")
STATE_DIR = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.join(HOME, ".local/state"),
                         "deskbond")
STATE_FILE = os.path.join(STATE_DIR, "desktop.json")
DATA_DIR = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.join(HOME, ".local/share"),
                        "deskbond")
WALLPAPER_DIR = os.path.join(DATA_DIR, "wallpaper")
PICTURES = (os.environ.get("EXTRAS_PICTURES")
            or GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES)
            or os.path.join(HOME, "Pictures"))
PICTURE_TYPES = (".jpg", ".jpeg", ".png", ".webp")
MAX_PICTURES = 300  # choices listed in the Extras window
DARKER = ":darker"  # night picture choice: the day picture, made darker
NO_PICTURE = ":none"  # the only choice when the Pictures folder has none

CFG = config.load()
SUN_UNKNOWN = 6 * 60, 18 * 60  # sunrise and sunset where no position is set
FADE = 3600  # seconds each fade takes, centred on sunrise and on sunset

MUTTER = ("org.gnome.Mutter.DisplayConfig", "/org/gnome/Mutter/DisplayConfig", "org.gnome.Mutter.DisplayConfig")
UPOWER = ("org.freedesktop.UPower", "/org/freedesktop/UPower", "org.freedesktop.UPower")
LOGIND = ("org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager")
# GNOME Shell's own add-on interface (what `gnome-extensions` uses). The bus name
# org.gnome.Shell.Extensions is a different, start-on-demand helper.
SHELL_EXTENSIONS = ("org.gnome.Shell", "/org/gnome/Shell", "org.gnome.Shell.Extensions")
TEMPORARY = 1  # ApplyMonitorsConfig method: not saved, and no confirmation question

INTERFACE = "org.gnome.desktop.interface"
FONT_KEYS = [(INTERFACE, "font-name", "Inter"), (INTERFACE, "document-font-name", "Inter"),
             (INTERFACE, "monospace-font-name", "JetBrains Mono"),
             ("org.gnome.desktop.wm.preferences", "titlebar-font", "Inter")]
FONT_FAMILIES = ("Inter", "JetBrains Mono")

ROUNDED_CORNERS = "rounded-window-corners@fxgn"
STARTUP = "startup@deskbond"
EXTENSION_STATES = {1: "enabled", 2: "disabled", 3: "error", 4: "out of date", 5: "downloading",
                    6: "initialized", 7: "disabling", 8: "enabling", 99: "uninstalled"}

BACKGROUND = "org.gnome.desktop.background"
WALLPAPER_KEYS = ("picture-uri", "picture-uri-dark", "picture-options")


def ok(text="Off"):
    return {"text": text, "problem": False}


def problem(text):
    return {"text": text, "problem": True}


def bus(kind):
    try:
        return Gio.bus_get_sync(kind, None)
    except GLib.Error:
        return None


def call(conn, target, method, params=None, reply=None, timeout=5000):
    name, path, interface = target
    return conn.call_sync(name, path, interface, method, params,
                          GLib.VariantType.new(reply) if reply else None,
                          Gio.DBusCallFlags.NO_AUTO_START, timeout, None)


def get_property(conn, target, prop, timeout=3000):
    name, path, interface = target
    reply = conn.call_sync(name, path, "org.freedesktop.DBus.Properties", "Get",
                           GLib.Variant("(ss)", (interface, prop)), GLib.VariantType.new("(v)"),
                           Gio.DBusCallFlags.NO_AUTO_START, timeout, None)
    return reply.unpack()[0]


def subscribe(conn, target, member, callback, interface=None, arg0=None):
    name, path, own_interface = target
    return conn.signal_subscribe(name, interface or own_interface, member, path, arg0,
                                 Gio.DBusSignalFlags.NONE, callback)


def clock(minutes):
    minutes = int(round(minutes)) % (24 * 60)
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


# ---- sunrise and sunset ----
def placed():
    """Whether config.json says where this laptop is."""
    return CFG["latitude"] is not None


def sun_times(day):
    """Sunrise and sunset on `day`, in minutes after local midnight (NOAA's solar equations),
    or 06:00 and 18:00 if config.json has no position."""
    if not placed():
        return SUN_UNKNOWN
    lat, lon = CFG["latitude"], CFG["longitude"]
    noon = datetime.datetime(day.year, day.month, day.day, 12)
    offset = noon.astimezone().utcoffset().total_seconds() / 3600  # this day's, so summer time counts
    n = day.timetuple().tm_yday
    g = 2 * math.pi / 365 * (n - 1)  # fractional year, at noon
    eqtime = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                       - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
            + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    phi = math.radians(lat)
    cos_ha = (math.cos(math.radians(90.833)) / (math.cos(phi) * math.cos(decl))
              - math.tan(phi) * math.tan(decl))
    ha = math.degrees(math.acos(max(-1.0, min(1.0, cos_ha))))
    sunrise = 720 - 4 * (lon + ha) - eqtime + offset * 60
    sunset = 720 - 4 * (lon - ha) - eqtime + offset * 60
    return sunrise, sunset


# ---- pictures for the Extras window ----
def picture_folders():
    """Pictures' "wallpapers" folders first, then Pictures itself (not Camera, Screenshots...)."""
    try:
        subs = sorted((n for n in os.listdir(PICTURES) if n.casefold().startswith("wallpaper")
                       and os.path.isdir(os.path.join(PICTURES, n))), key=str.casefold)
    except OSError:
        return []
    return subs + [""]


def picture_files():
    """Picture paths, relative to the Pictures folder."""
    found = []
    for folder in picture_folders():
        try:
            names = os.listdir(os.path.join(PICTURES, folder))
        except OSError:
            continue
        found += [os.path.join(folder, n) for n in sorted(names, key=str.casefold)
                  if n.lower().endswith(PICTURE_TYPES) and not n.startswith(".")
                  and os.path.isfile(os.path.join(PICTURES, folder, n))]
    return found[:MAX_PICTURES]


def shorten(name, limit=40):
    if len(name) <= limit:
        return name
    tail = 12
    return f"{name[:limit - tail - 1].rstrip()}…{name[-tail:]}"


def picture_label(rel):
    folder, name = os.path.split(rel)
    return f"{shorten(name, 34)} ({folder})" if folder else shorten(name)


def picture_path(rel):
    """The full path of a picture choice, if it is still inside the Pictures folder."""
    root = os.path.realpath(PICTURES)
    path = os.path.realpath(os.path.join(root, rel))
    return path if path.startswith(root + os.sep) and os.path.isfile(path) else None


def picture_rows():
    """The day and night picture rows, with what the Pictures folder holds now."""
    names = picture_files()
    choices = [{"value": n, "label": picture_label(n)} for n in names]
    day_default = names[0] if names else NO_PICTURE
    return [
        {"key": "day_picture", "label": "Day picture", "default": day_default,
         "choices": choices or [{"value": NO_PICTURE, "label": "No pictures in your Pictures folder"}],
         "help": "Pictures in your Pictures folder and its wallpapers folder are listed here."},
        {"key": "night_picture", "label": "Night picture", "default": DARKER,
         "choices": [{"value": DARKER, "label": "The day picture, made darker"}] + choices,
         "help": "Shown from about half an hour after sunset until half an hour before sunrise."},
    ]


# ---- settings this program changed, and what they were before ----
class OwnedSettings:
    def __init__(self, log, write_file):
        self.log, self.write_file = log, write_file
        self.entries = {}  # "schema|path|key" -> {"type", "original", "ours"}
        self.other = {}  # feature state: "added"/"removed" list items, the screen's earlier modes
        self.broken = ""
        self.cache = {}
        self.load()

    def load(self):
        try:
            with open(STATE_FILE, encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            data = {}
        except (OSError, ValueError) as e:
            self.broken = f"The saved look settings ({STATE_FILE}) can't be read: {e}"
            return
        if (not isinstance(data, dict) or not isinstance(data.get("settings", {}), dict)
                or not isinstance(data.get("other", {}), dict)):
            self.broken = f"The saved look settings ({STATE_FILE}) are damaged"
            return
        self.entries, self.other = data.get("settings", {}), data.get("other", {})

    def save(self):
        if self.broken:
            return False
        text = json.dumps({"settings": self.entries, "other": self.other}, indent=1, ensure_ascii=False)
        if not self.write_file(STATE_FILE, text + "\n"):
            return False
        try:
            os.chmod(STATE_FILE, 0o600)
        except OSError:
            pass
        return True

    def check(self):
        if self.broken:
            raise RuntimeError(f"{self.broken}. Nothing is changed until it's deleted.")

    def settings(self, schema, path=None):
        if (schema, path) not in self.cache:
            source = Gio.SettingsSchemaSource.get_default()
            found = source.lookup(schema, True) if source else None
            if found is None:
                raise LookupError(f"the GNOME setting {schema} isn't installed")
            self.cache[(schema, path)] = Gio.Settings.new_full(found, None, path)
        return self.cache[(schema, path)]

    @staticmethod
    def ident(schema, key, path=None):
        return f"{schema}|{path or ''}|{key}"

    @staticmethod
    def parse(entry, field):
        try:
            return GLib.Variant.parse(GLib.VariantType.new(entry["type"]), entry[field], None, None)
        except (GLib.Error, KeyError, TypeError):
            return None

    def get(self, schema, key, path=None):
        return self.settings(schema, path).get_value(key)

    def take(self, schema, key, value, path=None):
        """Give a setting our value (a Python value of the key's type). Returns "ok", or "theirs"
        when someone changed it after we set it: then it is left alone."""
        self.check()
        s = self.settings(schema, path)
        current = s.get_value(key)
        value = GLib.Variant(current.get_type_string(), value)
        ident = self.ident(schema, key, path)
        entry = self.entries.get(ident)
        if entry is not None:
            ours = self.parse(entry, "ours")
            if ours is None or not current.equal(ours):
                return "theirs"
            if ours.equal(value):
                return "ok"
        else:
            entry = {"type": current.get_type_string(), "original": current.print_(False)}
        entry["ours"] = value.print_(False)
        self.entries[ident] = entry
        if not self.save():  # saved first, so even a crash right after can put it back
            raise RuntimeError(f"couldn't save {STATE_FILE}")
        if not current.equal(value):
            s.set_value(key, value)
            Gio.Settings.sync()
        return "ok"

    def holds(self, schema, key, path=None):
        entry = self.entries.get(self.ident(schema, key, path))
        ours = self.parse(entry, "ours") if entry else None
        return ours is not None and self.get(schema, key, path).equal(ours)

    def give_back(self, schema, key, path=None):
        """Put the original value back if the setting still has ours. Returns "restored", "kept"
        (someone changed it since: theirs stays) or "none" (we never changed it)."""
        self.check()
        ident = self.ident(schema, key, path)
        entry = self.entries.get(ident)
        if entry is None:
            return "none"
        result = "kept"
        ours, original = self.parse(entry, "ours"), self.parse(entry, "original")
        s = self.settings(schema, path)
        if ours is not None and original is not None and s.get_value(key).equal(ours):
            s.set_value(key, original)
            Gio.Settings.sync()
            result = "restored"
        del self.entries[ident]
        self.save()
        return result

    # List settings (keyboard shortcuts): items are added or taken out, not the whole list, so
    # whatever else the user changes in the list meanwhile is kept.
    def list_add(self, schema, key, item, path=None):
        self.check()
        ident = self.ident(schema, key, path)
        added = self.other.setdefault("added", {})
        if added.get(ident) != item:
            added[ident] = item
            if not self.save():
                raise RuntimeError(f"couldn't save {STATE_FILE}")
        s = self.settings(schema, path)
        current = list(s.get_strv(key))
        if item not in current:
            s.set_strv(key, current + [item])
            Gio.Settings.sync()

    def list_unadd(self, schema, key, path=None):
        self.check()
        ident = self.ident(schema, key, path)
        item = self.other.get("added", {}).pop(ident, None)
        if item is None:
            return
        s = self.settings(schema, path)
        current = list(s.get_strv(key))
        if item in current:
            s.set_strv(key, [i for i in current if i != item])
            Gio.Settings.sync()
        self.save()

    def list_remove(self, schema, key, item, path=None):
        self.check()
        s = self.settings(schema, path)
        current = list(s.get_strv(key))
        if item not in current:
            return
        ident = self.ident(schema, key, path)
        self.other.setdefault("removed", {})[ident] = item
        if not self.save():
            raise RuntimeError(f"couldn't save {STATE_FILE}")
        s.set_strv(key, [i for i in current if i != item])
        Gio.Settings.sync()

    def list_restore(self, schema, key, path=None):
        self.check()
        ident = self.ident(schema, key, path)
        item = self.other.get("removed", {}).pop(ident, None)
        if item is None:
            return
        s = self.settings(schema, path)
        current = list(s.get_strv(key))
        if item not in current:
            s.set_strv(key, [item] + current)
            Gio.Settings.sync()
        self.save()


# ---- 1. smooth screen ----
class SmoothScreen:
    def __init__(self, desktop):
        self.desktop = desktop
        self.on = None  # None until the first apply
        self.subs = []
        self.timer = None
        self.reasons = set()
        self.ours = None  # (monitor set, mode id) that we set or found already right
        self.on_battery = None
        self.grace_until = 0.0  # after a resume or a GNOME restart, mode changes are GNOME's, not the user's
        self.name_watch = self.mutter = None
        self.status = ok()

    def store(self):
        return self.desktop.owned.other.setdefault("screen", {})

    def apply(self, on):
        if on == self.on:
            return
        self.on = on
        if on:
            self.status = ok("Starting…")
            session = self.desktop.session
            if session is not None:
                self.subs.append((session, subscribe(session, MUTTER, "MonitorsChanged", self.on_monitors)))
                self.name_watch = Gio.bus_watch_name_on_connection(
                    session, MUTTER[0], Gio.BusNameWatcherFlags.NONE, self.on_mutter_started, None)
            system = self.desktop.system
            if system is not None:
                self.subs.append((system, subscribe(system, UPOWER, "PropertiesChanged", self.on_power,
                                                    interface="org.freedesktop.DBus.Properties",
                                                    arg0=UPOWER[2])))
            self.later(0, "switched on")
        else:
            self.unsubscribe()
            if self.store().get("before"):
                self.put_back()
            self.status = ok()

    def unsubscribe(self):
        for conn, sub in self.subs:
            conn.signal_unsubscribe(sub)
        self.subs = []
        if self.name_watch is not None:
            Gio.bus_unwatch_name(self.name_watch)
            self.name_watch = None
        if self.timer is not None:
            GLib.source_remove(self.timer)
            self.timer = None
        self.reasons = set()

    def stop(self):
        self.unsubscribe()

    def on_mutter_started(self, _conn, _name, owner):
        """A GNOME Shell restart can bring back the saved 60 Hz: not the user's pick, so fix it."""
        before, self.mutter = self.mutter, owner
        if before not in (None, owner) or self.status["problem"]:
            self.ours = None
            self.resumed()

    def on_monitors(self, *_args):
        self.later(700, "monitors")

    def on_power(self, _conn, _sender, _path, _iface, _signal, params):
        _interface, changed, invalidated = params.unpack()
        if "OnBattery" in changed or "OnBattery" in invalidated:
            self.later(2000, "power")  # waits out a plug that bounces

    def resumed(self):
        if self.on:
            self.grace_until = time.monotonic() + 15
            self.later(3000, "resume")

    def later(self, ms, reason):
        self.reasons.add(reason)
        if self.timer is not None:
            GLib.source_remove(self.timer)
        self.timer = GLib.timeout_add(ms, self.run_check)

    def run_check(self):
        self.timer = None
        reasons, self.reasons = self.reasons, set()
        if not self.on:
            return False
        try:
            self.check(reasons)
        except GLib.Error as e:
            self.status = problem(f"Can't change the refresh rate: {e.message}")
        except Exception as e:  # noqa: BLE001 - shown in the Extras window, the service keeps going
            self.status = problem(f"Can't change the refresh rate: {e}")
        if self.status["problem"]:
            self.desktop.log(f"smooth screen: {self.status['text']}")
        self.desktop.changed()
        return False

    # Mutter's state, as plain Python.
    def read_state(self):
        if self.desktop.session is None:
            raise RuntimeError("no session bus")
        serial, monitors, logical, props = call(self.desktop.session, MUTTER, "GetCurrentState",
                                                reply="(ua((ssss)a(siiddada{sv})a{sv})a(iiduba(ssss)a{sv})a{sv})").unpack()
        mons = {}
        for (connector, _vendor, _product, _serial), modes, mprops in monitors:
            mons[connector] = {
                "builtin": bool(mprops.get("is-builtin")) or connector.startswith(("eDP", "LVDS", "DSI")),
                "underscan": bool(mprops.get("is-underscanning")),
                "modes": [{"id": m[0], "w": m[1], "h": m[2], "rate": m[3],
                           "current": bool(m[6].get("is-current")), "interlaced": bool(m[6].get("is-interlaced"))}
                          for m in modes]}
        return {"serial": serial, "monitors": mons, "logical": logical, "props": props}

    @staticmethod
    def current_mode(monitor):
        return next((m for m in monitor["modes"] if m["current"]), None)

    def laptop(self, state):
        """The built-in screen's name and current mode, if it is on; and the active monitor set."""
        active = sorted({spec[0] for lm in state["logical"] for spec in lm[5]})
        for connector in active:
            mon = state["monitors"].get(connector)
            if mon and mon["builtin"]:
                current = self.current_mode(mon)
                if current is not None:
                    return connector, mon, current, ",".join(active)
        return None

    @staticmethod
    def pick(monitor, current, on_battery):
        same = [m for m in monitor["modes"] if m["w"] == current["w"] and m["h"] == current["h"]
                and not m["interlaced"]]
        if not same:
            return current
        if on_battery:
            return min(same, key=lambda m: (abs(m["rate"] - 60), m["rate"]))
        return max(same, key=lambda m: m["rate"])

    def battery(self):
        if self.desktop.system is None:
            raise RuntimeError("no system bus")
        return bool(get_property(self.desktop.system, UPOWER, "OnBattery"))

    def describe(self, rate, on_battery):
        return ok(f"On: {round(rate)} Hz " + ("to save battery" if on_battery else "(on the charger)"))

    def check(self, reasons):
        state = self.read_state()
        try:
            on_battery = self.battery()
        except (GLib.Error, RuntimeError) as e:
            self.status = problem(f"Can't tell whether the charger is in: {getattr(e, 'message', e)}")
            return
        power_changed = self.on_battery is not None and on_battery != self.on_battery
        self.on_battery = on_battery
        found = self.laptop(state)
        if found is None:
            self.ours = None
            self.status = ok("On: the laptop screen is off right now")
            return
        connector, mon, current, monitor_set = found
        store = self.store()
        paused = store.get("paused")
        if paused and (power_changed or "switched on" in reasons or paused.get("set") != monitor_set
                       or paused.get("battery") != on_battery):
            store.pop("paused", None)  # a plug, unplug or new setup ends the user's own pick
            self.desktop.owned.save()
            paused = None
        if (not paused and "monitors" in reasons and not power_changed and self.ours is not None
                and self.ours[0] == monitor_set and current["id"] != self.ours[1]
                and time.monotonic() > self.grace_until):
            paused = store["paused"] = {"set": monitor_set, "battery": on_battery}
            self.desktop.owned.save()
            self.desktop.log("the refresh rate was changed elsewhere: leaving it until the next plug or unplug")
        if paused:
            self.ours = None
            self.status = ok(f"Paused at {round(current['rate'])} Hz: you picked a rate in Settings. "
                             "It takes over again at the next plug or unplug.")
            return
        target = self.pick(mon, current, on_battery)
        if target["id"] == current["id"]:
            self.ours = (monitor_set, current["id"])
            self.status = self.describe(current["rate"], on_battery)
            return
        before = store.setdefault("before", {})
        if monitor_set not in before:
            before[monitor_set] = current["id"]
            self.desktop.owned.check()
            if not self.desktop.owned.save():
                raise RuntimeError("couldn't save the screen's earlier mode")
        self.ours = (monitor_set, target["id"])
        self.set_mode(state, connector, target["id"])
        self.desktop.log(f"laptop screen: {round(target['rate'])} Hz ({'battery' if on_battery else 'charger'})")
        self.status = self.describe(target["rate"], on_battery)

    def set_mode(self, state, connector, mode_id, retried=False):
        logical = []
        for x, y, scale, transform, primary, monitors, _props in state["logical"]:
            specs = []
            for spec in monitors:
                name = spec[0]
                mon = state["monitors"].get(name)
                if name == connector:
                    mid = mode_id
                else:
                    cur = self.current_mode(mon) if mon else None
                    if cur is None:
                        raise RuntimeError(f"{name} has no current mode")
                    mid = cur["id"]
                props = {"enable_underscanning": GLib.Variant("b", True)} if mon and mon["underscan"] else {}
                specs.append((name, mid, props))
            logical.append((x, y, scale, transform, primary, specs))
        try:
            call(self.desktop.session, MUTTER, "ApplyMonitorsConfig",
                 GLib.Variant("(uua(iiduba(ssa{sv}))a{sv})", (state["serial"], TEMPORARY, logical, {})))
        except GLib.Error as e:
            if retried or "stale" not in e.message.lower():
                raise
            fresh = self.read_state()
            if self.laptop(fresh) is None:
                raise
            self.set_mode(fresh, connector, mode_id, retried=True)

    def put_back(self):
        """Switched off: the rate from before we changed it, if the screen still has ours."""
        store = self.store()
        before = store.get("before", {})
        try:
            if before and not store.get("paused"):  # paused: the rate is the user's own pick
                state = self.read_state()
                found = self.laptop(state)
                if found is not None:
                    connector, mon, current, monitor_set = found
                    original = before.get(monitor_set)
                    ours = self.ours
                    if ours is None:  # switched off while the service wasn't running
                        ours = (monitor_set, self.pick(mon, current, self.battery())["id"])
                    if (ours == (monitor_set, current["id"]) and original and original != current["id"]
                            and any(m["id"] == original for m in mon["modes"])):
                        self.set_mode(state, connector, original)
                        self.desktop.log("laptop screen: back to its earlier refresh rate")
        except (GLib.Error, RuntimeError) as e:
            self.desktop.log(f"smooth screen: couldn't put the earlier rate back: {getattr(e, 'message', e)}")
        self.ours = None
        self.desktop.owned.other.pop("screen", None)
        self.desktop.owned.save()


# ---- 2. fonts ----
def restyle(original, family):
    """'Ubuntu Sans Bold 11' with Inter -> 'Inter Bold 11': the style and size are kept."""
    desc = Pango.FontDescription.from_string(original or "")
    desc.set_family(family)
    if not desc.get_size():
        desc.set_size(11 * Pango.SCALE)
    return desc.to_string()


class Fonts:
    def __init__(self, desktop):
        self.desktop = desktop
        self.on = False
        self.status = ok()
        self.installed_at = 0.0
        self.installed = False

    def fonts_installed(self):
        if self.installed or time.monotonic() - self.installed_at < 30:
            return self.installed
        self.installed_at = time.monotonic()
        try:
            out = subprocess.run(["fc-list", ":", "family"], capture_output=True, text=True, timeout=10).stdout
        except (OSError, subprocess.SubprocessError):
            return False
        families = {f.strip() for line in out.splitlines() for f in line.split(",")}
        self.installed = all(f in families for f in FONT_FAMILIES)
        return self.installed

    def apply(self, on):
        owned = self.desktop.owned
        if not on:
            results = [owned.give_back(schema, key) for schema, key, _family in FONT_KEYS]
            if "restored" in results:
                self.desktop.log("fonts: back to the earlier ones")
            self.on = False
            self.status = ok()
            return
        if not self.fonts_installed():
            self.status = problem("The fonts aren't installed (Inter and JetBrains Mono)")
            return
        theirs = 0
        for schema, key, family in FONT_KEYS:
            current = owned.get(schema, key).unpack()
            if owned.take(schema, key, restyle(current, family)) == "theirs":
                theirs += 1
        if not self.on:
            self.desktop.log("fonts: Inter and JetBrains Mono")
        self.on = True
        self.status = ok("On" if not theirs else "On, except the fonts you changed yourself")

    def refresh(self):
        if self.on:
            owned = self.desktop.owned
            theirs = sum(not owned.holds(s, k) for s, k, _f in FONT_KEYS)
            self.status = ok("On" if not theirs else "On, except the fonts you changed yourself")


# ---- 3. rounded corners ----
class AddOn:
    """A GNOME add-on that a switch turns on and off."""
    uuid = name = ""
    missing = "Not installed"

    def __init__(self, desktop):
        self.desktop = desktop
        self.on = None  # None until the first apply
        self.sub = self.name_watch = None
        self.unreachable = False
        self.status = ok()

    def info(self):
        conn = self.desktop.session
        if conn is None:
            raise RuntimeError("no session bus")
        reply = call(conn, SHELL_EXTENSIONS, "GetExtensionInfo", GLib.Variant("(s)", (self.uuid,)),
                     reply="(a{sv})")
        return reply.unpack()[0]

    def user_extensions_on(self):
        try:
            return bool(get_property(self.desktop.session, SHELL_EXTENSIONS, "UserExtensionsEnabled"))
        except GLib.Error:
            return True

    def follow(self):
        if self.sub is None and self.desktop.session is not None:
            self.sub = subscribe(self.desktop.session, SHELL_EXTENSIONS, "ExtensionStateChanged",
                                 self.on_state_changed)
            self.name_watch = Gio.bus_watch_name_on_connection(
                self.desktop.session, SHELL_EXTENSIONS[0], Gio.BusNameWatcherFlags.NONE, self.on_shell_started, None)

    def on_shell_started(self, _conn=None, _name=None, _owner=None, tries=10):
        """GNOME Shell (re)started: it may only now know the add-on. It takes its name a moment before it answers."""
        wanted, self.on = self.on, None
        if wanted is not None:
            self.apply(wanted)
            if tries and self.unreachable:
                GLib.timeout_add_seconds(2, lambda: self.on_shell_started(tries=tries - 1))
            self.desktop.changed()
        return False

    def on_state_changed(self, _conn, _sender, _path, _iface, _signal, params):
        uuid = params.unpack()[0]
        if uuid == self.uuid:
            GLib.idle_add(self.update_later)

    def update_later(self):
        try:
            waiting = self.on and self.info().get("state") == 6
        except (GLib.Error, RuntimeError):
            waiting = False
        if waiting:
            # GNOME just loaded it: too late for on_shell_started, which runs before add-ons load.
            self.on = None
            self.apply(True)
        else:
            self.update()
        self.desktop.changed()
        return False

    def apply(self, on):
        if on == self.on:
            return
        first, self.on, self.unreachable = self.on is None, on, False
        if first and not on:
            self.status = ok()  # off from the start: nothing to ask GNOME
            return
        self.follow()
        try:
            info = self.info()
            installed = bool(info)
            enabled = installed and (info.get("enabled", False) or info.get("state") == 1)
            if on and installed and not enabled:
                call(self.desktop.session, SHELL_EXTENSIONS, "EnableExtension", GLib.Variant("(s)", (self.uuid,)))
                self.desktop.log(f"{self.name}: on")
            elif not on and enabled and not first:
                call(self.desktop.session, SHELL_EXTENSIONS, "DisableExtension", GLib.Variant("(s)", (self.uuid,)))
                self.desktop.log(f"{self.name}: off")
        except (GLib.Error, RuntimeError) as e:
            self.unreachable = True
            self.status = problem(f"Can't reach GNOME's add-ons: {getattr(e, 'message', e)}")
            return
        self.update()

    def update(self):
        if not self.on:
            self.status = ok()
            return
        try:
            info = self.info()
        except (GLib.Error, RuntimeError) as e:
            self.unreachable = True
            self.status = problem(f"Can't reach GNOME's add-ons: {getattr(e, 'message', e)}")
            return
        if not info:
            self.status = ok(self.missing)
            return
        if not self.user_extensions_on():
            self.status = problem("GNOME add-ons are switched off (in the Extensions app)")
            return
        state = int(info.get("state", 0))
        if state == 3:
            self.status = problem(f"The add-on failed: {info.get('error') or 'no details'}")
        elif state == 4:
            self.status = problem("The add-on doesn't support this version of GNOME")
        elif info.get("enabled", False) or state == 1:
            self.status = ok("On")
        else:
            self.status = ok(f"On, but the add-on is {EXTENSION_STATES.get(state, 'off')} in the Extensions app")

    def stop(self):
        if self.sub is not None and self.desktop.session is not None:
            self.desktop.session.signal_unsubscribe(self.sub)
            Gio.bus_unwatch_name(self.name_watch)
            self.sub = self.name_watch = None


class RoundedCorners(AddOn):
    uuid, name = ROUNDED_CORNERS, "rounded corners"
    NEEDED = "Needs the add-on: press “Install the rounded corners add-on” below (GNOME asks you first)"
    missing = NEEDED

    def install(self, done):
        """The Extras window's button. GNOME shows its own Install / Cancel question."""
        conn = self.desktop.session
        if conn is None:
            done(False, "no session bus")
            return
        try:
            if self.info():
                done(True, "already installed")
                return
        except GLib.Error as e:
            done(False, e.message)
            return
        self.missing = "Installing…"
        self.update()
        self.desktop.changed()

        def finished(c, result):
            self.missing = self.NEEDED
            try:
                answer = c.call_finish(result).unpack()[0]
            except GLib.Error as e:
                done(False, e.message)
                answer = None
            if answer is not None:
                if answer == "successful":
                    # GNOME switches a new add-on on: follow the switch instead.
                    self.on, wanted = None, bool(self.on)
                    self.apply(wanted) if wanted else self.disable_after_install()
                    done(True, "installed")
                else:
                    done(False, "cancelled" if answer == "cancelled" else answer)
            self.update()
            self.desktop.changed()

        conn.call(SHELL_EXTENSIONS[0], SHELL_EXTENSIONS[1], SHELL_EXTENSIONS[2], "InstallRemoteExtension",
                  GLib.Variant("(s)", (ROUNDED_CORNERS,)), GLib.VariantType.new("(s)"),
                  Gio.DBusCallFlags.NONE, GLib.MAXINT32, None, finished)

    def disable_after_install(self):
        self.on = False
        try:
            call(self.desktop.session, SHELL_EXTENSIONS, "DisableExtension", GLib.Variant("(s)", (ROUNDED_CORNERS,)))
        except GLib.Error as e:
            self.desktop.log(f"rounded corners: couldn't switch the new add-on off: {e.message}")



class StartupDesktop(AddOn):
    uuid, name = STARTUP, "start on the desktop"
    missing = "One step left: press Alt+F2, type r and press Enter, so GNOME finds the add-on"


# ---- 4. day-and-night wallpaper ----
def screen_size():
    display = Gdk.Display.get_default()
    best = (1920, 1080)
    if display is None:
        return best
    for i in range(display.get_n_monitors()):
        m = display.get_monitor(i)
        g, scale = m.get_geometry(), m.get_scale_factor()
        size = (g.width * scale, g.height * scale)
        if size[0] * size[1] > best[0] * best[1]:
            best = size
    return best


def prepare_pictures(day_path, night_path, size, out_dir):
    """Screen-sized JPEG copies of the two pictures (the night one made from the day one when
    night_path is None). Returns the two file paths, named after their contents."""
    from PIL import Image, ImageEnhance, ImageOps  # only loaded when needed

    def load(path):
        with Image.open(path) as im:
            im.draft("RGB", size)  # JPEG only: decodes big photos at a smaller scale, faster
            im = ImageOps.exif_transpose(im)
            if im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info):
                im = im.convert("RGBA")
                back = Image.new("RGB", im.size, (0, 0, 0))
                back.paste(im, mask=im.getchannel("A"))
                im = back
            else:
                im = im.convert("RGB")
            return ImageOps.fit(im, size, Image.Resampling.LANCZOS)

    def darker(im):
        im = ImageEnhance.Color(im).enhance(0.75)
        im = ImageEnhance.Brightness(im).enhance(0.45)
        return Image.blend(im, Image.new("RGB", im.size, (18, 28, 70)), 0.18)

    day = load(day_path)
    night = load(night_path) if night_path else darker(day)
    os.makedirs(out_dir, exist_ok=True)
    paths = []
    for name, im in (("day", day), ("night", night)):
        tmp = os.path.join(out_dir, f".{name}.{os.getpid()}.tmp")
        im.save(tmp, "JPEG", quality=92, optimize=True)
        with open(tmp, "rb") as f:
            digest = hashlib.sha1(f.read()).hexdigest()[:12]
        path = os.path.join(out_dir, f"{name}-{digest}.jpg")
        os.replace(tmp, path)
        paths.append(path)
    return paths


def slideshow(day_file, night_file, today):
    """GNOME's timed-slideshow XML for one day, starting at midnight: night, a fade to day around
    sunrise, day, a fade to night around sunset, night."""
    sunrise, sunset = sun_times(today)
    dawn = min(max(0.0, sunrise * 60 - FADE / 2), 86400.0 - 2 * FADE)
    dusk = max(dawn + FADE, min(86400.0 - FADE, sunset * 60 - FADE / 2))  # polar night: no day between the fades
    day_len = max(0.0, dusk - (dawn + FADE))
    night_after = 86400.0 - (dusk + FADE)
    d, n = escape(day_file), escape(night_file)
    return (
        "<background>\n"
        f"  <starttime><year>{today.year}</year><month>{today.month}</month><day>{today.day}</day>"
        "<hour>0</hour><minute>0</minute><second>0</second></starttime>\n"
        f"  <static><duration>{dawn:.1f}</duration><file>{n}</file></static>\n"
        f"  <transition type=\"overlay\"><duration>{FADE:.1f}</duration><from>{n}</from><to>{d}</to></transition>\n"
        f"  <static><duration>{day_len:.1f}</duration><file>{d}</file></static>\n"
        f"  <transition type=\"overlay\"><duration>{FADE:.1f}</duration><from>{d}</from><to>{n}</to></transition>\n"
        f"  <static><duration>{night_after:.1f}</duration><file>{n}</file></static>\n"
        "</background>\n")


class DayNightWallpaper:
    def __init__(self, desktop):
        self.desktop = desktop
        self.on = False
        self.paused = False
        self.status = ok()
        self.files = None  # (day, night) prepared copies in use
        self.signature = None  # what self.files were made from
        self.working = None  # signature being prepared in the worker thread
        self.pending = None  # (signature, day_path, night_path) asked for while working
        self.error = ""
        self.timer = None
        self.watch_id = None
        self.today = None
        self.xml = None

    def resolve(self, day, night):
        if day == NO_PICTURE:
            return None, None, "There are no pictures in your Pictures folder"
        day_path = picture_path(day)
        if day_path is None:
            return None, None, f"The day picture ({picture_label(day)}) isn't in Pictures any more"
        if night == DARKER:
            return day_path, None, ""
        night_path = picture_path(night)
        if night_path is None:
            return None, None, f"The night picture ({picture_label(night)}) isn't in Pictures any more"
        return day_path, night_path, ""

    @staticmethod
    def stamp(path):
        if path is None:
            return None
        st = os.stat(path)
        return path, st.st_mtime_ns, st.st_size

    def apply(self, on, day, night):
        owned = self.desktop.owned
        if not on:
            self.cancel()
            results = [owned.give_back(BACKGROUND, key) for key in WALLPAPER_KEYS]
            if "restored" in results:
                self.desktop.log("wallpaper: back to the earlier one")
            self.on, self.paused, self.error = False, False, ""
            self.status = ok()
            return
        if not self.on:
            owned.check()
            self.on, self.paused = True, False
            self.follow()
        if self.paused:
            return
        day_path, night_path, error = self.resolve(day, night)
        if error:
            self.error = error
            self.update()
            return
        try:
            signature = (self.stamp(day_path), self.stamp(night_path), screen_size())
        except OSError as e:
            self.error = f"Can't read the picture: {e.strerror or e}"
            self.update()
            return
        if signature == self.signature and self.files:
            self.error = ""
            self.install()
        elif self.working is None:
            self.start_work(signature, day_path, night_path)
        elif self.working != signature:
            self.pending = (signature, day_path, night_path)
        self.update()

    def start_work(self, signature, day_path, night_path):
        """The pictures are made in a separate, short-lived process: the image library's memory
        (tens of MB for a 4K picture) goes away with it instead of staying in the service."""
        self.working = signature
        job = json.dumps({"day": day_path, "night": night_path, "size": list(signature[2]), "out": WALLPAPER_DIR})

        def work():
            try:
                done = subprocess.run([sys.executable, "-I", os.path.abspath(__file__), "--prepare", job],
                                      capture_output=True, text=True, timeout=120)
                answer = json.loads(done.stdout.strip().splitlines()[-1]) if done.stdout.strip() else {}
                result, error = answer.get("files"), answer.get("error") or (
                    "" if answer.get("files") else (done.stderr.strip().splitlines() or ["no answer"])[-1])
            except subprocess.TimeoutExpired:
                result, error = None, "preparing the pictures took over 2 minutes"
            except (OSError, ValueError) as e:
                result, error = None, f"{type(e).__name__}: {e}"
            GLib.idle_add(self.prepared, signature, result, error)

        threading.Thread(target=work, daemon=True).start()

    def prepared(self, signature, result, error):
        self.working = None
        if self.on and not self.paused:
            if result:
                self.files, self.signature, self.error = tuple(result), signature, ""
                self.install()
            else:
                self.error = f"Couldn't use the picture: {error[:200]}"
                self.desktop.log(f"wallpaper: couldn't prepare a picture: {error[:200]}")
            if self.pending is not None:
                pending, self.pending = self.pending, None
                if pending[0] != self.signature:
                    self.start_work(*pending)
        self.update()
        self.desktop.changed()
        return False

    def install(self):
        """Write today's slideshow and point the wallpaper at it."""
        if not self.files or not self.on or self.paused:
            return
        today = datetime.date.today()
        text = slideshow(self.files[0], self.files[1], today)
        name = f"day-night-{hashlib.sha1(text.encode()).hexdigest()[:12]}.xml"
        path = os.path.join(WALLPAPER_DIR, name)
        if not os.path.exists(path) and not self.desktop.write_file(path, text):
            self.error = "Couldn't write the wallpaper file"
            return
        uri = GLib.filename_to_uri(path, None)
        owned = self.desktop.owned
        results = [owned.take(BACKGROUND, "picture-options", "zoom"),
                   owned.take(BACKGROUND, "picture-uri", uri),
                   owned.take(BACKGROUND, "picture-uri-dark", uri)]
        if "theirs" in results:
            self.pause()
            return
        if self.xml != path:
            self.desktop.log("wallpaper: day and night (" + ", ".join(
                clock(t) for t in sun_times(today)) + ")")
            GLib.timeout_add_seconds(120, self.tidy)  # GNOME may still be reading the old files
        self.xml, self.today = path, today
        self.schedule()

    def pause(self):
        self.paused = True
        self.cancel(keep_watch=True)
        self.desktop.log("wallpaper: changed elsewhere, paused")
        self.update()

    def follow(self):
        if self.watch_id is None:
            try:
                s = self.desktop.owned.settings(BACKGROUND)
            except LookupError:
                return
            self.watch_id = s.connect("changed::picture-uri", self.on_changed)

    def on_changed(self, *_args):
        if self.on and not self.paused and self.xml and not self.desktop.owned.holds(BACKGROUND, "picture-uri"):
            self.pause()
            self.desktop.changed()

    def schedule(self):
        if self.timer is not None:
            GLib.source_remove(self.timer)
        now = datetime.datetime.now()
        next_run = datetime.datetime.combine(now.date() + datetime.timedelta(days=1), datetime.time(0, 5))
        self.timer = GLib.timeout_add_seconds(max(60, int((next_run - now).total_seconds())), self.new_day)

    def new_day(self):
        self.timer = None
        self.install()
        self.update()
        self.desktop.changed()
        return False

    def resumed(self):
        if self.on and not self.paused and datetime.date.today() != self.today:
            self.new_day()
        elif self.on and not self.paused:
            self.schedule()  # timers stood still while asleep

    def tidy(self):
        keep = {os.path.basename(p) for p in (self.files or ())}
        if self.xml:
            keep.add(os.path.basename(self.xml))
        try:
            for name in os.listdir(WALLPAPER_DIR):
                if name not in keep and (name.endswith((".jpg", ".xml")) or name.endswith(".tmp")):
                    try:
                        os.unlink(os.path.join(WALLPAPER_DIR, name))
                    except OSError:
                        pass
        except OSError:
            pass
        return False

    def cancel(self, keep_watch=False):
        if self.timer is not None:
            GLib.source_remove(self.timer)
            self.timer = None
        if not keep_watch and self.watch_id is not None:
            try:
                self.desktop.owned.settings(BACKGROUND).disconnect(self.watch_id)
            except LookupError:
                pass
            self.watch_id = None
        self.xml = None

    def update(self):
        if not self.on:
            self.status = ok()
        elif self.paused:
            self.status = ok("Paused: the wallpaper was changed elsewhere. Switch this off and on "
                             "to go back to day and night.")
        elif self.error:
            self.status = problem(self.error)
        elif self.working is not None and not self.xml:
            self.status = ok("Preparing the pictures…")
        elif self.xml:
            sunrise, sunset = sun_times(datetime.date.today())
            self.status = ok(f"On: sunrise {clock(sunrise)}, sunset {clock(sunset)} today")
        else:
            self.status = ok("Starting…")

    def stop(self):
        self.cancel()


# ---- all of the above, for the hub ----
class Desktop:
    def __init__(self, log, write_file, changed, resumed=lambda: None):
        self.log, self.write_file, self.changed, self.also_resumed = log, write_file, changed, resumed
        self.owned = OwnedSettings(log, write_file)
        if self.owned.broken:
            log(self.owned.broken)
        self.session = bus(Gio.BusType.SESSION)
        self.system = bus(Gio.BusType.SYSTEM)
        self.screen = SmoothScreen(self)
        self.fonts = Fonts(self)
        self.corners = RoundedCorners(self)
        self.wallpaper = DayNightWallpaper(self)
        self.startup = StartupDesktop(self)
        self.sleep_sub = None

    def start(self):
        if self.system is not None:
            self.sleep_sub = subscribe(self.system, LOGIND, "PrepareForSleep", self.on_sleep)

    def on_sleep(self, _conn, _sender, _path, _iface, _signal, params):
        if not params.unpack()[0]:  # waking up
            self.screen.resumed()
            self.wallpaper.resumed()
            self.also_resumed()

    def apply(self, is_on, choice):
        steps = [("smooth_screen", self.screen, lambda: self.screen.apply(is_on("smooth_screen"))),
                 ("fonts", self.fonts, lambda: self.fonts.apply(is_on("fonts"))),
                 ("rounded_corners", self.corners, lambda: self.corners.apply(is_on("rounded_corners"))),
                 ("startup_desktop", self.startup, lambda: self.startup.apply(is_on("startup_desktop"))),
                 ("day_night_wallpaper", self.wallpaper,
                  lambda: self.wallpaper.apply(is_on("day_night_wallpaper"), choice("day_picture"),
                                               choice("night_picture")))]
        for key, feature, step in steps:
            try:
                step()
            except Exception as e:  # noqa: BLE001 - one feature's trouble mustn't stop the others
                self.log(f"{key}: {type(e).__name__}: {e}")
                feature.status = problem(str(e) if isinstance(e, (RuntimeError, LookupError))
                                         else f"{type(e).__name__}: {e}")

    def status_rows(self):
        self.fonts.refresh()
        return {"smooth_screen": self.screen.status, "fonts": self.fonts.status,
                "rounded_corners": self.corners.status, "startup_desktop": self.startup.status,
                "day_night_wallpaper": self.wallpaper.status}

    def stop(self):
        for feature in (self.screen, self.corners, self.startup, self.wallpaper):
            try:
                feature.stop()
            except Exception as e:  # noqa: BLE001
                self.log(f"stopping: {type(e).__name__}: {e}")
        if self.sleep_sub is not None and self.system is not None:
            self.system.signal_unsubscribe(self.sleep_sub)
            self.sleep_sub = None


def prepare_main():
    """desktop.py --prepare '{"day", "night", "size", "out"}': the picture worker (see start_work)."""
    job = json.loads(sys.argv[2])
    try:
        files = prepare_pictures(job["day"], job["night"], tuple(job["size"]), job["out"])
        print(json.dumps({"files": files}))
    except Exception as e:  # noqa: BLE001 - reported to the service
        print(json.dumps({"error": f"{type(e).__name__}: {e}"}))


if __name__ == "__main__" and sys.argv[1:2] == ["--prepare"]:
    prepare_main()
