#!/usr/bin/python3
"""Mac touches (main laptop only), imported by extras.py; the switches are in Deskflow's Extras window.

Quick Look: in Files, Space previews the selected file, with GNOME's previewer (gnome-sushi), which Files starts
over D-Bus. Off: a service file of ours in the user's own D-Bus folder (which comes before the system's) points
the previewer's name at quicklook_off.py, which answers and shows nothing, so Space does nothing (a name that
can't be started at all would make the desktop icons try again every second); on: that file is removed.

Touchpad gestures: GNOME on X11 has none. Touchégg's daemon (a system service) reads the touchpad, and the GNOME
add-on X11 Gestures (x11gestures@joseexposito.github.io) turns its swipes into GNOME's own: up for the
overview, left and right for the desktops. While the switch is on, Touchégg's own per-user helper is kept from starting at
login, or both would act on the same swipe.

Window effects: two GNOME add-ons by hermes83, reviewed before install: Compiz alike magic lamp effect (windows
pour into their dock icon when minimised) and Compiz windows effect (windows wobble while dragged). Their own
settings are left at the authors' defaults."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # -I leaves our own folder out
import desktop  # noqa: E402
from desktop import GLib, Gio, ok, problem  # noqa: E402

CONFIG_HOME = os.environ.get("XDG_CONFIG_HOME") or os.path.join(desktop.HOME, ".config")
DATA_HOME = os.environ.get("XDG_DATA_HOME") or os.path.join(desktop.HOME, ".local/share")
OURS = "# Made by deskbond"

# ---- Quick Look ----
PREVIEWER = "org.gnome.NautilusPreviewer"
PREVIEWER_PATH = "/org/gnome/NautilusPreviewer"
PREVIEWER_IFACE = "org.gnome.NautilusPreviewer2"
OVERRIDE = os.path.join(DATA_HOME, "dbus-1", "services", f"{PREVIEWER}.service")
HERE = os.path.dirname(os.path.abspath(__file__))
BLOCKED = (f"{OURS}: Quick Look is off in Deskflow's Extras window.\n[D-BUS Service]\nName={PREVIEWER}\n"
           f"Exec=/usr/bin/python3 -I {os.path.join(HERE, 'quicklook_off.py')}\n")
DBUS = ("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus")

# ---- touchpad gestures ----
GESTURES = "x11gestures@joseexposito.github.io"
GESTURE_SCHEMA = "org.gnome.shell.extensions.x11gestures"
GESTURE_SCHEMAS = os.path.join(DATA_HOME, "gnome-shell", "extensions", GESTURES, "schemas")
FINGERS = ("3", "4")
TOUCHEGG_HELPER = os.path.join(CONFIG_HOME, "autostart", "touchegg.desktop")
HELPER_HIDDEN = (f"{OURS}: the X11 Gestures add-on does Touchégg's job in GNOME.\n[Desktop Entry]\n"
                 "Type=Application\nName=Touchégg\nExec=touchegg\nHidden=true\n")
DAEMON_SOCKET = "@touchegg"  # Touchégg's daemon listens on this abstract socket
PROC_UNIX = "/proc/net/unix"

# ---- window effects ----
GENIE = "compiz-alike-magic-lamp-effect@hermes83.github.com"
WOBBLY = "compiz-windows-effect@hermes83.github.com"
EFFECTS = ("effects_genie", "effects_wobbly")


def system_service_dirs():
    dirs = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    return [os.path.join(d, "dbus-1", "services") for d in dirs.split(":") if d]


def ours(path):
    """Is the file at path one we wrote (False if it's missing or someone else's)?"""
    try:
        with open(path, encoding="utf-8") as f:
            return f.readline().startswith(OURS)
    except (OSError, UnicodeDecodeError):
        return False


def put(path, text, write_file):
    """Write one of our files, unless a file of the user's own is there. False if theirs is in the way."""
    if os.path.lexists(path) and not ours(path):
        return False
    try:
        with open(path, encoding="utf-8") as f:
            if f.read() == text:
                return True
    except (OSError, UnicodeDecodeError):
        pass
    if not write_file(path, text):
        raise OSError(f"couldn't write {path}")
    return True


