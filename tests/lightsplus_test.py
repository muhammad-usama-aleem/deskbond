#!/usr/bin/python3
"""The Keyboard Lights window's half of the hub, on a pretend driver: saved looks, per-app looks, screen sync
(lights.py) and the window's connection (lightshub.py), with the window's own colour rules (lights_window.py).
Needs no desktop. Run: lightsplus_test.py"""
import json, os, shutil, socket, sys, tempfile, time, types
HERE = os.path.dirname(os.path.abspath(__file__)); W = tempfile.mkdtemp(prefix="lightsplus-"); DEV = f"{W}/dev"
os.environ.update(EXTRAS_LIGHTS=DEV, XDG_STATE_HOME=f"{W}/state", XDG_RUNTIME_DIR=f"{W}/run", HOME=f"{W}/home",
                  DBUS_SESSION_BUS_ADDRESS="unix:path=/nonexistent", GSETTINGS_BACKEND="memory")
os.environ.pop("DISPLAY", None); os.makedirs(f"{W}/run")
HUB = os.path.join(os.path.dirname(HERE), "hub")
os.environ["DESKBOND_CONFIG"] = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json"); os.environ["TZ"] = "Etc/GMT-5"
sys.path.insert(0, HUB); sys.dont_write_bytecode = True
import gi; gi.require_version("Gtk", "3.0")
from gi.repository import GLib
import lights, lightshub
sys.argv = ["extras.py"]
extras = types.ModuleType("extras"); extras.__file__ = f"{HUB}/extras.py"
exec(compile(open(f"{HUB}/extras.py").read(), "extras.py", "exec"), extras.__dict__)
results = []
def check(name, good, detail=""): results.append(bool(good)); print(f"{'pass' if good else 'FAIL'}  lights+: {name}" + (f"   [{detail}]" if not good else ""))
def spin(s): loop = GLib.MainLoop(); GLib.timeout_add(int(s * 1000), loop.quit); loop.run()
BEFORE = "aa0000 00bb00 0000cc 123456"
os.makedirs(DEV); open(f"{DEV}/colors", "w").write(BEFORE + "\n"); open(f"{DEV}/on", "w").write("1\n")
def kb(): return open(f"{DEV}/colors").read().split()
def save(path, text): os.makedirs(os.path.dirname(path), exist_ok=True); open(path, "w").write(text)
def saved(): return json.load(open(lights.STATE_FILE))
ALL = dict(music=True, timer=True, memory=True, apps=True)
logs = []
def new(): return lights.Lights(logs.append, save, lambda: None)

# ---- saved looks ----
l = new(); l.apply(True, ALL); l.set({"colors": ["ff0000"] * 4, "effect": "steady", "brightness": 100}); spin(1.0)
check("starting point: red", kb() == ["ff0000"] * 4, kb())
check("save a look: no complaint", l.save_look("  Gaming   red ") == "")
check("its name is tidied (spaces run together) and it holds the whole look",
      l.looks == {"Gaming red": {"colors": ["ff0000"] * 4, "effect": "steady", "speed": 5, "brightness": 100}}, l.looks)
for bad in ("", "   ", "x" * 41, "bell\x07", "nul\x00", "\x9b", 7, None, ["x"]):
    if l.save_look(bad) == "":
        check(f"a name that can't be ({bad!r}) is refused", False); break
else:
    check("names that can't be (empty, 41 letters, control characters, not text) are refused, with a reason", True)
check("40 letters is fine", l.save_look("y" * 40) == "" and l.delete_look("y" * 40) == "")
l.set({"colors": ["0000ff"] * 4, "effect": "breathing", "speed": 7}); spin(0.3)
check("save the same name again: it's replaced by the new look", l.save_look("Gaming red") == "" and l.looks["Gaming red"]["colors"] == ["0000ff"] * 4)
l.save_look("Blue"); l.set({"colors": ["ffffff"] * 4, "effect": "steady"}); spin(1.0)
check("use a saved look: the keyboard wears it", l.use_look("Blue") == "" and l.look["colors"] == ["0000ff"] * 4 and l.look["effect"] == "breathing")
check("using one that's gone: a reason, nothing changes", l.use_look("Nope") != "" and l.look["colors"] == ["0000ff"] * 4)
check("rename: done", l.rename_look("Blue", "Night") == "" and "Night" in l.looks and "Blue" not in l.looks)
check("rename onto another look's name: refused", l.rename_look("Night", "Gaming red") != "" and "Night" in l.looks)
check("rename to a bad name or from a missing one: refused", l.rename_look("Night", "") != "" and l.rename_look("Ghost", "X") != "")
check("rename to the same name: fine", l.rename_look("Night", "Night") == "")
for i in range(60): l.save_look(f"look {i}")
check(f"at most {lights.MAX_SAVED} saved looks, then a reason", len(l.looks) == lights.MAX_SAVED and l.save_look("one more") != "", len(l.looks))
for i in range(60): l.delete_look(f"look {i}")
check("deleting a look that isn't there: quietly fine", l.delete_look("look 99") == "")
spin(1.0)
check("saved looks are kept on disk", set(saved()["saved"]) == {"Gaming red", "Night"}, saved().get("saved"))

