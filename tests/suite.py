#!/usr/bin/python3
"""Edge-case tests for the Island, each suite on a hidden desktop of its own:
  suite.py switches|pill|panel|data|look|clicks|lights      (run them side by side; results go to stdout)"""
import json, os, signal, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
SUITE = sys.argv[1]
N = {"switches": 94, "pill": 95, "panel": 96, "data": 97, "look": 98, "clicks": 99, "lights": 92, "mac": 90, "lightswin": 89, "widgets": 87, "phone": 86, "effects": 85, "startup": 84}[SUITE]
base = dict(PATH=os.environ["PATH"], HOME=os.path.expanduser("~"), DESK_DISPLAY=str(N))
if SUITE in ("mac", "widgets", "phone", "effects", "startup"):  # dconf (in the test home, on the private bus), as on the real laptop: with the keyfile store,
    base["DESK_BACKEND"] = "dconf"  # GNOME and the hub writing at once can undo each other's settings
out = subprocess.run([f"{HERE}/desk.sh", "start"], env=base, capture_output=True, text=True)
if out.returncode: sys.exit(out.stdout + out.stderr)
envtext = subprocess.run(["bash", "-c", f"source <({HERE}/desk.sh env); env -0"], env=base, capture_output=True, text=True).stdout
os.environ.clear(); os.environ.update(dict(kv.split("=", 1) for kv in envtext.split("\0") if "=" in kv))
from gi.repository import Gio, GLib
D, HOME, RUN = os.environ["DESK"], os.environ["HOME"], os.environ["XDG_RUNTIME_DIR"]
CONF = f"{HOME}/.var/app/org.deskflow.deskflow/config/Deskflow"; SW = f"{CONF}/extras.json"; STATE = f"{HOME}/.local/state/deskbond"
results = []


def check(name, good, detail=""):
    results.append(bool(good)); print(f"{'pass' if good else 'FAIL'}  {SUITE}: {name}" + (f"   [{detail}]" if not good else ""), flush=True)


def sh(*cmd, **kw): return subprocess.run([str(c) for c in cmd], capture_output=True, text=True, **kw).stdout.strip()


_bus = None
def bus():
    global _bus
    if _bus is None: _bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    return _bus


def ev(js):
    ok, text = bus().call_sync("org.gnome.Shell", "/org/gnome/Shell", "org.gnome.Shell", "Eval", GLib.Variant("(s)", (f"JSON.stringify({js})",)), None, 0, 8000, None).unpack()
    if not ok: raise RuntimeError(f"{js}: {text}")
    v = json.loads(text) if text else None
    return json.loads(v) if isinstance(v, str) else v


EXT = 'Main.extensionManager.lookup("island@deskbond")'
I = f"{EXT}.stateObj._island"
def isl(js): return ev(js.replace("$", I))
def until(f, seconds=5.0):
    end = time.time() + seconds
    while time.time() < end:
        try:
            if f(): return True
        except (RuntimeError, GLib.Error): pass
        time.sleep(0.05)
    return False


def switch(**kw):
    try: d = json.load(open(SW))
    except (OSError, ValueError): d = {"version": 1}
    d.update(kw); os.makedirs(CONF, exist_ok=True)
    with open(SW + ".new", "w") as f: json.dump(d, f)
    os.replace(SW + ".new", SW)


def hub(what): subprocess.run([f"{HERE}/hub.sh", what])
def hub_up(): return until(lambda: isl("$.hub.connected"), 8)
def xdo(*a): subprocess.run(["xdotool", *[str(x) for x in a]], capture_output=True)
def move(x, y): xdo("mousemove", x, y)
ours = []  # where we clicked the open island
def click(x, y, times=1):
    if is_open():
        px, py, pw, ph = isl("[...$.panel.actor.get_position(), $.panel.actor.width, $.panel.actor.height]")
        if px <= x < px + pw and py <= y < py + ph: ours.append((x, y))
    move(x, y); time.sleep(0.08); xdo("click", "--repeat", times, "--delay", 70, 1)
def behind(): return [tuple(map(int, l.split()[1:])) for l in open(f"{D}/behind.log") if l.startswith("PRESS")]
def behind_maximized(): return ev("global.get_window_actors().map(a=>a.meta_window).filter(w=>w.title==='behind').map(w=>w.get_maximized())") == [3]
def center(js):
    return isl(f"(a=>{{const [x,y]=a.get_transformed_position(),[w,h]=a.get_transformed_size();return [Math.round(x+w/2),Math.round(y+h/2)]}})({js})")
def pill_xy(): return center("$.pill.actor")
def away(): move(300, 600)
def is_open(): return isl("$?.panel?.open ?? false".replace("$?", f"{EXT}?.stateObj?._island"))  # false with the Island off
def open_panel(tab=None):
    if not is_open():
        away(); time.sleep(0.15); move(*pill_xy()); until(is_open, 3)
    if tab: isl(f"$.panel.show('{tab}')"); time.sleep(0.25)
def close_panel(): away(); until(lambda: not is_open(), 3); time.sleep(0.2)
procs = []
def spawn(*cmd, log=None):
    p = subprocess.Popen([str(c) for c in cmd], stdout=open(log, "w") if log else subprocess.DEVNULL, stderr=subprocess.STDOUT); procs.append(p); return p
def player(name):
    p = spawn("/usr/bin/python3", "-I", "-u", f"{HERE}/fake_player.py", name, log=f"{D}/player-{name}.log"); until(lambda: name in sh("gdbus", "call", "--session", "-d", "org.freedesktop.DBus", "-o", "/org/freedesktop/DBus", "-m", "org.freedesktop.DBus.ListNames")); return p
