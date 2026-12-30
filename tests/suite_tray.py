#!/usr/bin/python3
"""The tray menu of the patched Deskflow (dev build) on a hidden desktop, as Deskflow exports it and as GNOME
shows it. Qt numbers tray items with 16-bit ids that wrap, so the menu must not be rebuilt for status updates
(it was, the ids wrapped and GNOME mixed up labels and ticks): ticks move in place, real changes rebuild.
Run: suite_tray.py            the dev build
     suite_tray.py control    an old build in $DESKFLOW_SRC: expects the rebuilds (proves the churn reaches it)"""
import json, os, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
CONTROL = sys.argv[1:] == ["control"]
base = dict(PATH=os.environ["PATH"], HOME=os.path.expanduser("~"), DESK_DISPLAY="91")
if os.environ.get("DESKFLOW_SRC"): base["DESKFLOW_SRC"] = os.environ["DESKFLOW_SRC"]
out = subprocess.run([f"{HERE}/desk.sh", "start"], env=base, capture_output=True, text=True)
if out.returncode: sys.exit(out.stdout + out.stderr)
envtext = subprocess.run(["bash", "-c", f"source <({HERE}/desk.sh env); env -0"], env=base, capture_output=True, text=True).stdout
os.environ.clear(); os.environ.update(dict(kv.split("=", 1) for kv in envtext.split("\0") if "=" in kv))
os.environ["HOME_REAL"] = base["HOME"]
if "DESKFLOW_SRC" in base: os.environ["DESKFLOW_SRC"] = base["DESKFLOW_SRC"]
from gi.repository import Gio, GLib
D, HOME, RUN = os.environ["DESK"], os.environ["HOME"], os.environ["XDG_RUNTIME_DIR"]
CONF = f"{HOME}/.var/app/org.deskflow.deskflow/config/Deskflow"; SW = f"{CONF}/extras.json"; CAT = f"{CONF}/extras-catalog.json"
STATUS = f"{RUN}/app/org.deskflow.deskflow/extras-status"
results = []


def check(name, good, detail=""):
    results.append(bool(good)); print(f"{'pass' if good else 'FAIL'}  tray: {name}" + (f"   [{detail}]" if not good else ""), flush=True)


def until(f, seconds=3.0):
    end = time.time() + seconds
    while time.time() < end:
        try:
            if f(): return True
        except (OSError, ValueError, KeyError, TypeError, GLib.Error): pass
        time.sleep(0.1)
    return False


def sw():
    try: return json.load(open(SW))
    except (OSError, ValueError): return {}


def switch(**kw):
    d = sw() or {"version": 1}; d.update(kw); os.makedirs(CONF, exist_ok=True)
    with open(SW + ".new", "w") as f: json.dump(d, f)
    os.replace(SW + ".new", SW)


def put(path, text):
    open(path + ".new", "w").write(text); os.replace(path + ".new", path)


switch(island=True, island_tab_notes=True, island_music=True, captions={"here": False, "peer": False})
hub = lambda what: subprocess.run(["bash", "-c", f"source <({HERE}/desk.sh env); {HERE}/hub.sh {what}"], env=base, capture_output=True)
hub("start")
check("the hub writes the catalog", until(lambda: json.load(open(CAT))["sections"], 8))
# Every tray signal on the private bus, to count rebuilds (LayoutUpdated) and tick changes (ItemsPropertiesUpdated).
mon = subprocess.Popen(["stdbuf", "-oL", "dbus-monitor", "--session", "type='signal',interface='com.canonical.dbusmenu'"], stdout=open(f"{D}/dbm.txt", "w"), stderr=subprocess.DEVNULL)
open(f"{D}/pids", "a").write(f"{mon.pid}\n")
subprocess.run(["bash", "-c", f'("{HERE}/deskflow-dev.sh" > {D}/deskflow.log 2>&1 & echo $! >> {D}/pids; echo $! > {D}/deskflow.pid)'])

bus = Gio.bus_get_sync(Gio.BusType.SESSION)
def call(name, path, iface, method, args):
    return bus.call_sync(name, path, iface, method, args, None, 0, 5000, None).unpack()
def our_menu():
    items = call("org.kde.StatusNotifierWatcher", "/StatusNotifierWatcher", "org.freedesktop.DBus.Properties", "Get", GLib.Variant("(ss)", ("org.kde.StatusNotifierWatcher", "RegisteredStatusNotifierItems")))[0]
    for item in items:
        name, path = item.split("@", 1) if "@" in item else (item, "/StatusNotifierItem")
        try:
            menu = call(name, path, "org.freedesktop.DBus.Properties", "Get", GLib.Variant("(ss)", ("org.kde.StatusNotifierItem", "Menu")))[0]
            layout = call(name, menu, "com.canonical.dbusmenu", "GetLayout", GLib.Variant("(iias)", (0, -1, [])))[1]
            if "Features" in json.dumps(layout): return name, menu, layout
        except GLib.Error: continue
