#!/usr/bin/python3
"""Deskbond's window and tray menu of the patched Deskflow (dev build), on a hidden desktop with the
hub: switches from the window, the file and the tray, masters, colours, keyboard, catalog trouble,
a silent hub. Run: suite_window.py   (pictures go to $SHOTS, default /tmp/deskbond-window)"""
import json, os, shutil, socket, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
SHOTS = os.environ.get("SHOTS", "/tmp/deskbond-window")
os.makedirs(SHOTS, exist_ok=True)
SRC = os.environ.get("DESKFLOW_SRC")  # another build than the default one
base = dict(PATH=os.environ["PATH"], HOME=os.path.expanduser("~"), DESK_DISPLAY="91")
out = subprocess.run([f"{HERE}/desk.sh", "start"], env=base, capture_output=True, text=True)
if out.returncode: sys.exit(out.stdout + out.stderr)
envtext = subprocess.run(["bash", "-c", f"source <({HERE}/desk.sh env); env -0"], env=base, capture_output=True, text=True).stdout
os.environ.clear(); os.environ.update(dict(kv.split("=", 1) for kv in envtext.split("\0") if "=" in kv))
os.environ["HOME_REAL"] = base["HOME"]
if SRC: os.environ["DESKFLOW_SRC"] = SRC
from gi.repository import Gio, GLib
from PIL import Image
D, HOME, RUN = os.environ["DESK"], os.environ["HOME"], os.environ["XDG_RUNTIME_DIR"]
CONF = f"{HOME}/.var/app/org.deskflow.deskflow/config/Deskflow"; SW = f"{CONF}/extras.json"; CAT = f"{CONF}/extras-catalog.json"
STATUS = f"{RUN}/app/org.deskflow.deskflow/extras-status"
results = []


def check(name, good, detail=""):
    results.append(bool(good)); print(f"{'pass' if good else 'FAIL'}  window: {name}" + (f"   [{detail}]" if not good else ""), flush=True)


def sh(*cmd): return subprocess.run([str(c) for c in cmd], capture_output=True, text=True).stdout.strip()
def until(f, seconds=3.0):
    end = time.time() + seconds
    while time.time() < end:
        try:
            if f(): return True
        except (OSError, ValueError, KeyError): pass
        time.sleep(0.1)
    return False


def sw():
    try: return json.load(open(SW))
    except (OSError, ValueError): return {}


def switch(**kw):
    d = sw() or {"version": 1}; d.update(kw); os.makedirs(CONF, exist_ok=True)
    with open(SW + ".new", "w") as f: json.dump(d, f)
    os.replace(SW + ".new", SW)


os.makedirs(f"{HOME}/.local/state/deskbond", exist_ok=True)
json.dump({"look": {"colors": ["6030ff"] * 4, "effect": "steady", "speed": 5, "brightness": 100}}, open(f"{HOME}/.local/state/deskbond/lights.json", "w"))
switch(lights=True, island=True, peer_screen=True)
hub = lambda what: subprocess.run(["bash", "-c", f"source <({HERE}/desk.sh env); {HERE}/hub.sh {what}"], env=base)
open(f"{CONF}/Deskflow.conf", "w").write("[core]\ncoreMode=2\ncomputerName=Desktop\nport=24991\n[security]\ncheckPeerFingerprints=false\n"
    "[gui]\nstartCoreWithGui=false\nautoHide=false\ncloseToTray=false\nenableUpdateCheck=false\nlogExpanded=true\nshownFirstConnectedMessage=true\n"
    "shownServerFirstStartMessage=true\nwindowGeometry=@Rect(300 200 703 578)\n[internalConfig]\n"
    + "".join(f"screens\\{i}\\name={ {7: 'Travel', 8: 'Desktop'}.get(i, '') }\n" for i in range(1, 16)) + "screens\\size=15\n"
    + "".join(f"[computer_{n}]\nname={n}\n" + "".join(f"{k}=false\n" for k in ("halfDuplexCapsLock", "halfDuplexNumLock", "halfDuplexScrollLock", "xtestIsXineramaUnaware"))
              + "".join(f"modifier{m}={m.lower()}\n" for m in ("Alt", "AltGr", "Ctrl", "Meta", "Shift", "Super"))
              + "".join(f"switchCorner{c}=false\n" for c in ("BottomLeft", "BottomRight", "TopLeft", "TopRight")) + "switchCornerSize=0\n" for n in ("Travel", "Desktop")))  # as the small window before this one saved it