# ---- per-app looks ----
l.set({"colors": ["00ff00"] * 4, "effect": "steady", "brightness": 100}); l.save_look("Red"); l.rename_look("Gaming red", "Game")
l.set_rule("steam_app_570", "Red") if False else None
l.looks["Red"] = {"colors": ["ff0000"] * 4, "effect": "steady", "speed": 5, "brightness": 100}
check("a rule for an app: no complaint", l.set_rule("steam_app_570", "Red") == "")
check("a rule for a look that isn't saved: refused", l.set_rule("code", "Missing") != "" and "code" not in l.apps)
check("a rule for an app with no name: refused", l.set_rule("", "Red") != "" and l.set_rule("x" * 201, "Red") != "")
spin(1.0); check("another app in front: your own look", kb() == ["00ff00"] * 4, kb())
l.poke(front="steam_app_570"); spin(1.0)
check("the app in front: its look", kb() == ["ff0000"] * 4 and l.reason(time.monotonic()) == "app", kb())
check("the row says whose look it is", "Red" in l.status()["text"], l.status())
l.poke(song="0000ff"); spin(1.0); check("a song still comes first", kb() == ["0000ff"] * 4, kb()); l.poke(song=None); spin(1.0)
l.apply(True, dict(ALL, apps=False)); spin(1.0); check("per-app looks switched off: your own look, app or not", kb() == ["00ff00"] * 4, kb())
l.apply(True, ALL); spin(1.0); check("on again: the app's look", kb() == ["ff0000"] * 4, kb())
l.poke(front=None); spin(1.0); check("nothing in front (the desktop): your look", kb() == ["00ff00"] * 4, kb())
l.poke(front="steam_app_570"); l.delete_look("Red"); spin(1.0)
check("the app's look deleted: its rule goes too, and your look is back", "steam_app_570" not in l.apps and kb() == ["00ff00"] * 4, [l.apps, kb()])
l.looks["Red"] = {"colors": ["ff0000"] * 4, "effect": "steady", "speed": 5, "brightness": 50}; l.set_rule("steam_app_570", "Red"); spin(1.0)
check("an app's look has its own brightness", kb() == ["800000"] * 4, kb())
l.rename_look("Red", "Crimson"); spin(0.3)
check("renaming a look keeps its rules", l.apps.get("steam_app_570") == "Crimson")
check("remove the rule: done", l.set_rule("steam_app_570", None) == "" and "steam_app_570" not in l.apps); spin(1.0)
check("…and your look is back", kb() == ["00ff00"] * 4, kb())
for i in range(120): l.set_rule(f"app{i}", "Crimson")
check(f"at most {lights.MAX_RULES} apps with looks", len(l.apps) == lights.MAX_RULES and l.set_rule("app_extra", "Crimson") != "", len(l.apps))
for i in range(120): l.set_rule(f"app{i}", None)
l.set_rule("steam_app_570", "Crimson"); spin(1.0)
save_text = json.dumps({**saved(), "saved": {**saved()["saved"], "bad\x07": {"colors": ["ff0000"] * 4}, "Half": {"colors": ["ff0000"] * 4}},
                        "apps": {**saved()["apps"], "ghost": "Nope", "": "Crimson"}})
save(lights.STATE_FILE, save_text); l2 = new()
check("restart: saved looks and rules come back; broken entries and rules without their look are dropped",
      set(l2.looks) == {"Game", "Night", "Crimson"} and l2.apps == {"steam_app_570": "Crimson"}, [list(l2.looks), l2.apps])
save(lights.STATE_FILE, json.dumps({**saved(), "saved": ["not", "a", "dict"], "apps": 5})); l3 = new()
check("tampered lists: no crash, nothing of them used", l3.looks == {} and l3.apps == {} and l3.look["colors"], [l3.looks, l3.apps])
spin(1.0); save(lights.STATE_FILE, save_text)