def pset(name, **kw): bus().call_sync(f"org.mpris.MediaPlayer2.{name}", "/org/mpris/MediaPlayer2", "org.test.Player", "Set", GLib.Variant("(s)", (json.dumps(kw),)), None, 0, 3000, None)
def asked(name): return open(f"{D}/player-{name}.log").read()
def battery(percent, state, on): subprocess.run(["gdbus", "call", "--system", "-d", "org.test.Fakes", "-o", "/org/test/Fakes", "-m", "org.test.Fakes.Battery", str(percent), str(state), str(on).lower()], capture_output=True)
def osd(icon, level=None, top=None):
    d = {"icon": GLib.Variant("s", icon)}
    if level is not None: d["level"] = GLib.Variant("d", level)
    if top: d["max-level"] = GLib.Variant("d", top)
    bus().call_sync("org.gnome.Shell", "/org/gnome/Shell", "org.gnome.Shell", "ShowOSD", GLib.Variant("(a{sv})", (d,)), None, 0, 3000, None)
def gnome_osd(): return ev("Main.osdWindowManager._osdWindows.some(w=>w.visible)")
def animate(): ev("(imports.gi.St.Settings.get().uninhibit_animations(),1)")  # GNOME inhibits them without a graphics card
def restart_shell():
    subprocess.run([f"{HERE}/restart_shell.sh"]); animate(); return until(lambda: ev(f"{EXT}.state") == 1, 15)
def text_window(title="typing here", x=900, y=650):
    p = spawn("/usr/bin/python3", "-I", "-u", f"{HERE}/textwin.py", title, x, y, log=f"{D}/{title.replace(' ', '-')}.log"); time.sleep(1.2); click(x + 100, y + 80); time.sleep(0.3); return p
def typed(title="typing here"): return open(f"{D}/{title.replace(' ', '-')}.log").read()
def errors():
    bad = []
    for name in ("shell.log", "hub.log"):
        for line in open(f"{D}/{name}", errors="replace"):
            if any(w in line for w in ("JS ERROR", "Traceback", "Clutter-CRITICAL", "St-CRITICAL", "GLib-CRITICAL", "Gjs-CRITICAL", "GObject-CRITICAL", "already disposed", "bad message", "request (")) and not (SUITE == "look" and "no handler with id" in line) \
                    and not (SUITE == "mac" and ("Error updating Touch" in line or "touchegg/touchegg.conf" in line) and not os.path.exists("/usr/share/touchegg/touchegg.conf")): bad.append(line.strip()[:200])
    return bad


KNOWN = []
WORDS = ("JS ERROR", "Traceback", "Clutter-CRITICAL", "St-CRITICAL", "GLib-CRITICAL", "Gjs-CRITICAL", "GObject-CRITICAL",
         "already disposed", "bad message", "request (")
def errors_noting_known():
    """As errors(), but two kinds that aren't ours are noted, not counted: Ubuntu Dock's warning about styling its old
    widget while GNOME restarts it (as in the colours suite), and rounded corners' own errors (its stack trace names it;
    the same "win is null" is in the laptop's journal from before the window effects)."""
    bad, lines = [], []
    for name in ("shell.log", "hub.log"):
        lines += [l.rstrip("\n") for l in open(f"{D}/{name}", errors="replace")]
    skip = 0
    for n, line in enumerate(lines):
        if not any(w in line for w in WORDS):
            continue
        if "DashToDock" in line and "st_widget_get_theme_node" in line:
            KNOWN.append("Ubuntu Dock rebuilding"); skip = 2; continue
        if skip and ("invalid (NULL) pointer instance" in line or "g_signal_connect_object" in line):
            skip -= 1; continue
        if any("rounded-window-corners@fxgn" in l for l in lines[n + 1:n + 8]):
            KNOWN.append("rounded corners' own"); continue
        bad.append(line.strip()[:200])
    if KNOWN: print(f"      (noted, not counted: {', '.join(f'{k} {KNOWN.count(k)}x' for k in dict.fromkeys(KNOWN))})")
    return bad

def setup():
    animate();     switch(island=False); hub("start"); until(lambda: ev(EXT + " ? 1 : 0")); time.sleep(1)
    until(lambda: sh("xdotool", "search", "--name", "^Desktop Icons"), 20); time.sleep(0.5)  # it takes the keyboard when it appears
    spawn("/usr/bin/python3", "-I", "-u", f"{HERE}/textwin.py", "behind", 200, 200, log=f"{D}/behind.log"); time.sleep(1.2); ev("(global.get_window_actors().map(a=>a.meta_window).find(w=>w.title==='behind').maximize(3),1)"); until(behind_maximized, 3); time.sleep(0.3)
def finish():
    through = [p for p in behind() if any(abs(p[0] - x) < 3 and abs(p[1] - y) < 3 for x, y in ours)] if os.path.exists(f"{D}/behind.log") else []
    check(f"none of {len(ours)} clicks on the island reached the window behind it", not through, through[:5])
    e = errors(); check("no errors in the logs", not e, " | ".join(e[:4]))
    for p in procs:
        try: p.kill()
        except OSError: pass
    subprocess.run([f"{HERE}/desk.sh", "stop"], env=base)
    print(f"{SUITE}: {sum(results)} of {len(results)} passed"); sys.exit(0 if all(results) else 1)


exec(compile(open(sys.argv[2] if len(sys.argv) > 2 else f"{HERE}/suite_{SUITE}.py").read(), f"suite_{SUITE}.py", "exec"))
try:
    run()
except Exception as e:  # noqa: BLE001
    import traceback; traceback.print_exc(); check(f"suite ran to the end ({type(e).__name__}: {e})", False)
finish()