hub("start")
check("the hub lists the switches with icons", until(lambda: all("icon_svg" in s for s in json.load(open(CAT))["sections"]), 8))
check("and sends the keyboard's colours", until(lambda: json.load(open(f"{STATUS}/extras.json"))["theme"]["zones"] == ["6030ff"] * 4, 5))

E = sh(f"{HERE}/open-window.sh")
check("Deskbond's window opens", E.isdigit(), E)
geo = dict(l.split("=") for l in sh("xdotool", "getwindowgeometry", "--shell", E).split())
X, Y = int(geo["X"]), int(geo["Y"])
print(f"window at {X},{Y} {geo['WIDTH']}x{geo['HEIGHT']}", flush=True)


def grab(name=None):
    path = f"{D}/s.png"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "x11grab", "-draw_mouse", "0", "-video_size", "1920x1080", "-i", os.environ["DISPLAY"], "-frames:v", "1", path], check=True)
    img = Image.open(path).convert("RGB")
    if name: img.crop((X, Y, X + int(geo["WIDTH"]), Y + int(geo["HEIGHT"]))).save(f"{SHOTS}/{name}.png")
    return img


def px(img, x, y): return img.getpixel((X + x, Y + y))
def near(a, b, tol=40): return all(abs(p - q) <= tol for p, q in zip(a, b))
def hexrgb(h): return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
def click(x, y): sh("xdotool", "mousemove", X + x, Y + y, "click", "1"); time.sleep(0.5)
def lum(c): return sum(c)
def bright(img, box):  # white text in a part of the window
    return sum(1 for x in range(box[0], box[2], 2) for y in range(box[1], box[3], 2) if lum(px(img, x, y)) > 600)
DRAWER = (870, 150, 1220, 330)


# Where things are, for this window size (measured from its pictures).
TILE = lambda col, row: (167 + 260 * col, 398 + 166 * row)
TOGGLE = {"clipboard_history": (510, 487), "lights": (770, 487), "island": (250, 653)}
CARD, CARD_SWITCH = (420, 170), (770, 169)
MASTER = (1181, 170)
CHIP = {"island_music": (1015, 296), "island_volume": (1185, 296), "island_tab_calendar": (1015, 452)}
STRIP_L, STRIP_R = (60, 114), (1200, 114)
def on_at(img, xy, color): return near(px(img, xy[0] - 12, xy[1]), hexrgb(color), 45)  # the fill left of the knob
def off_at(img, xy): return near(px(img, xy[0] - 12, xy[1]), (0x77, 0x77, 0x7f), 30)  # the knob, at the left

check("settings from the old small window: it opens roomy", int(geo["WIDTH"]) >= 1240 and int(geo["HEIGHT"]) >= 900, geo)

# Mouse and keyboard sharing: the card on top, its settings in the side panel.
def core(): return subprocess.run(["pgrep", "-f", "^/run/build/deskflow/bin/deskflow-core server"], capture_output=True).returncode == 0
def saved(key): return [l.split("=", 1)[1] for l in open(f"{CONF}/Deskflow.conf").read().splitlines() if l.startswith(key + "=")]
green = lambda img: any(near(px(img, x, y), (0x4f, 0xd1, 0x7a), 40) for x in range(400, 740, 4) for y in range(160, 220))
img = grab("sharing"); check("sharing starts off, and its settings are in the side panel", off_at(img, CARD_SWITCH) and not core() and bright(img, DRAWER) > 40, px(img, CARD_SWITCH[0] - 12, CARD_SWITCH[1]))
click(*CARD_SWITCH); check("the card's switch starts sharing", until(core, 8) and until(lambda: on_at(grab(), CARD_SWITCH, "6030ff"), 5))
laptop = subprocess.Popen([sys.executable, f"{HERE}/fake_laptop.py", "Travel", "24991"], stderr=subprocess.DEVNULL)
check("a laptop connects: the card's picture links the two in green", until(lambda: green(grab()), 6)); grab("connected")
laptop.kill(); check("it drops off: the link goes grey", until(lambda: not green(grab()), 6))
click(*TILE(0, 2)); click(*CARD); img = grab(); check("another tile and back: the settings are there again", bright(img, DRAWER) > 40, bright(img, DRAWER))
click(1015, 545); check("the log button opens the log", until(lambda: saved("logExpanded") == ["true"], 3), saved("logExpanded")); grab("log")
click(1015, 545); check("and closes it", until(lambda: saved("logExpanded") in (["false"], []), 3), saved("logExpanded"))
sh("xdotool", "key", "F10"); time.sleep(0.6); img = grab("menu"); sh("xdotool", "key", "Escape"); time.sleep(0.3)
check("F10 opens the menu", sum(1 for y in range(100, 280, 2) if lum(px(img, 1205, y)) != lum(px(grab(), 1205, y))) > 10)
click(*CARD_SWITCH); check("the switch stops sharing", until(lambda: not core(), 8) and until(lambda: off_at(grab(), CARD_SWITCH), 5))