# ---- screen sync ----
l.set_rule("steam_app_570", None); l.poke(front=None)
check("screen is an effect the window may pick", "screen" in lights.EFFECTS and lights.Lights.clean({"effect": "screen"}) == {"effect": "screen"})
check("before the screen is read: needs it only when shown", not l.needs_screen())
l.set({"effect": "screen"}); spin(0.2)
check("the screen effect picked: the screen is wanted, and possible", l.needs_screen() and l.screen_possible())
spin(0.8); check("nothing read yet: your colours meanwhile", kb() == ["00ff00"] * 4, kb())
l.poke(screen=[(255, 0, 0), (0, 255, 0), (0, 0, 255), (0, 0, 255)]); spin(1.0)
check("the screen read: each zone takes its part of it", kb() == ["ff0000", "00ff00", "0000ff", "0000ff"], kb())
l.set({"brightness": 50}); spin(1.0); check("brightness still counts", kb() == ["800000", "008000", "000080", "000080"], kb()); l.set({"brightness": 100})
l.poke(song="ffff00"); spin(0.3); check("a song: the screen isn't wanted meanwhile", not l.needs_screen()); l.poke(song=None)
open(f"{DEV}/on", "w").write("0\n"); l.look_again(); spin(0.5); check("Fn+F4 off: not wanted either", not l.needs_screen())
open(f"{DEV}/on", "w").write("1\n"); l.look_again(); spin(0.5); check("back on: wanted", l.needs_screen())
l.set({"effect": "steady"}); l.looks["Screen"] = {"colors": ["ffffff"] * 4, "effect": "screen", "speed": 5, "brightness": 100}; l.set_rule("mpv", "Screen")
check("your look steady but an app's look uses the screen: possible, wanted only while that app is in front",
      l.screen_possible() and not l.needs_screen() and (l.poke(front="mpv") or l.needs_screen()))
l.poke(front=None); l.set_rule("mpv", None)
check("then nothing uses it: not possible", not l.screen_possible())
l.apply(False, ALL); spin(0.5); check("lights off: not possible", not l.screen_possible() and not l.needs_screen())
check("the colours as the zones see them: left third → left and WASD, middle → centre, right → right",
      lightshub.zones_of("L", "M", "R") == ["R", "M", "L", "L"])
row = bytes([255, 0, 0] * 30 + [0, 255, 0] * 30 + [0, 0, 255] * 30)
check("a row's thirds are averaged", [tuple(round(v) for v in t) for t in lightshub.thirds(row, 3, step=1)] == [(255, 0, 0), (0, 255, 0), (0, 0, 255)],
      lightshub.thirds(row, 3, step=1))
check("with an alpha channel too", [tuple(round(v) for v in t) for t in lightshub.thirds(bytes([10, 20, 30, 255] * 9), 4, step=1)] == [(10, 20, 30)] * 3)
check("an empty row: no crash", lightshub.thirds(b"", 3) == [(0, 0, 0)] * 3)
black, white, dull = lightshub.vivid((0, 0, 0)), lightshub.vivid((255, 255, 255)), lightshub.vivid((120, 100, 100))
check("black still glows a little, white stays white, a dull colour gets more colour",
      max(black) >= 0.17 * 255 and min(white) > 250 and (max(dull) - min(dull)) > 20, [black, white, dull])

# ---- the window's connection ----
class Pipe(extras.Pipe):
    pass
l = new()
class Hub:
    def __init__(self):
        self.lights, self.desktop, self.switches, self.did = l, None, {"lights": True, "lights_apps": True}, []
        self.island = types.SimpleNamespace(lights_changed=lambda: self.did.append("island"))
    def is_on(self, k): return self.switches.get(k, True)
    def set_switches(self, changes): self.switches.update(changes); self.did.append(("switch", changes)); l.apply(self.is_on("lights"), {k: self.is_on(f"lights_{k}") for k in l.reacts}); return True
    def apply_look(self): self.did.append("look")
    def status_soon(self): self.did.append("status")
hub = Hub(); l.apply(True, ALL)
lh = lightshub.LightsHub(hub, logs.append, Pipe)
screens = [[(250, 10, 10), (10, 250, 10), (10, 10, 250)]]
lh.reader = lambda: screens[0]
lh.start()
check("the socket is open, and only the user may use it", os.path.exists(lightshub.SOCKET_PATH) and oct(os.stat(lightshub.SOCKET_PATH).st_mode & 0o777) == "0o600",
      oct(os.stat(lightshub.SOCKET_PATH).st_mode & 0o777) if os.path.exists(lightshub.SOCKET_PATH) else "missing")
