#!/usr/bin/python3
"""Quick Look, touchpad gestures (mactouch.py) and Spotlight's shortcut (spotlight.py), without a desktop: the
previewer's service file, Touchégg's helper, the add-on's fingers, Super+Space taken and given back, and the
catalog rows. Run: mactouch_test.py"""
import json, os, shutil, sys, tempfile, types
HERE = os.path.dirname(os.path.abspath(__file__)); W = tempfile.mkdtemp(prefix="mactouch-")
os.environ.update(XDG_STATE_HOME=f"{W}/state", XDG_DATA_HOME=f"{W}/data", XDG_CONFIG_HOME=f"{W}/config",
                  XDG_RUNTIME_DIR=f"{W}/run", HOME=f"{W}/home",
                  GSETTINGS_BACKEND="memory")  # nothing here reaches the real settings
os.environ.pop("DISPLAY", None)
HUB = os.path.join(os.path.dirname(HERE), "hub")
GESTURES = f"{HERE}/addons/x11gestures" if os.path.isdir(f"{HERE}/addons/x11gestures") else \
    os.path.expanduser("~/.local/share/gnome-shell/extensions/x11gestures@joseexposito.github.io")
os.environ["DESKBOND_CONFIG"] = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json"); os.environ["TZ"] = "Etc/GMT-5"
sys.path.insert(0, HUB); sys.dont_write_bytecode = True
import gi; gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib
import mactouch, spotlight, desktop
results = []
def check(name, good, detail=""): results.append(bool(good)); print(f"{'pass' if good else 'FAIL'}  mac touches: {name}" + (f"   [{detail}]" if not good else ""))
def read(path):
    try: return open(path).read()
    except OSError: return None
def write_file(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True); open(path, "w").write(text); return True
calls = []
class Conn:
    def call(self, *args): calls.append(("call", args[0], args[3]))
class Desk:
    def __init__(self): self.lines, self.session = [], Conn()
    def log(self, m): self.lines.append(m)
    def changed(self): pass
owner = [False]
def fake_call(conn, target, method, params=None, reply=None, timeout=5000):
    calls.append((method, params.unpack() if params is not None else None))
    return GLib.Variant("(b)", (owner[0],)) if method == "NameHasOwner" else None
mactouch.desktop.call = fake_call
mactouch.system_service_dirs = lambda: [f"{W}/sys/dbus-1/services"]  # the system's folder, pretend
class FakeAddOn:
    def __init__(self, desk): self.on, self.calls, self.status = None, [], desktop.ok("On")
    def apply(self, on):
        if on != self.on: self.calls.append(on)
        self.on = on
    def stop(self): self.calls.append("stop")
mactouch.GestureAddOn = spotlight.AddOn = FakeAddOn
desk = Desk()

# ---- Quick Look ----
SYSTEM = f"{W}/sys/dbus-1/services/{mactouch.PREVIEWER}.service"
check("the override lives in the user's own D-Bus folder (it comes before the system's)",
      mactouch.OVERRIDE == f"{W}/data/dbus-1/services/org.gnome.NautilusPreviewer.service", mactouch.OVERRIDE)
q = mactouch.QuickLook(desk, write_file)
q.apply(False)
check("off from the start: the previewer's name points at our stand-in, marked as ours",
      "quicklook_off.py" in read(mactouch.OVERRIDE) and "Exec=/usr/bin/python3 -I" in read(mactouch.OVERRIDE) and f"Name={mactouch.PREVIEWER}" in read(mactouch.OVERRIDE) and mactouch.ours(mactouch.OVERRIDE))
check("…the bus is told to read it again, and nothing is closed (nothing was open)", ("ReloadConfig", None) in calls and not any(c[0] == "call" for c in calls), calls)
check("…and the row says Off", q.status == desktop.ok())
calls.clear(); q.apply(False)
check("off again: no new reload", not calls, calls)
q.apply(True)
check("on, not installed yet: the file is gone and the row says gnome-sushi is missing",
      not os.path.exists(mactouch.OVERRIDE) and "gnome-sushi" in q.status["text"] and not q.status["problem"], q.status)