bus = Gio.bus_get_sync(Gio.BusType.SESSION)
alive = lambda: subprocess.run(["pgrep", "-f", "^/run/build/deskflow/bin/deskflow"], capture_output=True).returncode == 0
def shell(js):  # GNOME Shell on the hidden desktop moves and sizes windows reliably; xdotool's resize is often ignored
    return bus.call_sync("org.gnome.Shell", "/org/gnome/Shell", "org.gnome.Shell", "Eval", GLib.Variant("(s)", (js,)), None, 0, 5000, None).unpack()
WIN = 'global.get_window_actors().map(a => a.meta_window).find(w => w.get_title() === "Deskbond")'

# Arranging the computers: screens that are dragged and snap to each other. Places are from the dialog's frame.
sys.path.insert(0, f"{HERE}/../hub"); import config
LAYOUT = f"{CONF}/Deskflow.conf"; MOVED = f"{D}/clipsync-restarted"
SCREEN_W, SCREEN_H, MID = 219, 122, (377, 309)
DIALOG = WIN.replace('"Deskbond"', '"Server Configuration"')
def dialog():
    ok, r = shell(f"(() => {{ const w = {DIALOG}; if (!w) return 0; const r = w.get_frame_rect(); return [r.x, r.y]; }})()")
    return json.loads(r) or None if ok else None
def names(): return {l.strip().split("=", 1)[1]: divmod(int(l.split("\\")[1]) - 1, 5)[::-1] for l in open(LAYOUT) if l.startswith("screens\\") and "\\name=" in l and l.strip()[-1] != "="}
def arrange():
    global DX, DY
    click(*CARD); click(1015, 419); good = until(dialog, 5); time.sleep(0.6); DX, DY = dialog() or (0, 0); return good
def to(x, y): sh("xdotool", "mousemove", DX + round(x), DY + round(y))
def press(x, y): to(x, y); sh("xdotool", "click", "1"); time.sleep(0.5)
def save(): press(693, 614); return until(lambda: not dialog(), 3)
def cancel(): press(607, 614); return until(lambda: not dialog(), 3)
def drag(a, b, key=None):
    to(*a); sh("xdotool", "mousedown", "1")
    for i in range(1, 7): to(a[0] + (b[0] - a[0]) * i / 6, a[1] + (b[1] - a[1]) * i / 6); time.sleep(0.05)
    if key: sh("xdotool", "key", key)
    sh("xdotool", "mouseup", "1"); time.sleep(0.4)
def keys(*k): sh("xdotool", "key", "--delay", "80", *k); time.sleep(0.4)
def spots(columns, rows): return [(MID[0] + (c - (columns - 1) / 2) * SCREEN_W, MID[1] + (r - (rows - 1) / 2) * SCREEN_H) for r in range(rows) for c in range(columns)]
def amber(): img = grab(); return sum(1 for x in range(20, 500, 2) for y in range(512, 532) if near(img.getpixel((DX + x, DY + y)), (0xe5, 0xa5, 0x0a), 60)) > 15
side = lambda: config.layout_side(LAYOUT)