def client():
    s = socket.socket(socket.AF_UNIX); s.connect(lightshub.SOCKET_PATH); s.setblocking(False); return [s, b""]
def lines(c, wait=0.3):
    spin(wait)
    try:
        while True:
            data = c[0].recv(1 << 20)
            if not data: break
            c[1] += data
    except BlockingIOError:
        pass
    *done, c[1] = c[1].split(b"\n")
    return [json.loads(x) for x in done if x]
def send(c, **m): c[0].sendall((json.dumps(m) + "\n").encode())
def last(c, wait=0.3):
    got = [m for m in lines(c, wait) if m.get("t") == "lights"]
    return got[-1] if got else None
a = client(); first = last(a)
check("a window connects: it gets the whole state right away",
      first and {"colors", "effect", "speed", "brightness", "saved", "apps", "windows", "switches", "front", "live", "lit"} <= set(first), first and list(first))
n = len(lines(a, 1.0)); check("then about 8 reports a second while it's open", 6 <= n <= 10, n)
send(a, do="set", colors=["123456"] * 4, effect="steady"); m = last(a, 1.2)
check("set: the keyboard changes, desktop colours and the Island hear of it", m["colors"] == ["123456"] * 4 and kb() == ["123456"] * 4
      and {"look", "status", "island"} <= set(hub.did), [m["colors"], kb(), hub.did])
speed_now = last(a)["speed"]; send(a, do="set", colors=["zz"] * 4, speed=99); m = last(a)
check("nonsense in a set: nothing changes", m["colors"] == ["123456"] * 4 and m["speed"] == speed_now)
send(a, do="save", name="Deep"); m = last(a)
check("save: the look is in the next report", any(x["name"] == "Deep" and x["colors"] == ["123456"] * 4 for x in m["saved"]), m["saved"])
send(a, do="save", name=""); got = lines(a)
check("a bad name: the window is told why", any(x.get("t") == "error" and "name" in x["text"] for x in got), got[:2])
send(a, do="rule", app="code", look="Deep"); m = last(a)
check("a rule: in the report", {"app": "code", "look": "Deep"} in m["apps"], m["apps"])
send(a, do="rename", name="Deep", to="Ocean"); m = last(a)
names_now = [x["name"] for x in m["saved"]]
check("rename: the look and its rule follow", "Ocean" in names_now and "Deep" not in names_now and m["apps"] == [{"app": "code", "look": "Ocean"}], m)
send(a, do="rule", app="code", look=None); send(a, do="delete", name="Ocean"); m = last(a)
check("remove the rule and delete the look: both gone", "Ocean" not in [x["name"] for x in m["saved"]] and m["apps"] == [], m)
send(a, do="switch", key="lights_music", on=False); m = last(a)
check("a switch: the hub flips it in Deskflow's file, and the report shows it", hub.switches["lights_music"] is False and m["switches"]["lights_music"] is False)
send(a, do="switch", key="island", on=False); send(a, do="switch", key="lights", on="yes"); spin(0.3)
check("only the lights' own switches, and only true or false", "island" not in hub.switches and hub.switches["lights"] is True, hub.switches)
for junk in (b"{nope\n", b"[1,2]\n", b'{"do": "explode"}\n', b'{"do": "rule", "app": 5, "look": []}\n', b'{"do": 3}\n'): a[0].sendall(junk)
spin(0.4); check("junk lines and unknown requests: ignored, the connection stays", last(a) is not None)
b = client(); check("a second window: both get reports", last(b) is not None and last(a) is not None)
send(b, do="save", name="From B"); spin(0.3)
check("a change from one window shows in the other", any(x["name"] == "From B" for x in last(a)["saved"]))
b[0].close(); spin(0.5); check("a window closed: the hub forgets it, the other carries on", len(lh.clients) == 1 and last(a) is not None, len(lh.clients))
many = []
for _ in range(lightshub.MAX_CLIENTS + 3):
    many.append(client()); spin(0.05)  # the hub accepts on its loop, as in real life
spin(0.5)
check(f"at most {lightshub.MAX_CLIENTS} windows at once", len(lh.clients) == lightshub.MAX_CLIENTS, len(lh.clients))
for c in many: c[0].close()
spin(0.5)
import threading
a[0].setblocking(True)
def flood():
    try: a[0].sendall(b"x" * (2 * 1024 * 1024 + 10))
    except OSError: pass  # the hub hung up on it: as it should