write_file(SYSTEM, "[D-BUS Service]\nName=org.gnome.NautilusPreviewer\nExec=/usr/libexec/org.gnome.NautilusPreviewer\n")
q.apply(True)
check("installed: On", q.status == desktop.ok("On"), q.status)
calls.clear(); owner[0] = True; q.apply(False)
check("a preview open when it goes off is closed (without starting the previewer)",
      ("call", mactouch.PREVIEWER, "Close") in calls and ("NameHasOwner", (mactouch.PREVIEWER,)) in calls, calls)
owner[0] = False; os.unlink(mactouch.OVERRIDE); q2 = mactouch.QuickLook(desk, write_file); q2.apply(False)
check("the service restarts with it off: the file is put back", os.path.exists(mactouch.OVERRIDE))
mine = "[D-BUS Service]\nName=org.gnome.NautilusPreviewer\nExec=/home/me/my-previewer\n"
write_file(mactouch.OVERRIDE, mine)
q3 = mactouch.QuickLook(desk, write_file); q3.apply(True)
check("a file of the user's own there: never touched, and the row says why", read(mactouch.OVERRIDE) == mine and q3.status["problem"], q3.status)
q3.apply(False)
check("…switching off doesn't overwrite it either", read(mactouch.OVERRIDE) == mine and q3.status["problem"])
os.unlink(mactouch.OVERRIDE)
q3.apply(False); q3.apply(True); q3.apply(False)
check("off, on, off: the file follows each time", os.path.exists(mactouch.OVERRIDE) and mactouch.ours(mactouch.OVERRIDE))
os.chmod(os.path.dirname(mactouch.OVERRIDE), 0o500)
try:
    os.unlink(mactouch.OVERRIDE) if False else None
    q4 = mactouch.QuickLook(desk, write_file); q4.apply(True)
    check("a folder that can't be changed: a problem row, no crash", q4.status["problem"], q4.status)
finally:
    os.chmod(os.path.dirname(mactouch.OVERRIDE), 0o700)

# ---- touchpad gestures ----
ext = f"{W}/data/gnome-shell/extensions/{mactouch.GESTURES}"
os.makedirs(os.path.dirname(ext), exist_ok=True); os.symlink(GESTURES, ext)
check("the add-on's settings folder is where GNOME keeps it", mactouch.GESTURE_SCHEMAS == f"{ext}/schemas")
def fingers():
    source = Gio.SettingsSchemaSource.new_from_directory(mactouch.GESTURE_SCHEMAS, Gio.SettingsSchemaSource.get_default(), False)
    return Gio.Settings.new_full(source.lookup(mactouch.GESTURE_SCHEMA, False), None, None).get_int("swipe-fingers")
proc = f"{W}/unix"
mactouch.PROC_UNIX = proc
open(proc, "w").write("Num       RefCount Protocol Flags    Type St Inode Path\n0000000000000000: 00000002 00000000 00010000 0001 01 1234 @touchegg\n")
mactouch.daemon_running.__defaults__ = (proc,)
g = mactouch.Gestures(desk, write_file)
g.apply(False, "3")
check("off from the start: the add-on stays off, and Touchégg's own helper is left alone",
      g.addon.calls == [False] and not os.path.exists(mactouch.TOUCHEGG_HELPER), g.addon.calls)
check("…and its row says Off", g.status() == desktop.ok())
g.apply(True, "3")
check("on: Touchégg's own helper is kept from starting at login", "Hidden=true" in read(mactouch.TOUCHEGG_HELPER) and mactouch.ours(mactouch.TOUCHEGG_HELPER))
check("on: the add-on on, three fingers, and the row says so", g.addon.on and fingers() == 3 and g.status()["text"] == "On, 3 fingers", g.status())
g.apply(True, "4")
check("four fingers: written, and the add-on restarted (it reads them only when it starts)",
      fingers() == 4 and g.addon.calls[-2:] == [False, True] and g.status()["text"] == "On, 4 fingers", (g.addon.calls, g.status()))
