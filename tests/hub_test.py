#!/usr/bin/python3
"""The hub half alone, with made-up /proc and /sys: readings, the memory warning, and that a part
that is off does no work. Needs no desktop. Run: hub_test.py"""
import json, os, shutil, socket, subprocess, sys, tempfile, time, types
W = tempfile.mkdtemp(prefix="island-hub-"); HERE = os.path.dirname(os.path.abspath(__file__))
os.environ.update(EXTRAS_PROC=f"{W}/proc", EXTRAS_SYS=f"{W}/sys", XDG_RUNTIME_DIR=f"{W}/run", XDG_STATE_HOME=f"{W}/state", HOME=f"{W}/home", EXTRAS_MEMORY_EVERY="1",
                  EXTRAS_ALARM='["true"]', DBUS_SESSION_BUS_ADDRESS="unix:path=/nonexistent", DBUS_SYSTEM_BUS_ADDRESS="unix:path=/nonexistent", PATH=f"{W}/bin:" + os.environ["PATH"])
os.environ.pop("DISPLAY", None)
for d in ("proc/pressure", "proc/net", "run", "state", "home", "bin", "sys"): os.makedirs(f"{W}/{d}")
os.environ["DESKBOND_CONFIG"] = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json"); os.environ["TZ"] = "Etc/GMT-5"
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "hub")); sys.dont_write_bytecode = True
import gi; gi.require_version("Gtk", "3.0")
from gi.repository import GLib
import island, desktop, lights
sys.argv = ["extras.py"]
src = open(f"{sys.path[0]}/extras.py").read(); extras = types.ModuleType("extras"); extras.__file__ = f"{sys.path[0]}/extras.py"; exec(compile(src, "extras.py", "exec"), extras.__dict__)
results = []
def check(name, good, detail=""): results.append(bool(good)); print(f"{'pass' if good else 'FAIL'}  hub: {name}" + (f"   [{detail}]" if not good else ""))
def put(path, text):
    os.makedirs(os.path.dirname(f"{W}/{path}"), exist_ok=True); open(f"{W}/{path}", "w").write(str(text))
def meminfo(free_gb, total=15.3): put("proc/meminfo", f"MemTotal: {int(total * 1048576)} kB\nMemAvailable: {int(free_gb * 1048576)} kB\nSwapTotal: 1000000 kB\nSwapFree: 400000 kB\n")
def pressure(v): put("proc/pressure/memory", f"some avg10={v} avg60=0 avg300=0 total=1\nfull avg10=0.00 avg60=0 avg300=0 total=1\n")
def spin(seconds):
    loop = GLib.MainLoop(); GLib.timeout_add(int(seconds * 1000), loop.quit); loop.run()

