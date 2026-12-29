"""lights.py - the keyboard lights: colours, effects, and what they react to.

Loaded by the hub in extras.py (never by the other laptop's agent). The lights themselves are reached
through our small driver omen-lights (lights-driver/), which offers two files in
/sys/devices/platform/omen-lights: the four zones' colours, and whether the light is on. Only the
keyboard's own light key can switch it: the firmware ignores being asked to.

Most urgent first, the keyboard shows: a timer that just ended (a few flashes), memory nearly full
(amber), the colour of the song that is playing, the look saved for the app in front (per-app looks), or
else the user's own colours and effect. One effect, "screen", follows the colours at the left, middle and
right of the screen (lightshub.py reads them), and "pulse" and "spectrum" dance to the music playing. Switched
off, it gets back the colours it had before.

Every change is a call into the laptop's firmware, so they are made on a thread of their own, only
when a colour really changes, and more slowly if the firmware turns out to be slow.
"""
import colorsys
import json
import math
import os
import threading
import time

from gi.repository import GLib

import desktop

# The EXTRAS_* variable is only for tests.
DEVICE = os.environ.get("EXTRAS_LIGHTS") or "/sys/devices/platform/omen-lights"
STATE_FILE = os.path.join(desktop.STATE_DIR, "lights.json")
ZONES = ("right", "centre", "left", "wasd")  # in the firmware's order
PLACE = (0.9, 0.5, 0.1, 0.2)  # where each zone is, from left to right
EFFECTS = ("steady", "breathing", "wave", "rainbow", "candle", "aurora", "screen", "pulse", "spectrum")
MUSIC = ("pulse", "spectrum")  # they follow what is playing (lightshub.py listens, music.py hears)
DEFAULT = {"colors": ["2080ff", "8040ff", "ff3080", "ff8020"], "effect": "steady", "speed": 5, "brightness": 100}
AMBER, FLASH = "ff9000", "ffffff"
FRAME = 0.08  # seconds between steps of an effect
LOOK_EVERY = 2.0  # seconds between looking whether the light is on, while an effect runs
SHARE = 0.05  # at most this much of the time is spent in the firmware
FLASHES, FLASH_TIME = 5, 0.3
FADE = 0.6  # seconds to glide from one look to the next
MAX_NAME = 40  # characters in a saved look's name
MAX_SAVED, MAX_RULES = 50, 100
MAX_APP = 200  # characters in an app's name (its window class)


def name_of(value, limit=MAX_NAME):
    """A name as typed, tidied (spaces run together), or None if it can't be one."""
    if not isinstance(value, str):
        return None
    name = " ".join(value.split())
    if not name or len(name) > limit or any(ord(c) < 32 or 0x7f <= ord(c) < 0xa0 for c in name):
        return None
    return name


def valid(color):
    return isinstance(color, str) and len(color) == 6 and all(c in "0123456789abcdef" for c in color)


def rgb(color):
    return tuple(int(color[i:i + 2], 16) for i in (0, 2, 4))


def text(channels):
    return "".join(f"{max(0, min(255, round(c))):02x}" for c in channels)


def hue(h, s=1.0, v=1.0):
    return tuple(255 * c for c in colorsys.hsv_to_rgb(h % 1.0, s, v))


def mix(a, b, share):
    return tuple(x + (y - x) * share for x, y in zip(a, b))


def look(effect, colors, t, speed):
    """The four zones' colours at time t. Speed 1-10; 5 is calm."""
    own = [rgb(c) for c in colors]
    pace = t * speed / 5
    if effect == "breathing":
        level = 0.12 + 0.88 * (0.5 - 0.5 * math.cos(pace * 2 * math.pi / 4))
        return [tuple(c * level for c in zone) for zone in own]
    if effect == "wave" and len(set(colors)) == 1:  # one colour has nothing to travel: its brightness does
        return [tuple(c * (0.55 + 0.45 * math.cos(2 * math.pi * (place - pace / 4))) for c in own[0]) for place in PLACE]
    if effect == "wave":  # the user's colours travel across the keyboard
        ring = [own[2], own[1], own[0], own[3]]
        out = []
        for place in PLACE:
            at = (place - pace / 6) % 1.0 * len(ring)
            i = int(at)
            out.append(mix(ring[i % 4], ring[(i + 1) % 4], at - i))
        return out
    if effect == "rainbow":
        return [hue(pace / 8 - place * 0.6) for place in PLACE]
    if effect == "candle":
        return [tuple(c * (0.62 + 0.22 * math.sin(pace * 7.3 + i * 2.1) * math.sin(pace * 3.1 + i) + 0.16 * math.sin(pace * 17 + i * 5))
                      for c in zone) for i, zone in enumerate(own)]
    if effect == "aurora":  # (and "screen" shows the user's colours until the screen has been read)
        return [hue(0.42 + 0.17 * math.sin(pace / 3 + place * 3) + 0.06 * math.sin(pace / 1.7 + place * 7), 0.85,
                    0.55 + 0.45 * math.sin(pace / 2.3 + place * 5) ** 2) for place in PLACE]
    return own