n = len(g.addon.calls); g.apply(True, "4")
check("the same again: no restart", len(g.addon.calls) == n)
g.apply(True, "7")
check("a number it doesn't know: three", fingers() == 3 and g.fingers == 3)
open(proc, "w").write("Num RefCount Protocol Flags Type St Inode Path\n")
check("Touchégg's service not running: the row says no swipes arrive", "isn't running" in g.status()["text"], g.status())
open(proc, "w").write("0: 00000002 00000000 00010000 0001 01 1 @touchegg\n")
os.unlink(mactouch.TOUCHEGG_HELPER); write_file(mactouch.TOUCHEGG_HELPER, "[Desktop Entry]\nName=mine\nExec=touchegg\n")
g.apply(True, "3")
check("an autostart file of the user's own: left alone, and the row mentions it",
      "Name=mine" in read(mactouch.TOUCHEGG_HELPER) and "may start" in g.status()["text"], g.status())
os.unlink(mactouch.TOUCHEGG_HELPER)
g.addon.status = desktop.problem("The add-on failed: oops"); g.apply(True, "3")
check("the add-on failed: its problem shows", g.status()["problem"] and "oops" in g.status()["text"])
g.addon.status = desktop.ok("On"); g.apply(False, "3")
check("off: the add-on off; Touchégg's helper may start again", g.addon.on is False and not os.path.exists(mactouch.TOUCHEGG_HELPER))
os.unlink(ext); g5 = mactouch.Gestures(desk, write_file); g5.apply(True, "4")
check("the add-on not installed yet: no settings written, no crash, the add-on is still asked for",
      g5.addon.on and not g5.trouble, g5.trouble)
try:
    mactouch.write_fingers(3, f"{W}/nowhere")
    check("unreadable settings raise LookupError", False)
except LookupError:
    check("unreadable settings raise LookupError", True)

# ---- Spotlight's shortcut ----
keys = Gio.Settings.new(spotlight.KEYS_SCHEMA)
DEFAULT = list(keys.get_strv(spotlight.KEY))
check("GNOME's default really is Super+Space for the next layout (what we free)", any(spotlight.is_shortcut(a) for a in DEFAULT), DEFAULT)
state = {"spotlight": False}
s = spotlight.Spotlight(desk, write_file)
def go(): s.apply(lambda k: state.get(k, k.startswith("spotlight_")))
go()
check("off from the start: the add-on off, the keys untouched", s.addon.calls == [False] and list(keys.get_strv(spotlight.KEY)) == DEFAULT)
order = []
s.addon.apply = (lambda real: lambda on: (order.append(("addon", on)), real(on)))(s.addon.apply)
keys.connect("changed::switch-input-source", lambda *_: order.append(("keys", list(keys.get_strv(spotlight.KEY)))))
state["spotlight"] = True; go()
now = list(keys.get_strv(spotlight.KEY))
check("on: Super+Space is taken from the layouts, and only it", not any(spotlight.is_shortcut(a) for a in now)
      and now == [a for a in DEFAULT if not spotlight.is_shortcut(a)], now)
check("…before the add-on starts (so it finds the key free)", order and order[0][0] == "keys" and order[-1] == ("addon", True), order)
check("the status says to press Super+Space, and every part is on", s.status_rows()["spotlight"]["text"] == "On: press Super+Space"
      and all(s.status_rows()[p]["text"] == "On" for p in spotlight.PARTS), s.status_rows())
go()
check("on again: nothing changes", list(keys.get_strv(spotlight.KEY)) == now)
order.clear(); state["spotlight"] = False; go()
check("off: the add-on stops first, then the key goes back", list(keys.get_strv(spotlight.KEY)) == DEFAULT
      and order[0] == ("addon", False) and order[-1][0] == "keys" and not os.path.exists(spotlight.FREED), order)
state["spotlight"] = True; go(); keys.set_strv(spotlight.KEY, ["<Alt>F1"]); state["spotlight"] = False; go()
check("changed meanwhile by the user: their choice stays, the record goes", list(keys.get_strv(spotlight.KEY)) == ["<Alt>F1"]
      and not os.path.exists(spotlight.FREED))
