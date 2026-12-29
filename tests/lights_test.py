#!/usr/bin/python3
"""The keyboard lights' effects, reactions and hand-back (lights.py), on a pretend driver. Run: lights_test.py"""
import json, os, shutil, sys, tempfile, time
HERE = os.path.dirname(os.path.abspath(__file__)); W = tempfile.mkdtemp(prefix="lights-"); DEV = f"{W}/dev"
os.environ.update(EXTRAS_LIGHTS=DEV, XDG_STATE_HOME=f"{W}/state"); sys.dont_write_bytecode = True
os.environ["DESKBOND_CONFIG"] = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json"); os.environ["TZ"] = "Etc/GMT-5"
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "hub"))
from gi.repository import GLib
import lights
results = []
def check(name, good, detail=""): results.append(bool(good)); print(f"{'pass' if good else 'FAIL'}  lights: {name}" + (f"   [{detail}]" if not good else ""))
def spin(s): loop = GLib.MainLoop(); GLib.timeout_add(int(s * 1000), loop.quit); loop.run()
BEFORE = "aa0000 00bb00 0000cc 123456"
def driver(): os.makedirs(DEV, exist_ok=True); open(f"{DEV}/colors", "w").write(BEFORE + "\n"); open(f"{DEV}/on", "w").write("1\n")
def kb(): return open(f"{DEV}/colors").read().split()
def save(path, text): os.makedirs(os.path.dirname(path), exist_ok=True); open(path, "w").write(text)
def saved(): return json.load(open(lights.STATE_FILE))
logs, ALL, NONE = [], dict(music=True, timer=True, memory=True), dict(music=False, timer=False, memory=False)
new = lambda: lights.Lights(logs.append, save, lambda: None)
real = lights.Keyboard.write; writes = []; slow = [0.0]
def write(self, name, value): time.sleep(slow[0]); real(self, name, value); writes.append((time.monotonic(), name, value))
lights.Keyboard.write = write

for effect in lights.EFFECTS:  # every effect, every speed, half a minute: always four real colours
    bad = [f for sp in (1, 5, 10) for k in range(300) for f in [[lights.text(z) for z in lights.look(effect, ["ff0000", "00ff00", "0000ff", "ffffff"], k / 10, sp)]] if len(f) != 4 or not all(lights.valid(c) for c in f)]
    check(f"effect {effect}: only real colours, at every speed", not bad, bad[:2])