class Keyboard:
    """The driver's two files. Everything here may block, so it is called from the thread only."""

    def __init__(self):
        self.shown = None

    @staticmethod
    def state():
        path = os.path.join(DEVICE, "colors")
        if not os.path.exists(path):
            return "missing"
        return "ready" if os.access(path, os.W_OK) else "denied"

    @staticmethod
    def read(name):
        with open(os.path.join(DEVICE, name), encoding="ascii") as f:
            return f.read().strip()

    def write(self, name, value):
        with open(os.path.join(DEVICE, name), "w", encoding="ascii") as f:
            f.write(value)

    def show(self, colors):
        line = " ".join(colors)
        if line == self.shown:
            return 0.0
        start = time.monotonic()
        self.write("colors", line)
        self.shown = line
        return time.monotonic() - start


class Lights:
    def __init__(self, log, save_private, changed):
        self.log, self.save_private, self.changed = log, save_private, changed
        self.keyboard = Keyboard()
        self.on = None  # None until the first apply
        self.reacts = {"music": False, "timer": False, "memory": False, "apps": False}
        self.song = None  # the playing song's colour
        self.front = None  # the app in front (its window class), for per-app looks
        self.screen = None  # the screen's colours for the "screen" effect, as four zones (rgb), once read
        self.audio = None  # the music's (bass, mids, treble, beat), each 0-1, while a music effect listens
        self.full = False
        self.flash_until = 0.0
        self.problem = ""
        self.live = None  # what the keyboard shows now
        self.lit = True  # the light key's doing
        self.ask = False  # look at it again now
        self.lock = threading.Condition()
        self.thread = None
        self.save_timer = None
        self.looks, self.apps = {}, {}  # saved looks by name; per-app rules: window class -> look name
        self.on_change = None  # called (on the main loop) when the look worn may have changed: lightshub
        self.look, self.before = self.load()

    # ---- what is kept ----
    def load(self):
        mine, before = dict(DEFAULT), None
        try:
            with open(STATE_FILE, encoding="utf-8") as f:
                saved = json.load(f)
            mine.update(self.clean(saved.get("look", {})))
            b = saved.get("before")
            if isinstance(b, dict) and isinstance(b.get("colors"), str) and all(valid(c) for c in b["colors"].split()) and len(b["colors"].split()) == 4:
                before = {"colors": b["colors"]}
            for name, one in list((saved.get("saved") or {}).items())[:MAX_SAVED]:
                full = self.clean(one) if isinstance(one, dict) else {}
                if name_of(name) == name and len(full) == len(DEFAULT):
                    self.looks[name] = full
            for app, name in list((saved.get("apps") or {}).items())[:MAX_RULES]:
                if name_of(app, MAX_APP) == app and name in self.looks:
                    self.apps[app] = name
        except FileNotFoundError:
            pass
        except (OSError, ValueError, AttributeError, TypeError) as e:
            self.log(f"lights: the saved colours can't be read, starting with the usual ones: {e}")
        return mine, before

    @staticmethod
    def clean(wanted):
        """Only the parts of a request that make sense."""
        out = {}
        colors = wanted.get("colors")
        if isinstance(colors, list) and len(colors) == 4 and all(valid(c) for c in colors):
            out["colors"] = colors
        if wanted.get("effect") in EFFECTS:
            out["effect"] = wanted["effect"]
        for key, low, high in (("speed", 1, 10), ("brightness", 5, 100)):
            if isinstance(wanted.get(key), (int, float)) and not isinstance(wanted[key], bool) and low <= wanted[key] <= high:
                out[key] = round(wanted[key])
        return out

    def save(self):
        self.save_timer = None
        try:
            self.save_private(STATE_FILE, json.dumps({"look": self.look, "before": self.before, "saved": self.looks,
                                                      "apps": self.apps}, indent=1))
        except OSError as e:
            self.log(f"lights: couldn't save {STATE_FILE}: {e.strerror or e}")
        return False

    # ---- switches and what happens ----
    def apply(self, on, reacts):
        with self.lock:
            self.reacts = reacts
            if on == self.on:
                self.lock.notify()
                return
            first, self.on = self.on is None, on
            self.lock.notify()
        self.nudge()
        if on or (not first and self.before):
            self.log(f"keyboard lights: {'on' if on else 'off'}")
        self.start()

    def start(self):
        """The thread runs while the lights are on, and once more to put the old colours back."""
        with self.lock:
            if (self.on or self.before) and self.thread is None:
                self.thread = threading.Thread(target=self.run, daemon=True)
                self.thread.start()

    def set(self, wanted):
        changes = self.clean(wanted)
        if not changes:
            return
        with self.lock:
            self.look = {**self.look, **changes}
            self.lock.notify()
        self.save_soon()  # a slider sends many of these
        self.nudge()

    def save_soon(self):
        if self.save_timer is None:
            self.save_timer = GLib.timeout_add(800, self.save)

    # ---- saved looks and per-app looks (from the Keyboard Lights window). Each returns "" or what is wrong. ----
    def save_look(self, name):
        name = name_of(name)
        if name is None:
            return f"A name needs 1 to {MAX_NAME} letters"
        if name not in self.looks and len(self.looks) >= MAX_SAVED:
            return f"There are {MAX_SAVED} saved looks already: delete one first"
        with self.lock:
            self.looks[name] = dict(self.look)
            self.lock.notify()  # an app in front may wear it
        self.save_soon()
        self.nudge()
        return ""

    def use_look(self, name):
        if name not in self.looks:
            return "That look isn't saved any more"
        self.set(self.looks[name])
        return ""

    def rename_look(self, name, new):
        new = name_of(new)
        if name not in self.looks:
            return "That look isn't saved any more"
        if new is None:
            return f"A name needs 1 to {MAX_NAME} letters"
        if new != name and new in self.looks:
            return f"There is a look called {new} already"
        with self.lock:
            self.looks = {new if k == name else k: v for k, v in self.looks.items()}
            self.apps = {app: new if n == name else n for app, n in self.apps.items()}
        self.save_soon()
        return ""

    def delete_look(self, name):
        if name not in self.looks:
            return ""
        with self.lock:
            del self.looks[name]
            self.apps = {app: n for app, n in self.apps.items() if n != name}  # its rules go with it
            self.lock.notify()
        self.save_soon()
        self.nudge()
        return ""

    def set_rule(self, app, name):
        """name None: the app has no look of its own any more."""
        app = name_of(app, MAX_APP)
        if app is None:
            return "That app can't be told apart"
        if name is not None and name not in self.looks:
            return "Save a look first, then pick it for the app"
        if name is not None and app not in self.apps and len(self.apps) >= MAX_RULES:
            return f"There are {MAX_RULES} apps with looks already"
        with self.lock:
            if name is None:
                self.apps.pop(app, None)
            else:
                self.apps[app] = name
            self.lock.notify()
        self.save_soon()
        self.nudge()
        return ""

    def poke(self, **now):
        """Something to react to changed: song, full, front (the app in front), screen (its colours)."""
        with self.lock:
            for key, value in now.items():
                setattr(self, key, value)
            self.lock.notify()

    def flash(self):
        if not self.on:
            return
        with self.lock:
            self.flash_until = time.monotonic() + FLASHES * FLASH_TIME * 2
            self.lock.notify()

    def look_again(self):
        """Is the light on? The answer comes with the next report."""
        with self.lock:
            self.ask = True
            self.lock.notify()

    def resumed(self):
        """The firmware forgets the colours during sleep."""
        with self.lock:
            self.keyboard.shown = None
            self.lock.notify()

    def reason(self, now):
        if self.reacts["timer"] and now < self.flash_until:
            return "timer"
        if self.reacts["memory"] and self.full:
            return "memory"
        if self.reacts["music"] and self.song:
            return "song"
        if self.reacts.get("apps") and self.apps.get(self.front) in self.looks:
            return "app"
        return None

    def active(self, why):
        """The look being worn: the app's own, or the user's."""
        return self.looks[self.apps[self.front]] if why == "app" else self.look

    def nudge(self):
        if self.on_change is not None:
            GLib.idle_add(self.on_change)

    def screen_possible(self):
        """Could the keyboard show the screen (the user's look, or an app's, uses it)?"""
        with self.lock:
            return bool(self.on) and (self.look["effect"] == "screen" or any(
                self.looks[n]["effect"] == "screen" for n in self.apps.values() if n in self.looks))

    def dancing(self, why):
        """The music effect being shown, or None: the worn look's, or the user's while a song lends its colour."""
        worn = self.look if why == "song" else self.active(why) if why in (None, "app") else None
        return worn["effect"] if worn and worn["effect"] in MUSIC else None

    def audio_possible(self):
        """Could the keyboard dance (the user's look, or an app's, uses a music effect)?"""
        with self.lock:
            return bool(self.on) and (self.look["effect"] in MUSIC or any(
                self.looks[n]["effect"] in MUSIC for n in self.apps.values() if n in self.looks))

    def needs_audio(self):
        """Is the keyboard dancing now (so the sound is worth hearing)?"""
        with self.lock:
            if not self.on or self.problem or not self.lit:
                return False
            return self.dancing(self.reason(time.monotonic())) is not None

    def dance(self, effect, own):
        """The four zones for a music effect: pulse throbs with the beat; spectrum puts bass on the left (and
        WASD), mids in the centre, treble on the right. Silence leaves them dim."""
        bass, mids, treble, beat = self.audio or (0.0, 0.0, 0.0, 0.0)
        if effect == "pulse":
            level = 0.25 + 0.75 * max(beat, 0.7 * bass)
            return [tuple(c * level for c in zone) for zone in own]
        levels = [treble, mids, bass, bass]  # the firmware's order: right, centre, left, WASD
        return [tuple(c * (0.12 + 0.88 * lv) for c in zone) for zone, lv in zip(own, levels)]

    def needs_screen(self):
        """Is the screen being shown on the keyboard now (so worth reading)?"""
        with self.lock:
            if not self.on or self.problem or not self.lit:
                return False
            why = self.reason(time.monotonic())
            return why in (None, "app") and self.active(why)["effect"] == "screen"

    def wanted(self, now):
        """(the zones' colours now, does it move by itself, why)"""
        why = self.reason(now)
        mine = self.active(why)
        if why == "timer":
            lit = int((self.flash_until - now) / FLASH_TIME) % 2 == 1
            return [rgb(FLASH if lit else "000000")] * 4, True, why
        if why == "memory":
            zones, moves = look("breathing", [AMBER] * 4, now, 4), True
        elif why == "song" and mine["effect"] in MUSIC:  # dancing in the song's colour
            zones, moves = self.dance(mine["effect"], [rgb(self.song)] * 4), True
        elif why == "song":
            effect = mine["effect"] if mine["effect"] in ("breathing", "candle") else "steady"
            zones, moves = look(effect, [self.song] * 4, now, mine["speed"]), effect != "steady"
        elif mine["effect"] == "screen" and self.screen:
            zones, moves = self.screen, True
        elif mine["effect"] in MUSIC:
            zones, moves = self.dance(mine["effect"], [rgb(c) for c in mine["colors"]]), True
        else:
            zones, moves = look(mine["effect"], mine["colors"], now, mine["speed"]), mine["effect"] != "steady"
        level = mine["brightness"] / 100
        return [tuple(c * level for c in zone) for zone in zones], moves, why

    # ---- the thread ----
    def run(self):
        while True:
            self.shine()
            with self.lock:
                if not self.on:  # else it was switched on again while the old colours went back
                    self.thread = None
                    break
        GLib.idle_add(self.tell)

    def shine(self):
        took, shown, key, since, start, looked = 0.0, None, None, 0.0, None, 0.0
        try:
            if self.on and self.keyboard.state() == "ready":
                if self.before is None:  # the first time: remember how it was
                    self.before = {"colors": self.keyboard.read("colors")}
                    GLib.idle_add(self.save)
        except OSError as e:
            self.fail(e)
        while True:
            with self.lock:
                if not self.on:
                    break
                now = time.monotonic()
                zones, moves, why = self.wanted(now)
                worn = self.active(why if why == "app" else None)
                new = (why, self.front if why == "app" else None, worn["effect"], tuple(worn["colors"]),
                       self.song if why == "song" else None, worn["brightness"])
                if new != key:  # glide from what is shown to the new look
                    key, since, start = new, now, shown
                    if why == "timer":
                        start = None
            gliding = start is not None and now - since < FADE
            if gliding:
                zones = [mix(a, b, (now - since) / FADE) for a, b in zip(start, zones)]
            try:
                colors = [text(z) for z in zones]
                took = max(took * 0.9, self.keyboard.show(colors))
                shown = zones
                self.live = colors
                if self.ask or now - looked > LOOK_EVERY:
                    self.ask, looked = False, now
                    lit = self.keyboard.read("on") != "0"
                    if lit != self.lit:
                        self.lit = lit
                        GLib.idle_add(self.tell)
                if self.problem:
                    self.problem = ""
                    GLib.idle_add(self.tell)
            except OSError as e:
                self.fail(e)
                shown = None
            with self.lock:
                if not self.on:
                    break
                if self.problem:
                    self.lock.wait(5)  # the driver may be installed meanwhile
                    self.keyboard.shown = None
                elif not self.lit and not self.ask:
                    self.lock.wait(LOOK_EVERY)  # nobody sees an effect in the dark
                    continue
                elif moves or gliding:
                    # Waiting for a poke here too would let a burst of them outrun the limit.
                    pass
                else:
                    self.lock.wait()
                    continue
            if not self.problem:
                time.sleep(max(FRAME, took / SHARE))
        # Switched off: the keyboard as it was before.
        before = self.before
        if before:
            try:
                self.keyboard.write("colors", before["colors"])
                self.before = None
                GLib.idle_add(self.save)
            except OSError as e:
                self.log(f"lights: couldn't put the earlier colours back: {e.strerror or e}")
        self.keyboard.shown = self.live = None

    def fail(self, error):
        state = self.keyboard.state()
        problem = {"missing": "missing", "denied": "denied"}.get(state) or f"The keyboard doesn't answer: {error.strerror or error}"
        if problem != self.problem:
            self.problem, self.live = problem, None
            if problem not in ("missing", "denied"):
                self.log(f"lights: {problem}")
            GLib.idle_add(self.tell)

    def tell(self):
        self.changed()
        return False

    # ---- what the Extras window and the Lights tab show ----
    def status(self):
        if not self.on:
            return desktop.ok()
        if self.problem == "missing":
            return desktop.problem("Its driver isn't loaded (omen-lights)")
        if self.problem == "denied":
            return desktop.problem("The driver is there, but you aren't allowed to use it")
        if self.problem:
            return desktop.problem(self.problem)
        if not self.lit:
            return desktop.ok("On, but the keyboard's light is off: press its light key (Fn+F4)")
        why = self.reason(time.monotonic())
        if why == "app":
            return desktop.ok(f"On: {self.apps.get(self.front, 'the look')} for the app in front")
        return desktop.ok("On" + {"song": ": the song's colour", "memory": ": amber, memory is nearly full", "timer": ": timer done"}.get(why, ""))

    def accent(self):
        """The user's own four colours for the Extras window while the keyboard shows them, else None.
        A zone left dark borrows the brightest one; dim colours are lifted so they show on a dark window."""
        if not self.on or self.problem or not self.lit:
            return None
        zones = [rgb(c) for c in self.look["colors"]]
        lit = [z for z in zones if max(z) >= 48]
        if not lit:
            return None
        out = []
        for z in zones:
            if max(z) < 48:
                z = max(lit, key=max)
            h, s, v = colorsys.rgb_to_hsv(*(c / 255 for c in z))
            out.append(text(hue(h, s, max(v, 0.6))))
        return out

    def report(self):
        return {"on": bool(self.on), "problem": self.problem, "live": self.live, "lit": self.lit, "why": self.reason(time.monotonic()) if self.on else None,
                "reacts": self.reacts, **self.look}

    def report_all(self):
        """For the Keyboard Lights window: the report, with the saved looks and per-app rules."""
        with self.lock:
            looks = [{"name": k, **v} for k, v in self.looks.items()]
            apps = [{"app": k, "look": v} for k, v in self.apps.items()]
            front = self.front
        return {**self.report(), "saved": looks, "apps": apps, "front": front}

    def stop(self):
        """The service stops: the keyboard keeps its colours, and the next start carries on."""
        if self.save_timer is not None:
            GLib.source_remove(self.save_timer)
            self.save()