base = f"sys/fs/cgroup/user.slice/user-{os.getuid()}.slice/user@{os.getuid()}.service"
def app(path, anon, swap=0): put(f"{base}/{path}/memory.stat", f"anon {anon}\nfile 999999999\nshmem 0\n"); put(f"{base}/{path}/memory.swap.current", swap)
M = 1024 ** 2
app("app.slice/app-gnome-google\\x2dchrome-8390.scope", 2000 * M, 500 * M); app("app.slice/app-gnome-google\\x2dchrome-99.scope", 700 * M); app("app.slice/app-gnome-code-12.scope", 900 * M)
app("app.slice/app-org.gnome.Terminal.slice/vte-spawn-1.scope", 100 * M); app("app.slice/app-org.gnome.Terminal.slice/gnome-terminal-server.service", 50 * M); app("session.slice/org.gnome.Shell@x11.service", 400 * M); app("app.slice/tiny.service", 2 * M); app("app.slice/run-u12.service", 60 * M)
apps = dict(island.apps_by_memory(9)); names = list(apps)
check("an app's windows are added up, with what was swapped out", apps[names[0]] == 3200 * M and "hrome" in names[0], apps)
check("terminal tabs count as one app", apps.get("Terminal") == 150 * M, apps); check("GNOME has a readable name", apps.get("GNOME desktop") == 400 * M, names); check("tiny ones are left out", len(apps) == 5, names)
put("proc/stat", "cpu 100 0 100 800 0 0 0 0 0 0\ncpu0 1\n"); a = island.cpu_times(); put("proc/stat", "cpu 150 0 150 900 0 0 0 0 0 0\ncpu0 1\n"); b = island.cpu_times(); check("processor use comes out right", 100 * (1 - (b[1] - a[1]) / (b[0] - a[0])) == 50)
check("no sensors at all: no reading, no crash", island.sensors() == (None, []) and island.battery() is None and island.graphics() is None)
put("sys/class/hwmon/hwmon0/name", "coretemp"); put("sys/class/hwmon/hwmon0/temp1_input", "63000"); put("sys/class/hwmon/hwmon1/name", "hp"); put("sys/class/hwmon/hwmon1/fan1_input", "2000"); check("temperature and fans", island.sensors() == (63.0, [2000]), island.sensors())
put("sys/class/power_supply/BAT1/capacity", "71"); put("sys/class/power_supply/BAT1/status", "Discharging"); put("sys/class/power_supply/BAT1/current_now", "2000000"); put("sys/class/power_supply/BAT1/voltage_now", "15000000"); check("battery, with its watts", island.battery() == {"percent": 71, "state": "Discharging", "watts": 30.0}, island.battery())
gpu = "sys/bus/pci/devices/0000:01:00.0"; put(f"{gpu}/vendor", "0x10de"); put(f"{gpu}/class", "0x030000"); put(f"{gpu}/power/runtime_status", "suspended"); put("bin/nvidia-smi", f"#!/bin/sh\ntouch {W}/woken\necho '7, 1024, 8188, 47'\n"); os.chmod(f"{W}/bin/nvidia-smi", 0o755)
check("graphics card asleep: it says so, and isn't woken", island.graphics() == {"asleep": True} and not os.path.exists(f"{W}/woken")); put(f"{gpu}/power/runtime_status", "active"); g = island.graphics(); check("graphics card awake", g["use"] == 7 and g["temp"] == 47 and g["used"] == 1024 * M, g)
put("bin/nvidia-smi", "#!/bin/sh\necho 'No devices were found'\n"); check("nvidia-smi without an answer: no reading", island.graphics() is None)
put("proc/net/tcp", "  sl  local_address rem_address   st\n   0: BA12A8C0:60E0 7E12A8C0:CEEC 01 0\n"); check("Deskflow's connection is seen", island.deskflow_connected()); put("proc/net/tcp", "  sl\n   0: 00000000:60E0 00000000:0000 0A 0\n"); check("only listening isn't connected", not island.deskflow_connected())

class Hub:
    switches, closing = {}, False
    def __init__(self):
        self.desktop = types.SimpleNamespace(session=None, system=None, log=print, changed=lambda: None); self.link = types.SimpleNamespace(connected=False)
        self.history = types.SimpleNamespace(on=True, items=[]); self.results = {}; self.did = []; self.lights_mod = lights; self.lights = types.SimpleNamespace(poke=lambda **k: self.did.append(k), flash=lambda: self.did.append("flash"), report=dict, set=self.did.append)
    def is_on(self, k, m=None): return self.switches.get(k, k not in ("island", "captions", "lights"))
    def captions_status(self, m): return {"text": "Off"}
    def clip_preview(self, t): return t
    def toggle_captions(self, m): self.did.append(m)
    def run_action(self, k): self.did.append(k)
hub = Hub(); logs = []; isl = island.Island(hub, logs.append, extras.Pipe); got = []
def apply(**kw): hub.switches.update(kw); isl.apply(hub.is_on)
def busy(): return [n for n in ("memory_timer", "timer_source", "tab_timer", "progress_monitor", "server", "client") if getattr(isl, n) is not None]
meminfo(6); pressure("0.00"); apply(); check("the master off: no socket, no timers, nothing", busy() == [] and not os.path.exists(island.SOCKET_PATH), busy())
apply(island=True); check("the master on: only the socket and the memory check run", busy() == ["memory_timer", "server"], busy()); check("only you can use the socket", oct(os.stat(island.SOCKET_PATH).st_mode)[-3:] == "600")
s = socket.socket(socket.AF_UNIX); s.connect(island.SOCKET_PATH); s.setblocking(False)
def talk(m=None, wait=0.15):
    if m is not None: s.sendall((m if isinstance(m, bytes) else json.dumps(m).encode() + b"\n"))
    spin(wait); out = b""
    try:
        while True:
            d = s.recv(1 << 20)
            if not d: break
            out += d
    except BlockingIOError: pass
    return [json.loads(l) for l in out.splitlines()]