threading.Thread(target=flood, daemon=True).start(); spin(1.0)
check("a line too long: that window is dropped, nothing else", len(lh.clients) == 0, len(lh.clients))

# the screen, through the hub
lh.sync(); send_c = client(); spin(0.2)
send(send_c, do="set", effect="screen", brightness=100); spin(1.2)
check("screen picked from the window: the screen is read and shown (right zone: the right third, and so on)",
      lh.screen_timer is not None and kb() == ["0000fa", "00fa00", "fa0000", "fa0000"], kb())
screens[0] = [(10, 10, 250)] * 3; spin(1.2)
check("the screen changes: the keyboard follows", kb() == ["0000fa"] * 4, kb())
lh.locked = True; lh.sync(); check("screen locked: the reading stops", lh.screen_timer is None)
lh.locked = False; lh.sync(); check("unlocked: it starts again", lh.screen_timer is not None)
send(send_c, do="switch", key="lights_music", on=True); spin(0.3)
l.poke(song="ff00ff"); n = [0]; lh.reader = lambda: (n.__setitem__(0, n[0] + 1), screens[0])[1]; spin(0.8)
check("a song meanwhile: the screen isn't read at all", n[0] == 0, n[0]); l.poke(song=None); spin(0.5)
check("song over: read again", n[0] > 0)
send(send_c, do="set", effect="wave"); spin(0.5)
check("another effect: the reading stops (nothing reads the screen for nothing)", lh.screen_timer is None)
lh.reader = lambda: (_ for _ in ()).throw(GLib.Error("gone")); send(send_c, do="set", effect="screen"); spin(0.6)
check("the screen can't be read: logged, no crash, the timer carries on", lh.screen_timer is not None and any("can't be read" in x for x in logs))
lh.reader = lambda: None; spin(0.3)
lh.stop()
check("stop: the socket goes, the timers too", not os.path.exists(lightshub.SOCKET_PATH) and lh.screen_timer is None and lh.report_timer is None)
send_c[0].close()

# ---- the music effects ----
import music, subprocess
l = new(); l.apply(True, ALL); l.set({"colors": ["ff0000", "00ff00", "0000ff", "ffffff"], "effect": "steady", "brightness": 100}); spin(1.0)
check("pulse and spectrum are effects the window may pick", all(e in lights.EFFECTS and lights.Lights.clean({"effect": e}) == {"effect": e} for e in lights.MUSIC))
check("no music effect: the sound isn't wanted", not l.audio_possible() and not l.needs_audio())
l.set({"effect": "pulse"}); spin(0.3)
check("pulse picked: the sound is wanted", l.audio_possible() and l.needs_audio())
spin(0.8); check("silence: pulse is dim (a quarter), your colours", kb() == ["400000", "004000", "000040", "404040"], kb())
l.poke(audio=(0.0, 0.0, 0.0, 1.0)); spin(0.5); check("a beat: full", kb() == ["ff0000", "00ff00", "0000ff", "ffffff"], kb())
l.poke(audio=(1.0, 0.0, 0.0, 0.0)); spin(0.5); check("loud bass without a beat: most of the way (0.25 + 0.75 × 0.7)", kb()[0] == "c60000", kb())
l.set({"effect": "spectrum"}); l.poke(audio=(1.0, 0.0, 0.0, 0.0)); spin(1.0)
check("spectrum, bass only: left and WASD bright, centre and right dim", kb() == ["1f0000", "001f00", "0000ff", "ffffff"], kb())
l.poke(audio=(0.0, 0.0, 1.0, 0.0)); spin(0.5)
check("treble only: the right bright", kb() == ["ff0000", "001f00", "00001f", "1f1f1f"], kb())
l.poke(audio=None); spin(0.5); check("silence: all dim", kb() == ["1f0000", "001f00", "00001f", "1f1f1f"], kb())
l.set({"brightness": 50}); l.poke(audio=(0.0, 0.0, 1.0, 0.0)); spin(0.8); check("brightness still counts", kb()[0] == "800000", kb()); l.set({"brightness": 100})
l.set({"effect": "pulse"}); l.poke(song="00ff40", audio=(0.0, 0.0, 0.0, 1.0)); spin(0.9)
check("a song with pulse picked: it dances in the song's colour", kb() == ["00ff40"] * 4 and l.needs_audio(), kb())
l.poke(audio=None); spin(0.6); check("…dim in the song's colour when it's quiet", kb() == ["004010"] * 4, kb())
l.poke(full=True); spin(0.3); check("memory nearly full: amber, and the sound isn't wanted", not l.needs_audio()); l.poke(full=False, song=None)
open(f"{DEV}/on", "w").write("0\n"); l.look_again(); spin(0.5); check("Fn+F4 off: not wanted", not l.needs_audio())
open(f"{DEV}/on", "w").write("1\n"); l.look_again(); spin(0.5)
l.set({"effect": "steady"}); l.looks["Party"] = {"colors": ["ff00ff"] * 4, "effect": "spectrum", "speed": 5, "brightness": 100}; l.set_rule("vlc", "Party")
check("an app's look uses spectrum: possible, wanted while it's in front", l.audio_possible() and not l.needs_audio() and (l.poke(front="vlc") or l.needs_audio()))
l.poke(front=None); l.set_rule("vlc", None); l.delete_look("Party")
check("nothing uses music now: not possible", not l.audio_possible())

