#!/usr/bin/python3
"""Deskbond's settings file, the clipsync command made from it, old switches, and that other names than the ones
it was written with show up everywhere. Run: config_test.py"""
import datetime, json, os, re, subprocess, sys, tempfile, time, types
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); W = tempfile.mkdtemp(prefix="config-")
P = f"{W}/config.json"; os.environ.update(DESKBOND_CONFIG=P, HOME=W, XDG_STATE_HOME=f"{W}/state", EXTRAS_LIGHTS=f"{W}/none", GSETTINGS_BACKEND="memory")
sys.path[:0] = [f"{ROOT}/hub", f"{ROOT}/clipsync"]; sys.dont_write_bytecode = True
import config, start
results = []
def check(name, good, detail=""): results.append(bool(good)); print(f"{'pass' if good else 'FAIL'}  config: {name}" + (f"   [{detail}]" if not good else ""))
def put(v): open(P, "w").write(v if isinstance(v, str) else json.dumps(v))
sys.stderr = open(os.devnull, "w")
check("no file: the defaults, no ssh, no place", config.load() == config.DEFAULTS and config.ssh(config.load()) is None)
for bad in ("{not json", "[1]", "null", "", "\"x\""): put(bad); check(f"a broken file ({bad!r}): the defaults", config.load() == config.DEFAULTS)
put({"here": "Büro", "latitude": 91, "longitude": 5, "peer_side": "behind", "peer_fps": True, "ssh_host": "-oProxyCommand=x", "disabled": "all", "new": 1}); c = config.load()
check("one good line among bad ones: only that one is used", c == {**config.DEFAULTS, "here": "Büro"}, c)
for host in ("a b", "-v", "x\ny", 5, ["h"]): put({"ssh_host": host}); check(f"never an ssh option or a second word: {host!r}", config.load()["ssh_host"] == "")
put({"latitude": 0, "longitude": 0}); check("0, 0 is a place", config.load()["latitude"] == 0); put({"latitude": 5}); check("half a place is none", config.load()["latitude"] is None)
put({"ssh_host": "me@box", "peer_side": "top"}); c = config.load(); cmd = start.command(c)
check("clipsync leaves at the peer's side and arrives opposite", cmd[cmd.index("--drag-edge") + 1] == "top" and cmd[-1].endswith("--drag-edge bottom") and cmd[-2] == "me@box", cmd)
L = f"{W}/Deskflow.conf"
def side(there, here=(2, 1), columns="gridWidth=5\n", extra="", more=()):
    rows = [(here, "me"), (there, "you"), *more]
    names = "".join(f"screens\\{r * 5 + c + 1}\\name={n}\n" for (c, r), n in rows)
    open(L, "w").write(f"[core]\ncomputerName=me\n[internalConfig]\n{names}screens\\15\\name=\nscreens\\size=15\n[server]\n{columns}{extra}"); return config.layout_side(L)
check("the side comes from the arrangement", [side(p) for p in ((1, 1), (3, 1), (2, 0), (2, 2))] == ["left", "right", "top", "bottom"], [side(p) for p in ((1, 1), (3, 1), (2, 0), (2, 2))])
check("no grid width saved: 5", side((2, 0), columns="") == "top"); check("the end of one row isn't next to the start of the next", side((4, 0), here=(0, 1)) is None)
check("apart, three computers, another file, nonsense: it doesn't say", (side((4, 1)), side((1, 1), more=[((3, 1), "third")]), side((1, 1), extra="externalConfig=true\n"), side((1, 1), columns="gridWidth=0\n"), config.layout_side(f"{W}/nothing")) == (None,) * 5)
put({}); r = subprocess.run([sys.executable, "-I", f"{ROOT}/clipsync/start.py"], env=os.environ, capture_output=True, text=True); check("clipsync without a host says so", r.returncode and "ssh_host" in r.stderr, r)
r = subprocess.run([sys.executable, "-I", f"{ROOT}/hub/config.py", "peer"], env=os.environ, capture_output=True, text=True); check("scripts can ask for a setting", r.stdout == "Other laptop\n", r)

put({"here": 'Kim\'s "big" one', "peer": "Zoë {x}", "ssh_host": "box"})
sys.argv = ["extras.py"]; path = f"{ROOT}/hub/extras.py"; x = types.ModuleType("extras"); x.__file__ = path; exec(compile(open(path).read(), path, "exec"), x.__dict__)
text = json.dumps(x.build_catalog(), ensure_ascii=False)
check("the names reach Deskbond's window, quotes and all", x.build_catalog()["machines"] == {"here": 'Kim\'s "big" one', "peer": "Zoë {x}"} and "Zoë {x} Screen" in text)
check("no name left to fill in, none of the old ones", not re.search(r"\{here\}|\{peer\}|OMEN|Latitude", text))
keys = [r["key"] for s in x.build_catalog()["sections"] for r in s["rows"]]; check("no lights driver: no lights switches or button", not [k for k in keys if "lights" in k] and "open-lights" not in text)
os.mkdir(f"{W}/none"); keys = [r["key"] for s in x.build_catalog()["sections"] for r in s["rows"]]; check("with the driver they are there", {"lights", "island_tab_lights"} <= set(keys))
old = {"captions": {"omen": True, "latitude": False}, "latitude_screen": False, "drag": False}
check("old switches are understood", x.convert_old(old) == {"captions": {"here": True, "peer": False}, "peer_screen": False, "drag": False}, x.convert_old(old))
new = x.convert_old(old); check("converting twice changes nothing", x.convert_old(new) == new); mixed = {"captions": {"omen": True, "here": False}, "latitude_screen": True, "peer_screen": False}
check("a newer choice beats the old one", x.convert_old(mixed) == {"captions": {"here": False}, "peer_screen": False}, x.convert_old(mixed)); check("nonsense passes through", x.convert_old({"captions": 5}) == {"captions": 5})

d = x.config and __import__("desktop"); day = datetime.date(2026, 6, 21)
check("no place: 06:00 and 18:00", d.sun_times(day) == (360, 1080) and not d.placed())
def sun(lat, lon, tz, day=day): os.environ["TZ"] = tz; time.tzset(); d.CFG.update(latitude=lat, longitude=lon); return d.sun_times(day)
near = lambda got, want: all(abs(g - w) < 4 for g, w in zip(got, want))
s = sun(51.4779, -0.0015, "Europe/London"); check("Greenwich in June, summer time counted (04:43, 21:21)", near(s, (283, 1281)), s)
s = sun(51.4779, -0.0015, "Europe/London", datetime.date(2026, 12, 21)); check("Greenwich in December (08:04, 15:53)", near(s, (484, 953)), s)
s = sun(-33.8688, 151.2093, "Australia/Sydney"); check("south of the equator (07:00, 16:54)", near(s, (420, 1014)), s)
for lat in (90, -90, 78): s = sun(lat, 15.0, "Europe/Oslo"); xml = d.slideshow("/a", "/b", day); check(f"midnight sun or none at {lat}: still a day of 24 h", abs(sum(float(n) for n in re.findall(r"<duration>([\d.]+)", xml)) - 86400) < 1, (s, xml))
print(f"config: {sum(results)} of {len(results)} passed", file=sys.stdout); sys.exit(0 if all(results) else 1)