first = talk(); check("the add-on is told the timer and the memory state on connecting", {m["t"] for m in first} == {"timer", "memory"}, first)
meminfo(0.9); m = [x for x in talk(wait=2.2) if x["t"] == "memory"]; check("under 1 GB free: the warning, naming the biggest app", m and m[-1]["full"] and "hrome" in m[-1]["app"], m)
meminfo(1.3); check("a little room doesn't clear it (no flickering)", not [x for x in talk(wait=2.2) if x["t"] == "memory"]); meminfo(2.5); m = [x for x in talk(wait=2.2) if x["t"] == "memory"]; check("clear room does", m and m[-1]["full"] is False, m)
pressure("31.50"); m = [x for x in talk(wait=2.2) if x["t"] == "memory"]; check("apps waiting for memory: the warning too", m and m[-1]["full"], m); pressure("12.00"); check("it stays while they still wait", not [x for x in talk(wait=2.2) if x["t"] == "memory"])
apply(island_memory=False); check("memory warning switched off: cleared, and nothing is checked any more", isl.memory_timer is None and talk()[-1]["full"] is False); apply(island_memory=True); pressure("0.00")
check("no tab open: no health readings", isl.tab_timer is None and not [x for x in talk(wait=0.3) if x["t"] == "health"]); h = [x for x in talk({"do": "tab", "tab": "health"}, 0.8) if x["t"] == "health"]; check("Health open: readings come", h and h[0]["temp"] == 63.0 and h[0]["apps"], h); talk({"do": "tab", "tab": None}); check("closed: they stop", isl.tab_timer is None)
apply(island_tab_health=False); check("Health switched off: asking for it gets nothing", not [x for x in talk({"do": "tab", "tab": "health"}, 0.5) if x["t"] == "health"] and isl.tab_timer is None); apply(island_tab_health=True)
hub.history.items = [types.SimpleNamespace(key="k1", kind="text", text="private words", when=1)]; check("copies aren't sent unless the Clipboard tab is open", "private words" not in json.dumps(talk({"do": "tab", "tab": "timer"})) and isl.history_changed() is None and "private words" not in json.dumps(talk())); check("open, they are", "private words" in json.dumps(talk({"do": "tab", "tab": "clipboard"})))
apply(island_tab_clipboard=False); check("Clipboard switched off while open: no more", isl.tab is None and isl.history_changed() is None and not talk()); apply(island_tab_clipboard=True)
apply(island_tab_notes=False); talk({"do": "notes", "text": "x"}); check("Notes switched off: nothing is written", not os.path.exists(island.NOTES_FILE)); apply(island_tab_notes=True)
talk({"do": "captions", "machine": "here"}); talk({"do": "unstick"}); hub.did[:] = [d for d in hub.did if not isinstance(d, dict)]; check("the Laptops buttons do nothing unless that tab is open", hub.did == [], hub.did); talk({"do": "tab", "tab": "laptops"}); talk({"do": "captions", "machine": "fridge"}); talk({"do": "captions", "machine": "peer"}); talk({"do": "unstick"}); check("open, they work, for the two laptops only", hub.did == ["peer", "unstick-keys"], hub.did)
for bad in (b"not json\n", b"[1,2]\n", b'{"do":"rm -rf"}\n', b'{"do":"timer","kind":"countdown","seconds":"x"}\n', b'{"do":"timer","kind":"countdown","seconds":-5}\n', b'{"do":"timer","kind":"countdown","seconds":9999999}\n', b'{"do":"tab","tab":"shelf"}\n', b'{"do":"tab","tab":"shelf","rect":[0,0,9e9,1]}\n', b'{"do":"notes"}\n', b'{"do":"clip"}\n', b"\xff\xfe\n"): talk(bad, 0.03)
check("nonsense on the socket changes nothing and it keeps working", isl.timer is None and isl.client is not None and talk({"do": "timer", "kind": "countdown", "seconds": 60})[-1]["timer"]["total"] == 60)
apply(island=False); check("the master off: timer stopped, socket gone, nothing left running", isl.timer is None and busy() == [] and not os.path.exists(island.SOCKET_PATH), busy())
check("no copy or note text in the log", "private" not in " ".join(map(str, logs)), logs)
put("state/deskbond/island.json", '{"shelf": ["/a", 5, "relative", null], "timer": {"kind": "bomb"}}'); st = isl.load_state(); check("a tampered state file: only what makes sense is used", st == {"shelf": ["/a"], "timer": None}, st); put("state/deskbond/island.json", "{oops"); check("a damaged one: start empty", isl.load_state() == {"shelf": [], "timer": None})
shutil.rmtree(W); print(f"hub: {sum(results)} of {len(results)} passed"); sys.exit(0 if all(results) else 1)