def take_away(path):
    """Remove one of our files (never the user's own). False if theirs is in the way."""
    if not os.path.lexists(path):
        return True
    if not ours(path):
        return False
    os.unlink(path)
    return True


class QuickLook:
    def __init__(self, desk, write_file):
        self.desktop, self.write_file = desk, write_file
        self.on = None
        self.status = ok()

    def installed(self):
        return any(os.path.exists(os.path.join(d, f"{PREVIEWER}.service")) for d in system_service_dirs())

    def apply(self, on):
        try:
            if on:
                done = take_away(OVERRIDE)
            else:
                os.makedirs(os.path.dirname(OVERRIDE), exist_ok=True)
                done = put(OVERRIDE, BLOCKED, self.write_file)
        except OSError as e:
            self.status = problem(str(e))
            return
        changed = on != self.on
        self.on = on
        if not done:
            self.status = problem(f"Your own file {OVERRIDE} decides about the previewer, so this switch can't")
            return
        if changed:
            self.reload()
            self.close_preview()  # off: a preview open now; on: our stand-in, so the real previewer can start
        if not on:
            self.status = ok()
        elif self.installed():
            self.status = ok("On")
        else:
            self.status = ok("On, but GNOME's previewer (gnome-sushi) isn't installed")

    def reload(self):
        """Have the session bus read the service files again (it would notice by itself, a little later)."""
        conn = self.desktop.session
        if conn is None:
            return
        try:
            desktop.call(conn, DBUS, "ReloadConfig")
        except GLib.Error as e:
            self.desktop.log(f"quick look: the session bus didn't reload: {e.message}")

    def close_preview(self):
        """Close whatever answers for the previewer now, if anything does (it isn't started for this)."""
        conn = self.desktop.session
        if conn is None:
            return
        try:
            owner = desktop.call(conn, DBUS, "NameHasOwner", GLib.Variant("(s)", (PREVIEWER,)), reply="(b)")
            if owner.unpack()[0]:
                conn.call(PREVIEWER, PREVIEWER_PATH, PREVIEWER_IFACE, "Close", None, None,
                          Gio.DBusCallFlags.NO_AUTO_START, 2000, None, None, None)
        except GLib.Error as e:
            self.desktop.log(f"quick look: couldn't close the preview: {e.message}")


class GestureAddOn(desktop.AddOn):
    uuid, name = GESTURES, "touchpad gestures"
    missing = "One step left: press Alt+F2, type r and press Enter, so GNOME finds the X11 Gestures add-on"


def daemon_running(path=PROC_UNIX):
    try:
        with open(path, encoding="utf-8") as f:
            return any(line.split()[-1:] == [DAEMON_SOCKET] for line in f)
    except OSError:
        return False


def write_fingers(count, schemas=None):
    """Give the add-on its number of fingers. True if it changed; raises LookupError if it can't be read."""
    try:
        source = Gio.SettingsSchemaSource.new_from_directory(schemas or GESTURE_SCHEMAS,
                                                             Gio.SettingsSchemaSource.get_default(), False)
    except GLib.Error as e:
        raise LookupError(f"the X11 Gestures add-on's settings can't be read: {e.message}") from None
    schema = source.lookup(GESTURE_SCHEMA, False)
    if schema is None or not schema.has_key("swipe-fingers"):
        raise LookupError("the X11 Gestures add-on's settings can't be read")
    settings = Gio.Settings.new_full(schema, None, None)
    if settings.get_int("swipe-fingers") == count:
        return False
    settings.set_int("swipe-fingers", count)
    Gio.Settings.sync()
    return True