keys.set_strv(spotlight.KEY, ["<super>Space", "XF86Keyboard"]); state["spotlight"] = True; go()
check("written another way (<super>Space): still found", list(keys.get_strv(spotlight.KEY)) == ["XF86Keyboard"])
keys.set_strv(spotlight.KEY, ["<Super>space", "XF86Keyboard"])
check("taken back by something meanwhile: the row says so", "still GNOME's key" in s.status_rows()["spotlight"]["text"], s.status_rows())
s2 = spotlight.Spotlight(desk, write_file); s2.apply(lambda k: state.get(k, True))
check("the service restarts while on: the key is freed again, and the first record kept to give back",
      list(keys.get_strv(spotlight.KEY)) == ["XF86Keyboard"] and json.load(open(spotlight.FREED))["before"] == ["<Super>space", "XF86Keyboard"])
state["spotlight"] = False; s2.apply(lambda k: state.get(k, True))
check("…and off puts it back", list(keys.get_strv(spotlight.KEY)) == ["<Super>space", "XF86Keyboard"])
keys.set_strv(spotlight.KEY, ["XF86Keyboard"]); open(spotlight.FREED, "w").write("{broken")
s3 = spotlight.Spotlight(desk, write_file); s3.apply(lambda k: False)
check("a damaged record: ignored and removed, nothing changed", list(keys.get_strv(spotlight.KEY)) == ["XF86Keyboard"] and not os.path.exists(spotlight.FREED))
state.update(spotlight=True, spotlight_files=False); go()
check("a part off: its row says Off", s.status_rows()["spotlight_files"]["text"] == "Off" and s.status_rows()["spotlight_apps"]["text"] == "On")
state["spotlight"] = False; go()
check("master off: each part on says it waits for Spotlight", s.status_rows()["spotlight_apps"]["text"] == "On, but Spotlight is off")
keys.set_strv(spotlight.KEY, DEFAULT)

# ---- window effects ----
RealGenie, RealWobbly = mactouch.GenieAddOn, mactouch.WobblyAddOn
for real, folder in ((RealGenie, "magic-lamp"), (RealWobbly, "wobbly")):
    meta = json.load(open(f"{HERE}/addons/{folder}/metadata.json"))
    check(f"{real.name}: its uuid is the reviewed add-on's, and GNOME 46 is supported",
          real.uuid == meta["uuid"] and "46" in meta["shell-version"], (real.uuid, meta["uuid"]))
    check(f"{real.name}: compiled settings ship with it (the add-on reads them when it starts)",
          os.path.exists(f"{HERE}/addons/{folder}/schemas/gschemas.compiled"))
    check(f"{real.name}: not found yet says what is needed, and to press Alt+F2 r", "Alt+F2" in real.missing and "README" in real.missing)
mactouch.GenieAddOn = mactouch.WobblyAddOn = FakeAddOn
anim = Gio.Settings.new(desktop.INTERFACE)
anim.set_boolean("enable-animations", True)
def spin():
    while GLib.MainContext.default().iteration(False): pass
changes = []
desk.changed = lambda: changes.append(1)
fx = mactouch.WindowEffects(desk)
genie, wobbly = fx.addons["effects_genie"], fx.addons["effects_wobbly"]
def state(): return (genie.on, wobbly.on)
def rows(): return {k: v["text"] for k, v in fx.status_rows().items()}
fx.apply(False, mactouch.EFFECTS)
check("off from the start: both add-ons off", state() == (False, False), state())
check("…the master says Off and each part waits for it", rows() == {"effects": "Off", "effects_genie": "On, but window effects are off",
                                                                    "effects_wobbly": "On, but window effects are off"}, rows())
fx.apply(True, mactouch.EFFECTS)
check("master and both parts on: both add-ons on, every row On", state() == (True, True) and set(rows().values()) == {"On"}, rows())
fx.apply(True, ["effects_genie"])
check("genie only: wobbly goes off, its row says Off, the master stays On",
      state() == (True, False) and rows() == {"effects": "On", "effects_genie": "On", "effects_wobbly": "Off"}, rows())
fx.apply(True, ["effects_wobbly"])
check("wobbly only: genie goes off", state() == (False, True) and rows()["effects_genie"] == "Off", rows())
fx.apply(True, [])
check("master on, both parts off: both add-ons off, and the master says so",
      state() == (False, False) and rows()["effects"] == "On, but both effects are off", rows())
