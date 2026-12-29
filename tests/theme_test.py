#!/usr/bin/python3
"""The Extras window's colours and icons, as the hub gives them (extras.py, lights.py). Run: theme_test.py"""
import json, os, sys, tempfile, types
HERE = os.path.dirname(os.path.abspath(__file__)); W = tempfile.mkdtemp(prefix="theme-")
os.environ.update(XDG_STATE_HOME=f"{W}/state", EXTRAS_LIGHTS=f"{W}/dev", XDG_RUNTIME_DIR=f"{W}/run", HOME=f"{W}/home")
os.environ.pop("DISPLAY", None); os.mkdir(f"{W}/dev")
HUB = os.path.join(os.path.dirname(HERE), "hub")
os.environ["DESKBOND_CONFIG"] = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json"); os.environ["TZ"] = "Etc/GMT-5"
sys.path.insert(0, HUB); sys.dont_write_bytecode = True
import gi; gi.require_version("Gtk", "3.0")
import lights
sys.argv = ["extras.py"]
extras = types.ModuleType("extras"); extras.__file__ = f"{HUB}/extras.py"
exec(compile(open(f"{HUB}/extras.py").read(), "extras.py", "exec"), extras.__dict__)
results = []
def check(name, good, detail=""): results.append(bool(good)); print(f"{'pass' if good else 'FAIL'}  theme: {name}" + (f"   [{detail}]" if not good else ""))

da = extras.desktop_accent
cases = {"Yaru-magenta-dark": "b34cb3", "Yaru-magenta": "b34cb3", "Yaru-dark": "e95420", "Yaru": "e95420", "Yaru-blue-dark": "0073e5",
         "Yaru-prussiangreen": "308280", "Adwaita": None, "Adwaita-dark": None, "Yaru-unknown": None, "": None, "Yaru-dark-dark": "e95420"}
got = {k: da(k) for k in cases}
check("the desktop's accent from the Yaru theme name, and none for other themes", got == cases, got)

cat = extras.build_catalog()
missing = [x.get("title") or x.get("key") for x in cat["sections"] + cat["actions"] if not x.get("icon_svg", "").lstrip().startswith("<")]
check("every feature and quick fix has its icon", not missing, missing)
check("the pill icon is our own drawing", next(s for s in cat["sections"] if s["title"] == "Island")["icon_svg"] == extras.PILL_SVG)
check("an unknown or sneaky icon name gives nothing", extras.icon_svg("no-such-icon-anywhere") == "" and extras.icon_svg("../../etc/passwd") == "" and extras.icon_svg("") == "")
size = len(json.dumps(cat, indent=2, ensure_ascii=False).encode())
check("the catalog stays well under the window's 256 KB limit", size < 128 * 1024, size)
bad = [s["title"] for s in cat["sections"] if "master" in s and s["master"] not in [r["key"] for r in s["rows"]]]
check("each master names a row of its own section", not bad, bad)
parts = [r for s in cat["sections"] if s["title"] == "Island" for r in s["rows"] if r["key"] != "island"]
check("every Island part has a short name and a group", all(r.get("short") and r.get("group") in ("In the pill", "Tabs") for r in parts) and len(parts) == 16, [r["key"] for r in parts if not r.get("short")])
check("the short names are the labels without Pill:/Tab:", all(r["label"].split(": ", 1)[1].lower() == r["short"].lower() for r in parts))
check("the tray menu keeps the full labels", all(r["label"].startswith(("Pill: ", "Tab: ")) for r in parts))
check("the switches' defaults didn't change", extras.defaults_of(cat) == extras.DEFAULTS)

l = lights.Lights(lambda m: None, lambda p, t: None, lambda: None)
def acc(on=True, lit=True, problem="", colors=None):
    l.on, l.lit, l.problem = on, lit, problem
    if colors: l.look = {**l.look, "colors": colors}
    return l.accent()
check("lights on and lit: your four colours, in the firmware's order", acc(colors=["6030ff", "ff0000", "00ff00", "0000ff"]) == ["6030ff", "ff0000", "00ff00", "0000ff"], acc())
check("lights switched off: none (the window uses the desktop's colour)", acc(on=False) is None)
check("not switched on yet: none", acc(on=None) is None)
check("the light key turned it dark: none", acc(lit=False) is None)
check("the driver missing: none", acc(problem="missing") is None)
check("a zone left black borrows the brightest", acc(colors=["000000", "ff0000", "101010", "202020"]) == ["ff0000"] * 4, acc())
check("all black: none", acc(colors=["000000"] * 4) is None)
dim = acc(colors=["200a40", "6030ff", "6030ff", "6030ff"])[0]
check("a dim colour is lifted so it shows, keeping its hue", max(lights.rgb(dim)) >= 150 and dim != "200a40" and lights.rgb(dim)[2] > lights.rgb(dim)[0], dim)
check("white stays white", acc(colors=["ffffff"] * 4) == ["ffffff"] * 4)
check("the song's colour is not used: only your own", (l.poke(song="00ff00") or acc(colors=["6030ff"] * 4)) == ["6030ff"] * 4)
print(f"theme: {sum(results)} of {len(results)} passed"); sys.exit(0 if all(results) else 1)