check("the arrangement opens", arrange()); grab("arrange"); left, right = spots(2, 1)
check("the settings file starts with the laptop on the left", side() == "left", names())
drag(left, right); check("dropped on this computer, the two change places", save() and until(lambda: side() == "right"), names())
check("and file drags follow to the right side", until(lambda: os.path.exists(MOVED), 4))
arrange(); drag(right, (left[0] + 120, 180), "Escape"); cancel(); check("Escape while dragging puts it back", side() == "right", names())
arrange(); drag(right, (left[0] + 20, 230)); save(); check("dragged above this computer, it snaps on top", until(lambda: side() == "top"), names())
arrange(); top, bottom = spots(1, 2); drag(top, (700, 480)); save(); check("dropped far away it still lands next to it", side() in ("right", "bottom"), names())
before = names(); arrange(); press(*spots(2, 1)[1] if side() == "right" else spots(1, 2)[1]); keys("shift+Up"); save(); check("Shift and an arrow move it too", until(lambda: side() == "top"), names())
arrange(); press(*top); keys("shift+Left"); press(68, 614); press(693, 614); check("Reset takes it back, and there is nothing to save", dialog() is not None); cancel(); check("so the file is unchanged", side() == "top", names())
arrange(); press(*bottom); keys("Delete"); press(675, 555); cancel_ok = cancel(); check("this computer can't be removed", cancel_ok and set(names()) == {"Travel", "Desktop"}, names())
arrange(); press(*top); keys("Delete"); save(); check("Delete removes the other one", until(lambda: set(names()) == {"Desktop"}), names())
def add(name): press(80, 555); time.sleep(0.4); sh("xdotool", "type", name); time.sleep(0.2); keys("Return")
def at(cell, all_cells):  # a cell's middle, as the dialog scales and centres them (its canvas is 700 x 387)
    cs, rs = [c for c, _ in all_cells], [r for _, r in all_cells]; columns, rows = max(cs) - min(cs) + 1, max(rs) - min(rs) + 1
    h = min(150, 387 / (rows + 1.2), 700 / (16 / 9) / (columns + 1.2))
    return MID[0] + (cell[0] - (min(cs) + max(cs)) / 2) * h * 16 / 9, MID[1] + (cell[1] - (min(rs) + max(rs)) / 2) * h
arrange(); add("Travel"); save(); check("Add computer: type a name, and it lands next to this one", until(lambda: set(names()) == {"Travel", "Desktop"} and side()), names())
arrange(); add("Third"); grab("three"); save(); check("three computers, all saved", until(lambda: len(names()) == 3), names())
row = names(); check("and both touch this one", all(sum(abs(p - q) for p, q in zip(row[n], row["Desktop"])) == 1 for n in ("Travel", "Third")), row)
beyond = tuple(2 * t - d for t, d in zip(row["Travel"], row["Desktop"]))
arrange(); drag(at(row["Third"], row.values()), at(beyond, row.values())); check("a chain of three: no warning", not amber()); save(); row = names()
check("the third one is behind the second", sum(abs(p - q) for p, q in zip(row["Third"], row["Desktop"])) == 2 and sum(abs(p - q) for p, q in zip(row["Third"], row["Travel"])) == 1, row)
arrange(); press(*at(row["Travel"], row.values())); keys("Delete"); grab("cut-off"); check("the middle one removed: it warns that the pointer can't get to the last", amber()); cancel()
check("the window is still running after all that", alive())

img = grab("home")
check("tile switches show the masters: Lights and Island on, Clipboard off, in your keyboard's colour",
      on_at(img, TOGGLE["lights"], "6030ff") and on_at(img, TOGGLE["island"], "6030ff") and off_at(img, TOGGLE["clipboard_history"]),
      [px(img, x - 12, y) for x, y in TOGGLE.values()])
check("the line under the title takes the keyboard's colour", near(px(img, *STRIP_L), hexrgb("6030ff")) and near(px(img, *STRIP_R), hexrgb("6030ff")), [px(img, *STRIP_L), px(img, *STRIP_R)])

click(*TILE(0, 2)); img = grab("island")
check("a tile picks the side panel: Island, with its master on", on_at(img, MASTER, "6030ff"), px(img, MASTER[0] - 12, MASTER[1]))
chip_on = px(img, *CHIP["island_music"])
click(*CHIP["island_music"])
check("a chip switches its part off in the file", until(lambda: sw().get("island_music") is False))
img = grab(); chip_off = px(img, *CHIP["island_music"])
check("and the chip shows it", lum(chip_off) < lum(chip_on) - 30, [chip_on, chip_off])
switch(island_music=True)
check("switched back on in the file: the chip follows", until(lambda: lum(px(grab(), *CHIP["island_music"])) > lum(chip_off) + 30))

