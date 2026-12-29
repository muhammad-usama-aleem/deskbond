#!/usr/bin/python3
"""Spotlight (main laptop only), imported by extras.py: Super+Space opens a search bar in the middle of the screen. The
GNOME add-on spotlight@deskbond draws it and reads which kinds of results are on from extras.json itself;
this switches the add-on on and off and frees Super+Space, which GNOME gives to "next keyboard layout" (this
laptop has one layout, so nothing is lost). What the setting was is kept, and put back when Spotlight goes off,
unless it was changed meanwhile."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # -I leaves our own folder out
import desktop  # noqa: E402
from desktop import Gio, ok  # noqa: E402

ADDON = "spotlight@deskbond"
PARTS = ("spotlight_apps", "spotlight_calculator", "spotlight_settings", "spotlight_files", "spotlight_calendar",
         "spotlight_more")
KEYS_SCHEMA = "org.gnome.desktop.wm.keybindings"
KEY = "switch-input-source"
SHORTCUT = "<super>space"  # compared without case: GNOME accepts <Super>space and <super>Space alike
FREED = os.path.join(desktop.STATE_DIR, "spotlight-key.json")


def is_shortcut(accel):
    return accel.replace(" ", "").lower() == SHORTCUT


def gsettings(schema):
    source = Gio.SettingsSchemaSource.get_default()
    found = source.lookup(schema, True) if source else None
    return Gio.Settings.new_full(found, None, None) if found else None


class AddOn(desktop.AddOn):
    uuid, name = ADDON, "spotlight"
    missing = "One step left: press Alt+F2, type r and press Enter, so GNOME finds it (or log out and in)"


class Spotlight:
    def __init__(self, desk, write_file):
        self.desktop, self.write_file = desk, write_file
        self.addon = AddOn(desk)
        self.on = False
        self.parts = dict.fromkeys(PARTS, False)
        self.keys = None
        self.trouble = ""

    def apply(self, is_on):
        self.on = is_on("spotlight")
        self.parts = {p: is_on(p) for p in PARTS}
        self.trouble = ""
        try:
            if self.on:
                self.free_key()  # first, so the add-on finds the shortcut free
                self.addon.apply(True)
            else:
                self.addon.apply(False)  # first, so it lets go of the shortcut
                self.give_key_back()
        except (OSError, RuntimeError) as e:
            self.trouble = str(e)
            self.desktop.log(f"spotlight: {self.trouble}")

    def settings(self):
        if self.keys is None:
            self.keys = gsettings(KEYS_SCHEMA)
            if self.keys is None:
                raise RuntimeError("GNOME's keyboard shortcut settings can't be read")
        return self.keys

    def free_key(self):
        keys = self.settings()
        now = list(keys.get_strv(KEY))
        if not any(is_shortcut(a) for a in now):
            return
        kept = [a for a in now if not is_shortcut(a)]
        if not self.write_file(FREED, json.dumps({"before": now, "ours": kept})):
            raise OSError(f"couldn't write {FREED}")
        keys.set_strv(KEY, kept)
        Gio.Settings.sync()
        self.desktop.log("spotlight: took Super+Space from the keyboard layouts")

    def give_key_back(self):
        saved = read_json(FREED)
        if saved is None:
            if os.path.exists(FREED):
                os.unlink(FREED)  # damaged: nothing to go by
            return
        keys = self.settings()
        if list(keys.get_strv(KEY)) == saved.get("ours") and isinstance(saved.get("before"), list):
            keys.set_strv(KEY, saved["before"])
            Gio.Settings.sync()
            self.desktop.log("spotlight: gave Super+Space back to the keyboard layouts")
        os.unlink(FREED)  # changed meanwhile: the user's choice stays

    def key_taken(self):
        """Something of GNOME's still holds Super+Space (the add-on would wait for it)."""
        try:
            return any(is_shortcut(a) for a in self.settings().get_strv(KEY))
        except RuntimeError:
            return False

    def status_rows(self):
        rows = {}
        if not self.on:
            rows["spotlight"] = ok()
        elif self.trouble:
            rows["spotlight"] = desktop.problem(self.trouble)
        else:
            live = self.addon.status
            if live["text"] == "On" and self.key_taken():
                live = ok("On, but Super+Space is still GNOME's key for the next keyboard layout")
            elif live["text"] == "On":
                live = ok("On: press Super+Space")
            rows["spotlight"] = live
        for part, on in self.parts.items():
            rows[part] = ok(("On" if self.on else "On, but Spotlight is off") if on else "Off")
        return rows

    def stop(self):
        self.addon.stop()  # the add-on and the shortcut stay as they are


def read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None