fx.apply(True, ["effects_genie", "nonsense", "effects_wobbly"])
check("an unknown part is ignored", state() == (True, True) and fx.wanted == set(mactouch.EFFECTS), fx.wanted)
changes.clear(); anim.set_boolean("enable-animations", False); spin()
check("GNOME's animations switched off: both add-ons go off at once (they'd still animate), and the window is told",
      state() == (False, False) and changes, (state(), changes))
check("…every row says why, the master says where to change it",
      "animations are off" in rows()["effects_genie"] and "animations are off" in rows()["effects_wobbly"]
      and "Reduce Animation" in rows()["effects"] and not any(v["problem"] for v in fx.status_rows().values()), rows())
fx.apply(True, mactouch.EFFECTS)
check("…a switch flipped meanwhile doesn't bring them back", state() == (False, False), state())
anim.set_boolean("enable-animations", True); spin()
check("animations back on: both add-ons come back", state() == (True, True), state())
fx.apply(False, mactouch.EFFECTS); anim.set_boolean("enable-animations", False); spin(); anim.set_boolean("enable-animations", True); spin()
check("master off: animations going off and on don't switch anything on", state() == (False, False) and rows()["effects"] == "Off", state())
fx.apply(True, mactouch.EFFECTS)
genie.status = desktop.ok(RealGenie.missing)
check("an add-on GNOME hasn't found yet: its row and the master say Alt+F2 r",
      rows()["effects_genie"] == RealGenie.missing and rows()["effects"] == RealGenie.missing and rows()["effects_wobbly"] == "On", rows())
wobbly.status = desktop.problem("The add-on failed: boom")
check("an add-on that failed: the master shows the failure, as a problem",
      fx.status_rows()["effects"] == desktop.problem("The add-on failed: boom"), fx.status_rows()["effects"])
genie.status = wobbly.status = desktop.ok("On")
fx.stop()
check("stopping: both add-ons stop following GNOME (and are left as they are)", genie.calls[-1] == "stop" and wobbly.calls[-1] == "stop")
mt = mactouch.MacTouches(desk, write_file, animations=anim)
on = {"effects", "effects_genie"}
mt.apply(lambda k: k in on, lambda k: "3")
check("through Mac touches: the switches reach the effects", (mt.effects.addons["effects_genie"].on, mt.effects.addons["effects_wobbly"].on) == (True, False))
check("…and its rows include all three", {"effects", "effects_genie", "effects_wobbly"} <= set(mt.status_rows()))

# the real add-on class, with GNOME's answers made up
class Asked(RealGenie):
    answers = []
    def follow(self): pass
    def user_extensions_on(self): return self.extensions_on
    def info(self):
        a = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(a, Exception): raise a
        return a
def asked(answers, extensions_on=True):
    a = Asked(desk); a.answers, a.extensions_on = list(answers), extensions_on
    calls.clear(); a.apply(True); return a
a = asked([{}])
check("real add-on, not installed: nothing asked of GNOME, the row says Alt+F2 r", a.status == desktop.ok(RealGenie.missing) and not calls, (a.status, calls))
a = asked([{"state": 6, "enabled": False}, {"state": 1, "enabled": True}])
check("found but never switched on (state 6): GNOME is asked to switch it on, then On",
      ("EnableExtension", (RealGenie.uuid,)) in calls and a.status == desktop.ok("On"), (a.status, calls))
calls.clear(); a.answers = [{"state": 1, "enabled": True}]; a.apply(False)
check("…and off asks GNOME to switch it off", ("DisableExtension", (RealGenie.uuid,)) in calls, calls)
a = asked([{"state": 3, "error": "boom", "enabled": True}])
check("failed in GNOME: a problem row with GNOME's reason", a.status == desktop.problem("The add-on failed: boom"), a.status)
a = asked([{"state": 1, "enabled": True}], extensions_on=False)
check("all add-ons switched off in the Extensions app: a problem row says so", a.status["problem"] and "Extensions app" in a.status["text"], a.status)
a = asked([GLib.Error("no shell")])
check("GNOME can't be reached: a problem row, no crash", a.status["problem"] and "Can't reach" in a.status["text"], a.status)
b = Asked(desk); b.answers = [{"state": 1, "enabled": True}]; calls.clear(); b.apply(False)
check("off from the start: GNOME isn't asked anything (an add-on switched on by hand stays)", not calls and b.status == desktop.ok(), calls)

