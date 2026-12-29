#!/usr/bin/python3
"""The 165 Hz switch when GNOME Shell restarts (desktop.py), with a made-up screen. Run: look_test.py"""
import os, sys, tempfile, time, types
HERE = os.path.dirname(os.path.abspath(__file__)); os.environ["XDG_STATE_HOME"] = tempfile.mkdtemp()
os.environ["DESKBOND_CONFIG"] = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json"); os.environ["TZ"] = "Etc/GMT-5"
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "hub")); sys.dont_write_bytecode = True
import desktop
from gi.repository import GLib
results = []
def check(name, good, detail=""): results.append(bool(good)); print(f"{'pass' if good else 'FAIL'}  look: {name}" + (f"   [{detail}]" if not good else ""))
def spin(s): loop = GLib.MainLoop(); GLib.timeout_add(int(s * 1000), loop.quit); loop.run()
now = {"rate": 60.0, "battery": False}; applied = []
def state():
    modes = [{"id": f"m{r:.0f}", "w": 1920, "h": 1080, "rate": r, "current": r == now["rate"], "interlaced": False} for r in (165.0, 60.0)]
    return {"serial": 1, "monitors": {"eDP-1": {"builtin": True, "underscan": False, "modes": modes}}, "logical": [(0, 0, 1.0, 0, True, [("eDP-1", "", "", "")], {})], "props": {}}
fake = types.SimpleNamespace(session=None, system=None, log=lambda m: None, changed=lambda: None, owned=desktop.OwnedSettings(print, lambda p, t: (os.makedirs(os.path.dirname(p), exist_ok=True), open(p, "w").write(t)) and True))
s = desktop.SmoothScreen(fake); s.read_state = state; s.battery = lambda: now["battery"]
def set_mode(_st, _c, mode, retried=False): applied.append(mode); now["rate"] = float(mode[1:])
s.set_mode = set_mode
s.on_mutter_started(None, "", ":1.5"); s.apply(True); spin(0.2); check("switched on: 165 Hz at once", now["rate"] == 165 and applied == ["m165"], applied)
now["rate"] = 60.0; s.on_monitors(); s.on_mutter_started(None, "", ":1.99"); spin(3.4)
check("GNOME restarts at 60 Hz: back to 165, not taken for your choice", now["rate"] == 165 and "Paused" not in s.status["text"], s.status)
s.grace_until = 0; now["rate"] = 60.0; s.on_monitors(); spin(1.0); check("but a rate you pick in Settings is still respected", now["rate"] == 60 and "Paused" in s.status["text"], s.status)
now["battery"] = True; s.later(0, "power"); spin(0.2); now["battery"] = False; s.later(0, "power"); spin(0.2); check("until the next plug or unplug", now["rate"] == 165 and "Paused" not in s.status["text"], s.status)
print(f"look: {sum(results)} of {len(results)} passed"); sys.exit(0 if all(results) else 1)