def kids(node): return node[2]
def label(node): return node[1].get("label", "").replace("_", "")
def find(node, text):
    if label(node) == text: return node
    for k in kids(node):
        f = find(k, text)
        if f: return f
def walk(node):
    yield node
    for k in kids(node): yield from walk(k)
def ids(layout): return {n[0]: label(n) for n in walk(layout) if n[0]}
def counts():
    t = open(f"{D}/dbm.txt").read(); return t.count("member=LayoutUpdated"), t.count("member=ItemsPropertiesUpdated")
def click(text):
    name, path, layout = our_menu()
    call(name, path, "com.canonical.dbusmenu", "Event", GLib.Variant("(isvu)", (find(layout, text)[0], "clicked", GLib.Variant("s", ""), 0)))
def tick(text): return find(our_menu()[2], text)[1].get("toggle-state")
def shell(js):  # Eval returns the value as JSON; ours is itself a JSON string
    ok, res = bus.call_sync("org.gnome.Shell", "/org/gnome/Shell", "org.gnome.Shell", "Eval", GLib.Variant("(s)", (js,)), None, 0, 5000, None).unpack()
    return json.loads(json.loads(res)) if ok and res else None
GNOME = """(() => { const k = Object.keys(Main.panel.statusArea).find(k => k.startsWith('appindicator'));
  const row = i => [i.constructor.name, i.label ? i.label.text : '', i._ornament ?? 0, i.visible];
  const top = Main.panel.statusArea[k].menu._getMenuItems();
  const ex = top.find(i => i.label && i.label.text == 'Features');
  const subs = {}; for (const s of ex.menu._getMenuItems()) if (s.menu) subs[s.label.text] = s.menu._getMenuItems().map(row);
  return JSON.stringify({top: top.map(row), extras: ex.menu._getMenuItems().map(row), subs}); })()"""
TOP = ["Start", "Restart", "Stop", "Connect", "Disconnect", "Minimize to tray", "Open Deskbond", "Quit", "Features", ""]
OPEN = """(() => { const k = Object.keys(Main.panel.statusArea).find(k => k.startsWith('appindicator'));
  const m = Main.panel.statusArea[k].menu; m.%s(false); return JSON.stringify(m.isOpen); })()"""
def gnome_ok():
    """GNOME shows what Deskflow exports: the tray's own items keep their labels and get no ticks, separators no text,
    and each submenu's labels and ticks match the export. GNOME fetches changes when the menu opens, so open it."""
    shell(OPEN % "open"); time.sleep(0.8)
    g, (name, path, layout) = shell(GNOME), our_menu()
    shell(OPEN % "close")
    top_ok = all(lab in TOP and orn == 0 and (cls == "PopupSeparatorMenuItem") == (lab == "") for cls, lab, orn, vis in g["top"])
    want = {label(s): [(label(k), k[1].get("toggle-state") == 1) for k in kids(s) if k[1].get("type") != "separator"] for s in kids(find(layout, "Features")) if kids(s)}
    have = {t: [(lab, orn == 2) for cls, lab, orn, vis in rows if cls != "PopupSeparatorMenuItem"] for t, rows in g["subs"].items()}
    return top_ok and want == have, (g["top"] if not top_ok else {t: [(w, h) for w, h in zip(want[t], have.get(t, [])) if w != h] or (len(want[t]), len(have.get(t, []))) for t in want if want[t] != have.get(t)})

check("the tray menu is there", until(lambda: our_menu() is not None, 10))
time.sleep(2)  # the first status files and the theme arrive
name, path, layout = our_menu()
first = ids(layout)
check("GNOME shows it as exported", until(lambda: gnome_ok()[0], 5), gnome_ok()[1])

# Status churn, as the helpers make it (the island timer, laptop health...): 40 updates in 8 s.
lay0, props0 = counts()
for i in range(40):
    put(f"{STATUS}/zz-churn.json", json.dumps({"updated": time.time(), "rows": {"island_timer": {"text": f"Timer {i}", "problem": i % 7 == 0}}}))
    time.sleep(0.2)
time.sleep(1.5)
lay1, props1 = counts(); after = ids(our_menu()[2])
if CONTROL:
    check("control: the old build rebuilds the menu for status updates", lay1 - lay0 > 40, lay1 - lay0)
    check("control: and spends new item ids each time", after != first, len(set(after) - set(first)))
else:
    check("40 status updates: the menu isn't rebuilt (no layout signals)", lay1 == lay0, lay1 - lay0)
    check("and every item keeps its id", after == first, len(set(after) ^ set(first)))
    check("and nothing changed for GNOME either", props1 == props0, props1 - props0)
check("after the churn GNOME still shows it as exported", until(lambda: gnome_ok()[0], 4), gnome_ok()[1])
if CONTROL:
    os.remove(f"{STATUS}/zz-churn.json")
    print(f"control done: {sum(results)}/{len(results)}"); subprocess.run(["bash", "-c", f"env -i PATH=$PATH HOME=$HOME DESK_DISPLAY=91 {HERE}/desk.sh stop"], env=base); sys.exit(0 if all(results) else 1)