# ---- the catalog ----
sys.argv = ["extras.py"]
extras = types.ModuleType("extras"); extras.__file__ = f"{HUB}/extras.py"
exec(compile(open(f"{HUB}/extras.py").read(), "extras.py", "exec"), extras.__dict__)
cat = extras.build_catalog()
sections = {sec["title"]: sec for sec in cat["sections"]}
spot = {r["key"]: r for r in sections.get("Spotlight", {"rows": []})["rows"]}
check("a Spotlight section: its master (off) and one switch per kind of result (on), with names",
      sections.get("Spotlight", {}).get("master") == "spotlight" and list(spot) == ["spotlight", *spotlight.PARTS]
      and spot["spotlight"]["default"] is False and all(spot[p]["default"] is True and spot[p].get("short") and spot[p].get("group") for p in spotlight.PARTS), list(spot))
mac = {r["key"]: r for r in sections.get("Mac touches", {"rows": []})["rows"]}
check("a Mac touches section: Quick Look as GNOME has it, gestures off, and 3 or 4 fingers (3)",
      list(mac) == ["quicklook", "gestures", "gestures_fingers"] and mac["quicklook"]["default"] is True and mac["gestures"]["default"] is False
      and [c["value"] for c in mac["gestures_fingers"]["choices"]] == list(mactouch.FINGERS) and mac["gestures_fingers"]["default"] == "3")
lights = {r["key"]: r for r in sections["Keyboard lights"]["rows"]}
check("the lights have a Per-app looks switch (on under the master) and an Open Keyboard Lights button",
      lights.get("lights_apps", {}).get("default") is True and any(a["key"] == "open-lights" for a in cat["actions"]))
fxrows = {r["key"]: r for r in sections.get("Window effects", {"rows": []})["rows"]}
check("a Window effects section: its master (off), then Genie minimize and Wobbly windows (on under it), with names",
      sections.get("Window effects", {}).get("master") == "effects" and list(fxrows) == ["effects", *mactouch.EFFECTS]
      and fxrows["effects"]["default"] is False and all(fxrows[p]["default"] is True and fxrows[p].get("short") and fxrows[p].get("group") == "Effects" for p in mactouch.EFFECTS), list(fxrows))
check("…its help says GNOME's animations must be on", "Reduce" in fxrows.get("effects", {}).get("help", ""))
look_rows = {r["key"]: r for r in sections["Screen and look"]["rows"]}
check("start on the desktop: a row under Screen and look, off until it's wanted",
      look_rows.get("startup_desktop", {}).get("default") is False and "dock" in look_rows["startup_desktop"].get("help", ""), look_rows.get("startup_desktop"))
smeta = json.load(open(f"{HERE}/../extensions/startup@deskbond/metadata.json"))
check("…its add-on is the one the hub switches, for GNOME 46, and declares two session modes (so GNOME starts it early)",
      smeta["uuid"] == desktop.STARTUP == desktop.StartupDesktop.uuid and smeta["shell-version"] == ["46"]
      and sorted(smeta["session-modes"]) == ["unlock-dialog", "user"], smeta)
check("…not found yet says to press Alt+F2 r", "Alt+F2" in desktop.StartupDesktop.missing)
check("every new section has its icon drawn for the window", all(sections[t].get("icon_svg") for t in ("Spotlight", "Mac touches", "Window effects")))
every_key = [r["key"] for sec in extras.CATALOG["sections"] for r in sec["rows"]]
check("the new keys are new (no clash with any other row)", len(set(every_key)) == len(every_key))
src = open(f"{HUB}/extras.py").read()
check("if the screen module is broken, the new rows show it too", '"spotlight",\n                        "quicklook", "gestures"' in src)
check("…and the start-on-the-desktop row", '"startup_desktop"' in src[src.index("broken = {"):])
check("…the window effects rows too", '"effects", "effects_genie",\n                        "effects_wobbly"' in src)

shutil.rmtree(W, ignore_errors=True)
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