switch(island_volume=False)
time.sleep(0.05); click(*MASTER)  # sooner than the window can notice the file changed
check("the master in the side panel switches the whole Island off", until(lambda: sw().get("island") is False))
img = grab("island-master-off")
check("its parts dim, and keep their values", px(img, *CHIP["island_tab_calendar"])[2] < chip_on[2] - 12 and sw().get("island_volume") is False and sw().get("island_music") is True,
      [px(img, *CHIP["island_tab_calendar"]), sw().get("island_volume")])
check("the tile's switch follows the master", off_at(img, TOGGLE["island"]), px(img, TOGGLE["island"][0] - 12, TOGGLE["island"][1]))
click(*TOGGLE["island"])
check("the tile's own switch puts it back on, with the same mix of parts", until(lambda: sw().get("island") is True) and sw().get("island_volume") is False and sw().get("island_music") is True)
img = grab(); check("and the parts are bright again", px(img, *CHIP["island_tab_calendar"])[2] > chip_on[2] - 6)
switch(island_volume=True)

click(*TOGGLE["lights"])
check("Keyboard lights off: the hub sends no keyboard colours", until(lambda: sw().get("lights") is False) and until(lambda: json.load(open(f"{STATUS}/extras.json"))["theme"]["zones"] is None, 3))
check("so the window takes the desktop's magenta", until(lambda: near(px(grab(), *STRIP_L), hexrgb("b34cb3")), 3), px(grab("lights-off"), *STRIP_L))
click(*TOGGLE["lights"])
check("lights on again: your colour comes back", until(lambda: near(px(grab(), *STRIP_L), hexrgb("6030ff")), 4), px(grab(), *STRIP_L))

# A new look from the Lights tab, as the Island sends it: four zones (right, centre, left, WASD).
def island(line):  # as the Island's Lights tab sends it; each connection replaces the add-on's for a moment
    s = socket.socket(socket.AF_UNIX); s.connect(f"{RUN}/deskbond-island.sock")
    s.sendall(b'{"do": "tab", "tab": "lights"}\n'); time.sleep(0.3); s.sendall(line + b"\n"); time.sleep(0.3); s.close()
island(b'{"do": "lights", "colors": ["ff2020", "20ff20", "2020ff", "ffff20"]}')
check("a new look in the Lights tab reaches the window within two seconds",
      until(lambda: near(px(grab(), *STRIP_L), (0x20, 0x20, 0xff), 50) and near(px(grab(), *STRIP_R), (0xff, 0x20, 0x20), 50), 3), [px(grab(), *STRIP_L), px(grab(), *STRIP_R)])
img = grab("four-zones")
check("each column of tiles takes the zone under it: left blue, right red",
      on_at(img, TOGGLE["island"], "2020ff") and on_at(img, TOGGLE["lights"], "ff2020"), [px(img, x - 12, y) for x, y in (TOGGLE["island"], TOGGLE["lights"])])
island(b'{"do": "song", "color": "00ffff"}'); time.sleep(1.2)
check("the song's colour doesn't touch the window", near(px(grab(), *STRIP_L), (0x20, 0x20, 0xff), 50), px(grab(), *STRIP_L))
island(b'{"do": "lights", "colors": ["6030ff", "6030ff", "6030ff", "6030ff"]}'); time.sleep(1.5)

# Keyboard only: the focused tile's switch with Tab and Space.
click(*TILE(0, 2)); sh("xdotool", "key", "Tab"); time.sleep(0.3); sh("xdotool", "key", "space")
check("keyboard: Tab to a tile's switch, Space flips it", until(lambda: sw().get("island") is False))
sh("xdotool", "key", "space"); check("and back", until(lambda: sw().get("island") is True))
click(*TILE(1, 0)); sh("xdotool", "key", "Tab"); sh("xdotool", "key", "shift+Tab"); sh("xdotool", "key", "Return"); time.sleep(0.3)
check("Enter on a tile does nothing harmful (no quick fix runs)", not any(k.startswith("action:") for k in json.load(open(f"{STATUS}/extras.json"))["rows"]))