check("the effects that should move do", all(len({tuple(map(lights.text, lights.look(e, lights.DEFAULT["colors"], k / 5, 5))) for k in range(50)}) > 8 for e in lights.EFFECTS if e not in ("steady", "screen", *lights.MUSIC)))  # screen and music move with what they follow
l = new(); l.apply(False, ALL); spin(0.3); check("switched off from the start: the keyboard is never touched", not writes and l.thread is None)
l.apply(True, ALL); spin(0.5); check("no driver: it says so", l.status()["problem"] and "driver" in l.status()["text"], l.status()); l.apply(False, ALL); spin(5.3); check("and switching off then is clean", l.thread is None and not writes)
driver(); l.apply(True, ALL); spin(1.2); check("switched on: your colours", kb() == lights.DEFAULT["colors"], kb()); check("the colours from before are remembered on disk", saved()["before"] == {"colors": BEFORE}, saved())
n = len(writes); spin(1.0); check("steady colours cost nothing: no calls while nothing changes", len(writes) == n, len(writes) - n)
l.set({"colors": ["ff0000"] * 4}); spin(0.25); mid = kb(); spin(0.9); check("a new colour glides in", mid[0] not in ("ff0000", "2080ff") and kb() == ["ff0000"] * 4, [mid, kb()]); check("and is saved", saved()["look"]["colors"] == ["ff0000"] * 4)
l.set({"brightness": 50}); spin(1.0); check("brightness halves it", kb() == ["800000"] * 4, kb()); l.set({"brightness": 100})
for bad in ({"colors": ["ff0000"] * 3}, {"colors": ["zz0000"] * 4}, {"colors": "ff0000"}, {"effect": "explode"}, {"speed": 99}, {"speed": True}, {"brightness": 0}, {"brightness": "x"}, {}, {"colors": [None] * 4}, {"colors": ["FF0000"] * 4}): l.set(bad)
check("nonsense from the tab changes nothing", l.look == {"colors": ["ff0000"] * 4, "effect": "steady", "speed": 5, "brightness": 100}, l.look); spin(0.9)
l.poke(song="00ff40"); spin(1.0); check("a song: the keyboard takes its colour", kb() == ["00ff40"] * 4, kb()); l.poke(full=True); spin(1.2); check("memory nearly full beats the song: amber", kb()[0][4:] == "00" and int(kb()[0][:2], 16) > int(kb()[0][2:4], 16), kb())
t0 = time.monotonic(); l.flash(); spin(0.2); seen = set()
while time.monotonic() - t0 < 2.8: spin(0.05); seen.add(kb()[0])
check("a timer beats both: white flashes", {"ffffff", "000000"} <= seen, seen); spin(1.0); check("then amber again", kb()[0][4:] == "00" and kb()[0] != "000000", kb()); l.poke(full=False); spin(1.0); check("room again: the song", kb() == ["00ff40"] * 4, kb()); l.poke(song=None); spin(1.0); check("music stops: your colours", kb() == ["ff0000"] * 4, kb())
l.apply(True, NONE); l.poke(song="00ff40", full=True); l.flash(); spin(1.0); check("each reaction switched off: none of them happens", kb() == ["ff0000"] * 4, kb()); l.poke(song=None, full=False)
l.apply(True, dict(NONE, music=True)); l.poke(song="0000ff", full=True); spin(1.0); check("only the song on: the song, not amber", kb() == ["0000ff"] * 4, kb()); l.poke(song=None, full=False); spin(0.9)
check("the light's own switch is never written", not any(w[1] == "on" for w in writes))
open(f"{DEV}/on", "w").write("0\n"); l.look_again(); spin(0.4); check("the light key switched it off: the row says which key", "Fn+F4" in l.status()["text"] and not l.status()["problem"], l.status()); l.set({"effect": "rainbow"}); spin(1.0); n = len(writes); spin(2.5); check("and effects rest in the dark", len(writes) - n <= 3, len(writes) - n)
open(f"{DEV}/on", "w").write("1\n"); spin(2.6); check("the key again: they go on by themselves", "Fn+F4" not in l.status()["text"], l.status())
l.set({"effect": "rainbow"}); spin(0.8); n = len(writes); spin(2.0); rate = (len(writes) - n) / 2; check("an effect changes the lights about 12 times a second", 9 <= rate <= 13.5, rate)
slow[0] = 0.02; spin(1.0); n = len(writes); spin(3.0); rate = (len(writes) - n) / 3; check("slow firmware (20 ms a call): it backs off to 5% of the time", 1.5 <= rate <= 3.2, rate); slow[0] = 0.0; spin(1.5)
for i in range(200): l.poke(song=f"{i:02x}0000"); l.set({"speed": i % 10 + 1})
n = len(writes); spin(1.0); check("200 changes at once don't flood it", len(writes) - n <= 14, len(writes) - n); l.poke(song=None); l.set({"effect": "steady"}); spin(1.0)
open(f"{DEV}/colors", "w").write("000000 000000 000000 000000"); l.resumed(); spin(0.4); check("after sleep, when the firmware forgot: the colours are put back", kb() == ["ff0000"] * 4, kb())
shutil.move(DEV, DEV + "x"); l.set({"colors": ["00ff00"] * 4}); spin(0.5); check("the driver disappears: it says so, nothing breaks", l.status()["problem"]); shutil.move(DEV + "x", DEV); spin(5.4); check("and carries on when it's back", kb() == ["00ff00"] * 4 and not l.status()["problem"], [kb(), l.status()])
l2 = new(); l2.apply(True, ALL); spin(0.9); check("the service restarts: your look and the colours from before are kept", l2.look["colors"] == ["00ff00"] * 4 and l2.before["colors"] == BEFORE, [l2.look, l2.before]); l2.on = False; l2.poke(); 
spin(0.5); driver(); open(f"{DEV}/colors", "w").write("00ff00 00ff00 00ff00 00ff00"); save(lights.STATE_FILE, json.dumps({"look": l.look, "before": {"colors": BEFORE, "on": "0"}})); l = new(); l.apply(True, ALL); spin(0.9)
l.apply(False, ALL); spin(0.5); check("switched off: the colours from before come back", kb() == BEFORE.split(), kb()); check("and are forgotten then", saved()["before"] is None, saved()); n = len(writes); l.set({"effect": "wave"}); l.poke(song="ff00ff"); l.flash(); spin(0.6); check("off means off: no calls at all", len(writes) == n and l.thread is None)
check("a wave in one colour moves too", len({tuple(map(lights.text, lights.look("wave", ["ff0000"] * 4, k / 10, 5))) for k in range(40)}) > 20)
l.poke(song=None)
for _ in range(25): l.apply(True, ALL); l.apply(False, ALL)
l.apply(True, ALL); l.set({"effect": "steady"}); spin(1.2); check("switched off and on 25 times in a blink: it's on and right", kb() == ["00ff00"] * 4 and l.thread is not None, kb()); l.apply(False, ALL); spin(0.6); check("and off again gives the old colours", kb() == BEFORE.split(), kb())
save(lights.STATE_FILE, '{"look": {"colors": [1,2,3,4], "effect": "x"}, "before": {"colors": "nope"}}'); l = new(); check("a tampered file: only what makes sense", l.look == lights.DEFAULT and l.before is None, [l.look, l.before]); save(lights.STATE_FILE, "{oops"); check("a damaged one: the usual colours", new().look == lights.DEFAULT)
os.chmod(f"{DEV}/colors", 0o444); l.apply(True, ALL); spin(0.4); check("not allowed to write: it says so", "allowed" in l.status()["text"], l.status()); os.chmod(f"{DEV}/colors", 0o644); l.apply(False, ALL)
shutil.rmtree(W); print(f"lights: {sum(results)} of {len(results)} passed"); sys.exit(0 if all(results) else 1)