TONE = ["/usr/bin/python3", "-c", "import math,sys,time,array\n"
        "t=0\nwhile True:\n a=array.array('h',(int(12000*math.exp(-((t+i)%8000)/400)*math.sin(2*math.pi*55*(t+i)/16000)) for i in range(640)))\n"
        " t+=640\n sys.stdout.buffer.write(a.tobytes()); sys.stdout.flush(); time.sleep(0.04)"]
class Tone(extras.AudioCapture):
    def __init__(self, *a, **k): k["command"] = TONE; super().__init__(*a, **k)
class Hub2:
    def __init__(self): self.lights, self.desktop, self.island = l, None, types.SimpleNamespace(lights_changed=lambda: None)
    def is_on(self, k): return True
    def set_switches(self, c): return True
    def apply_look(self): pass
    def status_soon(self): pass
lh2 = lightshub.LightsHub(Hub2(), logs.append, Pipe, Tone); lh2.reader = lambda: None; lh2.start()
def recorder(): return lh2.capture.proc is not None and lh2.capture.proc.poll() is None
check("lights on, steady: no recorder runs", not recorder() and not lh2.capture.running)
l.set({"effect": "pulse"}); spin(2.5)
check("pulse picked: the recorder starts (16 kHz, its own name), and the keyboard moves with a kick drum",
      recorder() and lh2.capture.rate == music.RATE and lh2.capture.name == "Deskbond lights" and l.audio is not None, (recorder(), l.audio))
seen = set()
for _ in range(25): spin(0.1); seen.add(kb()[0])
check("…the keyboard throbs (many levels in 2.5 s)", len(seen) >= 5, sorted(seen)[:6])
lh2.locked = True; lh2.sync(); spin(0.3); check("screen locked: the recorder stops", not recorder() and not lh2.capture.running)
lh2.locked = False; lh2.sync(); spin(1.0); check("unlocked: it starts again", recorder())
l.set({"effect": "wave"}); spin(0.5); check("another effect: the recorder stops", not recorder())
l.set({"effect": "spectrum"}); spin(1.0); l.apply(False, ALL); spin(0.6); check("lights off: the recorder stops", not recorder())
l.apply(True, ALL); spin(1.0); check("lights on again with spectrum: it starts", recorder())
lh2.stop(); check("stop: no recorder left", not recorder())
l.apply(False, ALL); spin(0.6)
check("captions' recorder keeps its own settings", extras.AudioCapture(lambda d: None, lambda t: None).rate == 16000
      and extras.AudioCapture(lambda d: None, lambda t: None).chunk == extras.AUDIO_CHUNK
      and extras.AudioCapture(lambda d: None, lambda t: None).name == "Deskbond captions")

# ---- the window's own rules (no window needed) ----
import importlib.util
spec = importlib.util.spec_from_file_location("lights_window", f"{HUB}/lights_window.py")
try:
    gi.require_version("Gtk", "4.0")
    lw = None  # GTK 4 can't share a process with the GTK 3 used above: checked in the window suite
except ValueError:
    lw = None
src = open(f"{HUB}/lights_window.py").read()
check("the window offers exactly the hub's effects", all(f'("{e}",' in src for e in lights.EFFECTS))
check("the window asks only for what the hub answers", all(f'do="{d}"' in src for d in ("set", "switch", "save", "use", "rename", "delete", "rule")))
check("the window connects to the hub's socket path", 'deskbond-lights.sock' in src and lightshub.SOCKET_PATH.endswith("deskbond-lights.sock"))

shutil.rmtree(W, ignore_errors=True)
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