# The wheel over a picker it was never clicked on: scrolls, never changes it.
click(*TILE(2, 0)); time.sleep(0.4)
sh("xdotool", "mousemove", X + 1035, Y + 407); [sh("xdotool", "click", "5") or time.sleep(0.1) for _ in range(4)]
check("the wheel over an unclicked picker changes nothing", sw().get("captions_language") in (None, "english"), sw().get("captions_language"))
grab("captions")

# The tray menu (exported over D-Bus): one submenu per feature.
def call(name, path, iface, method, args, reply=None):
    return bus.call_sync(name, path, iface, method, args, GLib.VariantType(reply) if reply else None, 0, 5000, None).unpack()
def our_menu():
    items = call("org.kde.StatusNotifierWatcher", "/StatusNotifierWatcher", "org.freedesktop.DBus.Properties", "Get", GLib.Variant("(ss)", ("org.kde.StatusNotifierWatcher", "RegisteredStatusNotifierItems")))[0]
    for item in items:
        name, path = item.split("@", 1) if "@" in item else (item, "/StatusNotifierItem")
        try:
            menu = call(name, path, "org.freedesktop.DBus.Properties", "Get", GLib.Variant("(ss)", ("org.kde.StatusNotifierItem", "Menu")))[0]
            layout = call(name, menu, "com.canonical.dbusmenu", "GetLayout", GLib.Variant("(iias)", (0, -1, [])))[1]
            if "Features" in json.dumps(layout): return name, menu, layout
        except GLib.Error: continue
    return None
def kids(node): return node[2]
def label(node): return node[1].get("label", "").replace("_", "")
def find(node, text):
    if label(node) == text: return node
    for k in kids(node):
        f = find(k, text)
        if f: return f
m = None; until(lambda: (m := our_menu()) is not None, 5); m = our_menu()
check("the tray icon's menu is there", m is not None)
if m:
    name, path, layout = m
    extras = find(layout, "Features")
    labels = [label(k) for k in kids(extras) if k[1].get("type") != "separator"]
    titles = [x["title"] for x in json.load(open(CAT))["sections"]]
    check("Features holds one submenu per feature, then Quick fixes", labels == titles + ["Quick fixes"], labels)
    island = find(extras, "Island")
    il = [(label(k), k[1].get("toggle-state"), k[1].get("type")) for k in kids(island)]
    check("Island's submenu: its master first, a line, then its 16 parts", il[0][0] == "Island (everything)" and il[1][2] == "separator" and len(il) == 18, il[:3])
    look = find(extras, "Screen and look")
    check("pickers and locked rows stay out of the menu", "Day picture" not in json.dumps(look) and "Extend to Travel" not in json.dumps(find(extras, "Screens")))
    music = find(island, "Pill: music")
    call(name, path, "com.canonical.dbusmenu", "Event", GLib.Variant("(isvu)", (music[0], "clicked", GLib.Variant("s", ""), 0)))
    check("a click in the tray menu switches the part", until(lambda: sw().get("island_music") is False))
    check("and the window shows it", until(lambda: (click(*TILE(0, 2)) or True) and lum(px(grab(), *CHIP["island_music"])) < lum(chip_on) - 30, 3))
    switch(island_music=True)
    for i in range(20): switch(island_notes=bool(i % 2)); time.sleep(0.25)
    time.sleep(0.6); layout = our_menu()[2]
    again = [label(k) for k in kids(find(layout, "Features")) if k[1].get("type") != "separator"]
    check("after 20 changes the menu holds the same submenus, no leftovers", again == labels, again)
    switch(island_notes=True)

# A quick fix button asks the hub.
click(*TILE(0, 0))
for _ in range(12): sh("xdotool", "mousemove", X + 400, Y + 500, "click", "5"); time.sleep(0.05)
time.sleep(0.6); grab("quickfix"); click(615, 809)  # Clear clipboard history, with the tiles scrolled to the end
check("a quick fix button reaches the hub", until(lambda: "action:clear-clipboard-history" in json.load(open(f"{STATUS}/extras.json"))["rows"], 4))
for _ in range(12): sh("xdotool", "mousemove", X + 400, Y + 500, "click", "4"); time.sleep(0.05)
time.sleep(0.6)  # back to the top, where the tiles are measured