# A switch changed elsewhere (the window, the Island): the tick moves in place.
lay0, props0 = counts()
switch(island_tab_notes=False)
check("a switch changed in the file: its tray tick clears within 2 s", until(lambda: tick("Tab: Notes") == 0, 2), tick("Tab: Notes"))
lay1, props1 = counts()
check("in place: no rebuild, one tick update", lay1 == lay0 and props1 > props0, (lay1 - lay0, props1 - props0))
check("and GNOME shows the cleared tick", until(lambda: gnome_ok()[0], 3), gnome_ok()[1])

# Clicks in the tray menu.
click("Tab: Notes")
check("a tray click switches the part on", until(lambda: sw().get("island_tab_notes") is True, 2), sw().get("island_tab_notes"))
check("and its tick follows", until(lambda: tick("Tab: Notes") == 1, 2))
click("Live captions (Studio)")
check("a per-laptop tray item switches that laptop only", until(lambda: sw().get("captions") == {"here": True, "peer": False}, 2), sw().get("captions"))
click("Live captions (Studio)"); until(lambda: sw().get("captions") == {"here": False, "peer": False}, 2)
parts = {k: v for k, v in sw().items() if k.startswith("island_")}
click("Island (everything)")
check("the master in the tray switches the whole Island off", until(lambda: sw().get("island") is False, 2))
check("and the parts keep their own values", {k: v for k, v in sw().items() if k.startswith("island_")} == parts)
click("Island (everything)"); until(lambda: sw().get("island") is True, 2)
check("clicks don't rebuild the menu", ids(our_menu()[2]) == first and counts()[0] == lay0, counts()[0] - lay0)

# Quick flips from outside, faster than the file watcher settles.
for i in range(20): switch(island_music=bool(i % 2)); time.sleep(0.1)
switch(island_music=True)
check("20 quick flips: the tick ends right", until(lambda: tick("Pill: music") == 1, 2), tick("Pill: music"))
check("still the same items", ids(our_menu()[2]) == first and counts()[0] == lay0)
check("GNOME agrees after the flips", until(lambda: gnome_ok()[0], 3), gnome_ok()[1])

# A real change in what the menu shows rebuilds it. The hub would put its catalog back: stop it first.
hub("stop")
good = open(CAT).read(); cat = json.loads(good)
for sec in cat["sections"]:
    for r in sec["rows"]:
        if r["key"] == "island_tab_notes": r["label"] = "Tab: Notes (renamed)"
put(CAT, json.dumps(cat))
check("a renamed row: the menu is rebuilt with the new name", until(lambda: find(our_menu()[2], "Tab: Notes (renamed)") is not None, 3))
check("the renamed item has the right tick", tick("Tab: Notes (renamed)") == 1)
click("Tab: Notes (renamed)")
check("and a click on it still switches the right part", until(lambda: sw().get("island_tab_notes") is False, 2), sw().get("island_tab_notes"))
switch(island_tab_notes=True)
check("GNOME shows the rebuilt menu right", until(lambda: gnome_ok()[0], 4), gnome_ok()[1])
put(CAT, good)
check("the catalog back: the old name returns", until(lambda: find(our_menu()[2], "Tab: Notes") is not None, 3))
os.remove(CAT)
check("no catalog: 'Deskbond service not running'", until(lambda: find(our_menu()[2], "Deskbond service not running") is not None, 3))
put(CAT, good)
check("catalog back: the submenus return and the notice goes", until(lambda: find(our_menu()[2], "Island") is not None and find(our_menu()[2], "Deskbond service not running") is None, 3))
check("GNOME shows them right", until(lambda: gnome_ok()[0], 4), gnome_ok()[1])

# The ids: unique, the tray's own items never shared, and few spent.
name, path, layout = our_menu()
allids = [n[0] for n in walk(layout) if n[0]]
check("no id is used twice in the menu", len(allids) == len(set(allids)))
own = [n[0] for n in kids(layout)]
props = call(name, path, "com.canonical.dbusmenu", "GetGroupProperties", GLib.Variant("(aias)", (own, [])))[0]
check("asked by id, the tray's own items answer with their own labels", all(p.get("label", "").replace("_", "") in TOP and "toggle-type" not in p for _, p in props), props)
check("ids spent stay low (3 rebuilds, not one per update)", max(abs(i) for i in allids) < 400, max(abs(i) for i in allids))
log = open(f"{D}/deskflow.log", errors="replace").read()
bad = [l for l in log.splitlines() if any(w in l for w in ("QLayout", "QPainter", "QWidget::", "QObject::", "QMenu", "QAction", "Cannot", "SIGSEGV")) and "font-dirs" not in l]
check("no Qt warnings in Deskflow's log", not bad, bad[:5])

mon.terminate()
os.remove(f"{STATUS}/zz-churn.json")
subprocess.run(["bash", "-c", f"env -i PATH=$PATH HOME=$HOME DESK_DISPLAY=91 {HERE}/desk.sh stop"], env=base)
print(f"\n{sum(results)}/{len(results)} passed"); sys.exit(0 if all(results) else 1)