class Gestures:
    def __init__(self, desk, write_file):
        self.desktop, self.write_file = desk, write_file
        self.addon = GestureAddOn(desk)
        self.on = False
        self.fingers = 3
        self.helper = True  # Touchégg's own helper is kept from starting (False: a file of the user's is there)
        self.trouble = ""

    def apply(self, on, fingers):
        self.on, self.trouble = on, ""
        self.fingers = int(fingers) if fingers in FINGERS else 3
        try:
            if on:
                os.makedirs(os.path.dirname(TOUCHEGG_HELPER), exist_ok=True)
                self.helper = put(TOUCHEGG_HELPER, HELPER_HIDDEN, self.write_file)
            else:
                take_away(TOUCHEGG_HELPER)
        except OSError as e:
            self.trouble = str(e)
        changed = False
        if os.path.isdir(GESTURE_SCHEMAS):
            try:
                changed = write_fingers(self.fingers)
            except LookupError as e:
                self.trouble = str(e)
        if on and changed and self.addon.on:
            self.addon.apply(False)  # it reads the number of fingers only when it starts
        self.addon.apply(on)

    def status(self):
        if not self.on:
            return ok()
        if self.trouble:
            return problem(self.trouble)
        live = self.addon.status
        if live.get("problem") or live["text"] != "On":
            return live
        notes = []
        if not daemon_running():
            notes.append("Touchégg's service isn't running, so no swipes arrive")
        if not self.helper:
            notes.append(f"your own {TOUCHEGG_HELPER} may start Touchégg's helper too")
        return ok(f"On, {self.fingers} fingers" + (f" ({'; '.join(notes)})" if notes else ""))

    def stop(self):
        self.addon.stop()


class GenieAddOn(desktop.AddOn):
    uuid, name = GENIE, "genie minimize"
    missing = "One step left: press Alt+F2, type r and press Enter, so GNOME finds the genie add-on"


class WobblyAddOn(desktop.AddOn):
    uuid, name = WOBBLY, "wobbly windows"
    missing = "One step left: press Alt+F2, type r and press Enter, so GNOME finds the wobbly add-on"


class WindowEffects:
    """Both add-ons draw their effect even while GNOME's animations are off, so they're switched off meanwhile."""

    def __init__(self, desk, animations=None):
        self.desktop = desk
        self.addons = {"effects_genie": GenieAddOn(desk), "effects_wobbly": WobblyAddOn(desk)}
        self.master, self.wanted = False, set()
        self.animations = animations
        if animations is None:
            try:
                self.animations = Gio.Settings.new(desktop.INTERFACE)
            except Exception:  # noqa: BLE001 - no GNOME settings: treat animations as on
                self.animations = None
        if self.animations is not None:
            self.animations.connect("changed::enable-animations", self.animations_changed)

    def animated(self):
        return self.animations is None or self.animations.get_boolean("enable-animations")

    def apply(self, master, wanted):
        self.master, self.wanted = master, set(wanted) & set(self.addons)
        live = master and self.animated()
        for key, addon in self.addons.items():
            addon.apply(live and key in self.wanted)

    def animations_changed(self, *_args):
        self.apply(self.master, self.wanted)
        self.desktop.changed()

    def status_rows(self):
        rows = {}
        for key, addon in self.addons.items():
            if key not in self.wanted:
                rows[key] = ok()
            elif not self.master:
                rows[key] = ok("On, but window effects are off")
            elif not self.animated():
                rows[key] = ok("On, but GNOME's animations are off")
            else:
                rows[key] = addon.status
        if not self.master:
            rows["effects"] = ok()
        elif not self.animated():
            rows["effects"] = ok("On, but GNOME's animations are off (Settings → Accessibility → Reduce Animation)")
        elif not self.wanted:
            rows["effects"] = ok("On, but both effects are off")
        else:
            parts = [rows[k] for k in self.addons if k in self.wanted]
            rows["effects"] = next((r for r in parts if r.get("problem")), None) or \
                next((r for r in parts if r["text"] != "On"), None) or ok("On")
        return rows

    def stop(self):
        for addon in self.addons.values():
            addon.stop()  # the add-ons stay as they are


class MacTouches:
    def __init__(self, desk, write_file, animations=None):
        self.quicklook = QuickLook(desk, write_file)
        self.gestures = Gestures(desk, write_file)
        self.effects = WindowEffects(desk, animations)

    def apply(self, is_on, choice):
        self.quicklook.apply(is_on("quicklook"))
        self.gestures.apply(is_on("gestures"), choice("gestures_fingers"))
        self.effects.apply(is_on("effects"), [k for k in EFFECTS if is_on(k)])

    def status_rows(self):
        return {"quicklook": self.quicklook.status, "gestures": self.gestures.status(), **self.effects.status_rows()}

    def stop(self):
        self.gestures.stop()  # the previewer and the add-on stay as they are
        self.effects.stop()