# The hub stops: switches still work, the window says so, then catalog trouble.
hub("stop")
click(*TILE(2, 0)); time.sleep(0.6)
img = grab("hub-stopped")
shift = 28 if any(near(px(img, x, 136), (0xf5, 0xc2, 0x11), 60) for x in range(40, 400)) else 0
click(940, 297 + shift)
check("with the hub stopped, a per-laptop switch still saves, for that laptop only", until(lambda: sw().get("captions") == {"here": True, "peer": False}), sw().get("captions"))
click(940, 297 + shift); until(lambda: sw().get("captions") == {"here": False, "peer": False})
time.sleep(31)
img = grab("hub-silent")
check("after 30 s without news: the amber dot at the top", any(near(px(img, x, 80), (0xf5, 0xc2, 0x11), 60) for x in range(900, 1200)))
check("and its own colour instead of the keyboard's", not near(px(img, *STRIP_L), hexrgb("6030ff"), 30), px(img, *STRIP_L))
good = open(CAT).read()
def put_catalog(text):
    open(CAT + ".new", "w").write(text); os.replace(CAT + ".new", CAT); time.sleep(1.2)
cat = json.loads(good)
for sec in cat["sections"]:
    sec.pop("icon_svg", None)
    if sec["title"] == "Live captions": sec["master"] = "captions_language"
put_catalog(json.dumps(cat))
img = grab("no-icons-bad-master")
check("no icons, and a master that is a picker: drawn without them, no crash", alive())
put_catalog("{oops"); img = grab("damaged-catalog")
check("a damaged catalog: the window says there's nothing to switch, and the side panel goes back to sharing", alive() and bright(img, DRAWER) > 40, bright(img, DRAWER))
old = json.loads(good)
for sec in old["sections"]:
    for k in ("icon", "icon_svg", "master"): sec.pop(k, None)
    for r in sec["rows"]: r.pop("short", None); r.pop("group", None)
for a in old["actions"]: a.pop("icon", None); a.pop("icon_svg", None)
put_catalog(json.dumps(old))
click(*TILE(0, 2)); grab("old-catalog")
check("an old hub's catalog still works (rows instead of chips)", alive())
os.remove(CAT); time.sleep(1.2); grab("no-catalog")
check("the catalog deleted: still running", alive())
put_catalog(good); img = grab("catalog-back")
check("the catalog back: tiles and the side panel return", alive() and bright(img, DRAWER) > 40, bright(img, DRAWER))

def regeo():
    global geo, X, Y
    geo = dict(l.split("=") for l in sh("xdotool", "getwindowgeometry", "--shell", E).split()); X, Y = int(geo["X"]), int(geo["Y"])
shell(f"{WIN}.move_resize_frame(false, 200, 120, 980, 600); 1"); time.sleep(1.0); regeo(); img = grab("smallest")
w = int(geo["WIDTH"])
check("at the smallest size it really is that small (980 plus the frame)", w <= 1010, geo)
check("and the side panel is whole: its right edge shows", any(lum(px(img, x, 300)) > 100 for x in range(w - 60, w - 20)), [px(img, x, 300) for x in range(w - 60, w - 20, 8)])
shell(f"{WIN}.maximize(3); 1"); time.sleep(1.0); regeo(); grab("large")
check("maximized: it fills the screen", int(geo["WIDTH"]) > 1500, geo)
check("small and large sizes: still running", alive())
log = open(f"{D}/deskflow.log", errors="replace").read()
bad = [l for l in log.splitlines() if any(w in l for w in ("QLayout", "QPainter", "QWidget::", "QObject::", "Cannot", "SIGSEGV")) and "font-dirs" not in l]
check("no Qt warnings in Deskflow's log", not bad, bad[:5])

subprocess.run(["bash", "-c", f"source <({HERE}/desk.sh env); kill $(cat $DESK/deskflow.pid) 2>/dev/null"], env=base)
subprocess.run([f"{HERE}/desk.sh", "stop"], env=base, capture_output=True)
print(f"window: {sum(results)} of {len(results)} passed"); sys.exit(0 if all(results) else 1)
