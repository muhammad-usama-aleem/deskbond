#!/usr/bin/python3
"""Desktop colours on a hidden desktop (:91, a real gnome-shell, the stage hub, the Island, the dev Deskflow and the
reviewed Blur my Shell). Colours are read back from GNOME's own theme nodes, not guessed from pixels (except the Qt
window's and the corners'). Run: suite_colours.py"""
import tempfile
import datetime, json, os, re, shutil, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
base = dict(PATH=os.environ["PATH"], HOME=os.path.expanduser("~"), DESK_DISPLAY="91")
if os.environ.get("DESKFLOW_SRC"): base["DESKFLOW_SRC"] = os.environ["DESKFLOW_SRC"]  # another build than the default one
out = subprocess.run([f"{HERE}/desk.sh", "start"], env=base, capture_output=True, text=True)
if out.returncode: sys.exit(out.stdout + out.stderr)
envtext = subprocess.run(["bash", "-c", f"source <({HERE}/desk.sh env); env -0"], env=base, capture_output=True, text=True).stdout
os.environ.clear(); os.environ.update(dict(kv.split("=", 1) for kv in envtext.split("\0") if "=" in kv)); os.environ["HOME_REAL"] = base["HOME"]
from gi.repository import Gio, GLib
from PIL import Image
D, HOME, RUN = os.environ["DESK"], os.environ["HOME"], os.environ["XDG_RUNTIME_DIR"]
CONF = f"{HOME}/.var/app/org.deskflow.deskflow/config/Deskflow"; SW = f"{CONF}/extras.json"
STATUS = f"{RUN}/app/org.deskflow.deskflow/extras-status/extras.json"
STATE = f"{HOME}/.local/state/deskbond"; LOOK_DIR = f"{STATE}/look"
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "hub")); sys.dont_write_bytecode = True
import look  # the expected colours come from the same code the hub runs
results = []
VIOLET = ["b030ff"] * 4


def check(name, good, detail=""):
    results.append(bool(good)); print(f"{'pass' if good else 'FAIL'}  colours: {name}" + (f"   [{detail}]" if not good else ""), flush=True)


bus = Gio.bus_get_sync(Gio.BusType.SESSION)
def ev(js):
    ok, text = bus.call_sync("org.gnome.Shell", "/org/gnome/Shell", "org.gnome.Shell", "Eval", GLib.Variant("(s)", (f"JSON.stringify({js})",)), None, 0, 8000, None).unpack()
    if not ok: raise RuntimeError(f"{js[:80]}: {text}")
    v = json.loads(text) if text else None
    return json.loads(v) if isinstance(v, str) else v
def until(f, seconds=3.0):
    end = time.time() + seconds
    while time.time() < end:
        try:
            if f(): return True
        except (RuntimeError, GLib.Error, OSError, ValueError, KeyError, TypeError): pass
        time.sleep(0.1)
    return False
def switch(**kw):
    try: d = json.load(open(SW))
    except (OSError, ValueError): d = {"version": 1}
    d.update(kw); os.makedirs(CONF, exist_ok=True)
    open(SW + ".new", "w").write(json.dumps(d)); os.replace(SW + ".new", SW)
def sh(cmd): return subprocess.run(["bash", "-c", f"source <({HERE}/desk.sh env); {cmd}"], env=base, capture_output=True, text=True).stdout
def hub(what, tz=None): sh((f"export TZ={tz} DESKBOND_CONFIG={D}/no-place.json; " if tz else "") + f"{HERE}/hub.sh {what}")
def row(key):
    return json.load(open(STATUS))["rows"][key]["text"]
def xdo(*a): return subprocess.run(["xdotool", *map(str, a)], capture_output=True, text=True).stdout.strip()

I = 'Main.extensionManager.lookup("island@deskbond").stateObj._island'
IND = "Main.panel.statusArea[Object.keys(Main.panel.statusArea).find(k=>k.startsWith('appindicator'))]"
LOOKEXT = 'Main.extensionManager.lookup("look@deskbond")'
BLUREXT = 'Main.extensionManager.lookup("blur-my-shell@aunetx")'
QS, CAL = "Main.panel.statusArea.quickSettings.menu", "Main.panel.statusArea.dateMenu.menu"
SURFACES = {"panel": "Main.panel", "quick settings": f"{QS}.box", "calendar menu": f"{CAL}.box", "tray menu": f"{IND}.menu.box",
            "island": f"{I}.panel._back"}
WANT = {"panel": "panel", "quick settings": "menu", "calendar menu": "menu", "tray menu": "menu", "island": "island"}
DOCKS = ["Main.overview.dash._background",
         "Main.extensionManager.lookup('ubuntu-dock@ubuntu.com')?.stateObj?.dockManager?._allDocks?.[0]?.dash?._background"]
def bg(js): return ev(f"(a=>{{if(!a)return null;const c=a.get_theme_node().get_background_color();return [c.red,c.green,c.blue,c.alpha]}})({js})")
def shape(js):
    return ev(f"(a=>{{const n=a.get_theme_node(),s=n.get_box_shadow();return [n.get_border_radius(0),n.get_border_radius(2),n.get_border_width(0),"
              f"s?[s.xoffset,s.yoffset,s.blur,s.spread,s.inset]:null]}})({js})")
def colours(): return {k: bg(js) for k, js in SURFACES.items()}
FRAMES = {k: SURFACES[k].replace(".box", "._boxPointer") for k in ("quick settings", "calendar menu", "tray menu")}
def frame(js):  # a menu's outer frame: its own background and the colour it paints around the menu
    return ev(f"(a=>{{const n=a.get_theme_node(),[ok,c]=n.lookup_color('-arrow-background-color',false),b=n.get_background_color();"
              f"return [b.alpha, ok?c.alpha:0]}})({js})")
def frames(): return {k: frame(js) for k, js in FRAMES.items()}

# ---- blur: what Blur my Shell is doing, read from GNOME ----
def blur_state(): return ev(f"{BLUREXT}?.state ?? 0")
# Blur my Shell's own actors, but not its empty holder for static blur (we use dynamic blur only)
BMS_NAMES = ("(()=>{const out=new Set();const w=a=>{if((a.name||'').startsWith('bms-')&&!(a.name==='bms-shared-backgrounds'&&!a.get_n_children()))"
             "out.add(a.name);a.get_children().forEach(w)};w(global.stage);return [...out]})()")
def panel_blurred():
    return ev("(()=>{let f=false;const w=a=>{if(a.name==='bms-panel-blurred-widget'&&a.visible&&a.mapped)f=true;a.get_children().forEach(w)};w(global.stage);return f})()")
def menu_blurred(menu):
    ev(f"({menu}.open(false),1)"); time.sleep(1.0)
    got = ev(f"{menu}.box.has_style_class_name('bms-popup-blurred')"); ev(f"({menu}.close(false),1)"); time.sleep(0.3)
    return got
def island_blurred():
    show_tab("calendar"); time.sleep(0.6); got = ev(f"{I}.panel._back.has_style_class_name('bms-popup-blurred')"); close_island()
    return got
def blur_is(bar, menus):
    """Blur my Shell on exactly when something is frosted: the top bar's blur and the menus' (with the Island's)."""
    if not bar and not menus:
        return until(lambda: blur_state() != 1 and not [n for n in ev(BMS_NAMES)], 5)
    return until(lambda: blur_state() == 1 and panel_blurred() == bar, 6) and menu_blurred(QS) == menus and island_blurred() == menus
def bms(child, key): return gget(f"{look.BLUR_SCHEMA}.{child}", key, f"{HERE}/addons/blur-my-shell/schemas")

# ---- corners: a striped sheet behind, so any blur or paint outside a rounded corner shows (it greys the stripes) ----
STRIPES = ("(()=>{const C=imports.gi.Clutter,g=global.window_group,W=global.stage.width,H=global.stage.height;"
           "const b=new C.Actor({name:'cornerTestBack',width:W,height:H,background_color:new C.Color({red:0,green:0,blue:0,alpha:255})});"
           "for(let x=0;x<W;x+=6)b.add_child(new C.Actor({x,width:3,height:H,background_color:new C.Color({red:255,green:255,blue:255,alpha:255})}));"
           "g.add_child(b);return 1})()")
NO_STRIPES = "(global.window_group.get_children().filter(a=>a.name==='cornerTestBack').forEach(a=>a.destroy()),1)"
def corner_pixels(js):
    x, y, w, h = ev(f"(a=>{{const [x,y]=a.get_transformed_position(),[w,h]=a.get_transformed_size();return [x,y,w,h].map(Math.round)}})({js})")
    img = shot()
    return [img.getpixel(p) for p in ((x + 1, y + h - 2), (x + 2, y + h - 2), (x + w - 2, y + h - 2), (x + w - 3, y + h - 2))]
def corners():
    """The screen just outside quick settings' and the Island's rounded bottom corners."""
    ev(STRIPES); ev(f"({QS}.open(false),1)"); time.sleep(1.2)
    qs = corner_pixels(f"{QS}.box"); ev(f"({QS}.close(false),1)"); time.sleep(0.3)
    show_tab("calendar"); time.sleep(1.0); isl = corner_pixels(f"{I}.panel._back"); close_island()
    ev(NO_STRIPES); time.sleep(0.3)
    return qs + isl
def corners_same(now, before):  # the menus' own shadows move a few levels; blur or paint would grey a stripe by far more
    return all(max(abs(a - b) for a, b in zip(p, q)) <= 16 for p, q in zip(now, before))

def accent(): return ev(f"{I}.panel.accent")
def rgba(text):
    rgb, a = (look.rgb(text[1:]), 1.0) if text.startswith("#") else (
        tuple(int(v) for v in re.findall(r"[\d.]+", text)[:3]), float(re.findall(r"[\d.]+", text)[3]))
    return [*rgb, round(a * 255)]
def expect(pal): return {k: rgba(pal[WANT[k]]) for k in SURFACES}
DAYS = """(root => { const out = {};
  const walk = a => { const c = a.style_class || '';
    if (/\\bcalendar-day\\b/.test(c) && !c.includes('heading')) {
      const k = c.includes('calendar-today') ? 'today' : c.includes('calendar-other-month') ? 'other' : c.includes('calendar-weekend') ? 'weekend' : 'day';
      if (!out[k]) { const n = a.get_theme_node(), f = n.get_foreground_color(), b = n.get_background_color();
        out[k] = [[f.red, f.green, f.blue, f.alpha], [b.red, b.green, b.blue, b.alpha]]; } }
    for (const ch of a.get_children()) walk(ch); };
  walk(root); return out; })"""
def days(where):
    """One day of each kind (an ordinary day, a weekend, another month's, today): [text colour, background]."""
    if where == "island":
        show_tab("calendar"); got = ev(f"{DAYS}({I}.panel._tabs.get('calendar')._calendar)"); close_island()
    else:
        ev(f"({CAL}.open(false),1)"); time.sleep(0.6)
        got = ev(f"{DAYS}({CAL}.box)"); ev(f"({CAL}.close(false),1)"); time.sleep(0.3)
    return got
def days_right(got, pal, where):
    """Ordinary days in the text colour, weekends and other months' days dimmed, today white on the selection colour."""
    want = {"day": rgba(pal["text"]), "weekend": rgba(pal["dim"]), "other": rgba(pal["dim"]), "today": rgba(pal["on_select"])}
    back = rgba(pal["hover"]) if where == "island" else [0, 0, 0, 0]
    return set(got) == set(want) and all(near(got[k][0], want[k]) for k in want) and near(got["today"][1], rgba(pal["select"])) \
        and all(near(got[k][1], back) for k in ("day", "weekend", "other"))
def near(a, b): return a is not None and b is not None and all(abs(x - y) <= 1 for x, y in zip(a, b))
def matches(want, got=None, only=None):
    got = got or colours()
    return all(near(got[k], want[k]) for k in (only or want))
def rgbtext(hex_): r, g, b = look.rgb(hex_.lstrip("#")); return f"rgb({r}, {g}, {b})"
# Settings only through fresh gsettings processes: this one never runs a main loop, so its own copy of the shared
# settings file goes stale, and writing from it would put back old values of every key (GNOME's add-on list too).
def gget(schema, key, schemadir=None):
    return sh(f"gsettings {'--schemadir ' + schemadir if schemadir else ''} get {schema} {key}").strip()
def gset(schema, key, value): sh(f"gsettings set {schema} {key} {json.dumps(value)}")
def settings():
    return {k: gget(schema, k) for schema, keys in (("org.gnome.desktop.interface", ("gtk-theme", "icon-theme", "color-scheme")),
                                                    ("org.gnome.desktop.background", ("picture-uri", "picture-uri-dark", "picture-options")))
            for k in keys}
def island_colours():
    """Where the Island writes its accent itself: the calendar's weekday, health's meters, the timer, the pill."""
    return ev(f"(i=>[i.panel._tabs.get('calendar')?._weekday.style, i.panel._tabs.get('health')?._rows[0].meter._fill.style,"
              f"i.panel._tabs.get('timer')?._meter._fill.style, i.pill._left.style])({I})")
def lighter(hex_): return "rgb(" + ", ".join(str(int((v + 255) / 2 + 0.5)) for v in look.rgb(hex_.lstrip("#"))) + ")"  # as JS Math.round
def deeper(hex_): return "rgb(" + ", ".join(str(int(v / 2 + 0.5)) for v in look.rgb(hex_.lstrip("#"))) + ")"
def island_follows(acc, light_bar=False):
    """The pill's countdown is lighter than the accent on a dark bar, deeper on a light one."""
    cal, health, timer, pill = island_colours()
    want = rgbtext(acc)
    return all(want in (s or "") for s in (cal, health, timer)) and (deeper(acc) if light_bar else lighter(acc)) in (pill or "")
def show_tab(name):
    if not ev(f"{I}.panel.open"):
        x, y = ev(f"(a=>{{const [x,y]=a.get_transformed_position(),[w,h]=a.get_transformed_size();return [Math.round(x+w/2),Math.round(y+h/2)]}})({I}.pill.actor)")
        xdo("mousemove", 300, 600); time.sleep(0.15); xdo("mousemove", x, y); until(lambda: ev(f"{I}.panel.open"), 3)
    ev(f"({I}.panel.show('{name}'),1)"); time.sleep(0.3)
def close_island(): xdo("mousemove", 300, 900); until(lambda: not ev(f"{I}.panel.open"), 3)
def shot():
    p = f"{D}/s.png"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "x11grab", "-draw_mouse", "0", "-video_size", "1920x1080", "-i", os.environ["DISPLAY"], "-frames:v", "1", p], check=True)
    return Image.open(p).convert("RGB")
def share_near(img, hex_):
    want = look.rgb(hex_.lstrip("#")); px = list(img.getdata())
    return sum(1 for p in px if all(abs(a - b) <= 3 for a, b in zip(p, want))) / len(px)
DOCK_REBUILD = []  # Ubuntu Dock's own warnings while it rebuilds itself (see errors())
def errors():
    """Errors in GNOME's and the service's logs. Ubuntu Dock's three-line warning about styling its old widget while it
    rebuilds itself is noted, not counted: on the hidden desktop it shows on the first restart after add-ons were switched
    off and on inside GNOME (GNOME then re-enables every add-on loaded after them), with or without the desktop colours."""
    bad, follow = [], 0
    for name in ("shell.log", "hub.log"):
        for line in open(f"{D}/{name}", errors="replace"):
            if "DashToDock" in line and "not in the stage" in line:
                DOCK_REBUILD.append(line.strip()[:120]); follow = 2; continue
            if follow and "GLib-GObject-CRITICAL" in line and ("invalid (NULL) pointer instance" in line or "g_signal_connect_object" in line):
                follow -= 1; continue
            if any(w in line for w in ("JS ERROR", "Traceback", "Clutter-CRITICAL", "St-CRITICAL", "GLib-CRITICAL", "Gjs-CRITICAL",
                                       "GObject-CRITICAL", "already disposed", "desktop colours: the styles", "blur:")): bad.append(line.strip()[:200])
    return bad
def bar_text_now():
    """The colour and shadow of the top bar's clock, as GNOME draws them."""
    return ev("(a=>{const n=a.get_theme_node(),f=n.get_foreground_color(),s=n.get_text_shadow();"
              "return [[f.red,f.green,f.blue],s?[s.color.red,s.color.green,s.color.blue,s.color.alpha]:null]})(Main.panel.statusArea.dateMenu._clockDisplay)")

# ---- wallpapers made for the test ----
def wallpaper(name, draw):
    path = f"{D}/{name}.png"; im = Image.new("RGB", (1920, 1080), (0, 0, 0)); draw(im); im.save(path); return path
def set_wallpaper(path):
    gset("org.gnome.desktop.background", "picture-uri", f"file://{path}"); gset("org.gnome.desktop.background", "picture-uri-dark", f"file://{path}")

WALK = """((root, seed) => { const St = imports.gi.St, out = [];
  const walk = (a, stack) => {
    if (!a.visible) return;
    let s = stack;
    if (a instanceof St.Widget) {
      const n = a.get_theme_node(), c = n.get_background_color();
      if (c.alpha > 0) s = [...stack, [c.red, c.green, c.blue, c.alpha / 255]];
      const isText = (a instanceof St.Label && a.text && a.text.trim()) || (a instanceof St.Button && a.label && a.label.trim() && !a.get_children().some(c => c instanceof St.Label));
      const isIcon = a instanceof St.Icon && (a.icon_name || '').endsWith('-symbolic');
      if ((isText || isIcon) && s.length && a.opacity > 0) {
        let [r, g, b] = s[0];
        for (const [cr, cg, cb, ca] of s.slice(1)) { r = cr * ca + r * (1 - ca); g = cg * ca + g * (1 - ca); b = cb * ca + b * (1 - ca); }
        const f = n.get_foreground_color();
        out.push([isText ? (a.text ?? a.label).slice(0, 28) : 'icon ' + a.icon_name, a.style_class || a.get_parent()?.style_class || '',
                  [f.red, f.green, f.blue, f.alpha * a.opacity / 255 / 255], [r, g, b].map(Math.round)]);
      }
    }
    for (const c of a.get_children()) walk(c, s);
  };
  const above = [];  // what lies behind the root: its parents' colours (a menu's colour is on its frame)
  for (let p = root.get_parent(); p; p = p.get_parent())
    if (p instanceof St.Widget) { const c = p.get_theme_node().get_background_color(); if (c.alpha > 0) above.unshift([c.red, c.green, c.blue, c.alpha / 255]); }
  walk(root, seed ? [seed] : above); return out; })"""
PAINTED = """(root => { const St = imports.gi.St, out = [];
  const walk = a => { if (!a.visible) return;
    if (a instanceof St.Widget) { const [w, h] = a.get_size(), c = a.get_theme_node().get_background_color();
      if (w > 4 && h > 4 && c.alpha > 80) out.push([a.style_class || a.name || a.constructor.name, [c.red, c.green, c.blue, c.alpha]]); }
    for (const ch of a.get_children()) walk(ch); };
  walk(root); return out; })"""
def painted():
    """Every visible painted background (bigger than a dot) on the top bar, the menus and each Island tab: (where, class, rgba)."""
    out = [("top bar", *r) for r in ev(f"{PAINTED}(Main.panel)")]
    for name, menu in (("quick settings", QS), ("calendar", CAL), ("tray menu", f"{IND}.menu")):
        ev(f"({menu}.open(false),1)"); time.sleep(0.8); out += [(name, *r) for r in ev(f"{PAINTED}({menu}.box)")]; ev(f"({menu}.close(false),1)"); time.sleep(0.3)
    for tab in ("calendar", "music", "laptops", "shelf", "timer", "health", "clipboard", "notes", "lights"):
        show_tab(tab); time.sleep(0.3); out += [(f"island {tab}", *r) for r in ev(f"{PAINTED}({I}.panel.actor)")]
    close_island()
    return out
def readability():
    """Every visible label and symbolic icon of the top bar, quick settings, the calendar, the tray menu and each Island
    tab: (where, text, class) -> contrast against what is really behind it (its own and its parents' colours)."""
    found = {}
    def add(where, js, seed=None):
        for text, cls, fg, under in ev(f"{WALK}({js}, {json.dumps(seed)})"):
            *rgb, a = fg
            found[(where, text, cls)] = look.contrast(look.hexa(c * a + b * (1 - a) for c, b in zip(rgb, under)), look.hexa(under))
    add("top bar", "Main.panel")
    for name, menu in (("quick settings", QS), ("calendar", CAL)):
        ev(f"({menu}.open(false),1)"); time.sleep(0.8); add(name, f"{menu}.box"); ev(f"({menu}.close(false),1)"); time.sleep(0.3)
    ev(f"(()=>{{const m={IND}.menu;m.open(false);const ex=m._getMenuItems().find(i=>i.label&&i.label.text=='Features');ex.setSubmenuShown(true);"
       "const d=ex.menu._getMenuItems().find(i=>i.label&&i.label.text=='Desktop colours');if(d)d.setSubmenuShown(true);return 1})()"); time.sleep(0.8)
    add("tray menu", f"{IND}.menu.box"); ev(f"({IND}.menu.close(false),1)"); time.sleep(0.3)
    for tab in ("calendar", "music", "laptops", "shelf", "timer", "health", "clipboard", "notes", "lights"):
        show_tab(tab); time.sleep(0.3)
        add(f"island {tab}", f"{I}.panel.actor", ev(f"(c=>[c.red,c.green,c.blue,c.alpha/255])({I}.panel._back.get_theme_node().get_background_color())"))
    close_island()
    return found
def tz_at(hour):
    """A time zone in which it is now about `hour` o'clock (the hub's clock follows TZ)."""
    off = (hour - datetime.datetime.now(datetime.timezone.utc).hour + 12) % 24 - 12
    return f"Etc/GMT{'-' if off >= 0 else '+'}{abs(off)}"


def run():
    os.makedirs(STATE, exist_ok=True)
    json.dump({"look": {"colors": VIOLET, "effect": "steady", "speed": 5, "brightness": 100}}, open(f"{STATE}/lights.json", "w"))
    switch(lights=True, island=True, island_tab_calendar=True, island_tab_health=True, island_tab_timer=True, island_tab_lights=True,
           look=False, look_style="dark", look_colour="keyboard", look_bar="frosted", look_glass="frosted", look_tint=False,
           look_shell=True, look_island=True, look_extras=True)
    hub("start")
    check("the hub and the Island start", until(lambda: ev(f"{I}.hub.connected"), 10))
    win = sh(f"{HERE}/open-window.sh").strip().splitlines()  # starts the dev Deskflow (its tray menu) and opens Extras
    check("Deskflow's tray icon and its Extras window are there", until(lambda: ev(f"{IND} ? 1 : 0"), 15) and win, win)
    for tab in ("calendar", "health", "timer"): show_tab(tab)
    close_island()
    check("Blur my Shell is there for GNOME but off, and nothing is blurred",
          ev(f"{BLUREXT} ? 1 : 0") == 1 and blur_state() != 1 and not ev(BMS_NAMES), [blur_state(), ev(BMS_NAMES)])
    before, before_acc = colours(), accent()
    before_shape = {k: shape(SURFACES[k]) for k in ("quick settings", "calendar menu", "tray menu", "island")}
    before_docks, before_settings = [bg(js) for js in DOCKS], settings()
    before_frames, before_corners = frames(), corners()
    before_days = {w: days(w) for w in ("clock", "island")}
    check("off: both calendars dim weekends and other months' days (as GNOME does)",
          all(before_days[w]["weekend"][0] != before_days[w]["day"][0] and before_days[w]["other"][0] != before_days[w]["day"][0]
              for w in before_days), before_days)
    check("off: GNOME's own colours, and our add-on isn't running", until(lambda: ev(f"{LOOKEXT}?.state ?? 0") != 1, 3) and before["panel"] is not None, ev(f"{LOOKEXT}?.state ?? 0"))

    # ---- on: Dark, the keyboard's violet, frosted top bar and menus ----
    pal = look.palette("dark", "keyboard", "frosted", "frosted", VIOLET); want = expect(pal)
    t = time.time(); switch(look=True)
    check("switched on: top bar, menus, tray menu and Island take the colours and see-through", until(lambda: matches(want), 6), [colours(), want])
    check(f"…within a few seconds the first time ({time.time() - t:.1f} s, GNOME starts the add-on)", time.time() - t < 6)
    check("Extras says what is on", until(lambda: row("look") == "On: Dark, keyboard-colour accent, frosted top bar and menus", 3), row("look"))
    check("Blur my Shell comes on: the top bar, quick settings and the Island are blurred", blur_is(True, True),
          [blur_state(), panel_blurred(), ev(BMS_NAMES)])
    left = [n for n in ev(BMS_NAMES) if not n.startswith(("bms-panel-", "bms-popup-"))]
    check("…and nothing else is (no overview, dock, lock screen or window blur)", not left, left)
    sets = {k: bms(k, "blur") for k in ("overview", "appfolder", "dash-to-dock", "applications", "screenshot", "lockscreen", "window-list")}
    sets.update({f"panel {k}": bms("panel", k) for k in ("static-blur", "override-background")}, popup=bms("popup", "override-background"))
    check("its settings: the dock, overview, lock screen and app windows off, dynamic blur, our own colours",
          set(sets.values()) == {"false"} and bms("popup", "pipeline") == f"'{look.PIPELINE}'", sets)
    check("the Island's own accents follow at once (weekday, meters, timer, pill)", until(lambda: accent() == rgbtext(pal["accent"]) and island_follows(pal["accent"]), 3), [accent(), island_colours()])
    check("menu and Island corners, borders and shadows are exactly GNOME's own, blur or not",
          {k: shape(SURFACES[k]) for k in before_shape} == before_shape, [{k: shape(SURFACES[k]) for k in before_shape}, before_shape])
    check("the menus' outer frames stay clear, as with the look off", frames() == before_frames, [frames(), before_frames])
    now = corners()
    check("blurred quick settings and Island: their rounded corners still show the stripes behind sharp (no square of blur)",
          corners_same(now, before_corners), [now, before_corners])
    for where in ("clock", "island"):
        got = days(where)
        check(f"{where} calendar: days in the text colour, weekends and other months' days dimmed, today white on the selection colour",
              days_right(got, pal, where), [got, pal["text"], pal["dim"], pal["select"]])
    check("the dock is untouched", [bg(js) for js in DOCKS] == before_docks, [[bg(js) for js in DOCKS], before_docks])
    check("app themes and the wallpaper settings are untouched", settings() == before_settings)

    # ---- every appearance, accent and glass switches live, and the blur follows ----
    for style, colour, bar, menus in (("light", "blue", "frosted", "frosted"), ("dark", "green", "solid", "solid"),
                                      ("light", "pink", "solid", "frosted"), ("dark", "keyboard", "frosted", "solid"),
                                      ("light", "graphite", "frosted", "frosted"), ("dark", "yellow", "solid", "frosted")):
        pal = look.palette(style, colour, bar, menus, VIOLET); want = expect(pal)
        t = time.time(); switch(look_style=style, look_colour=colour, look_bar=bar, look_glass=menus)
        good = until(lambda: matches(want), 3)
        name = f"{style}, {colour}, top bar {bar}, menus {menus}"
        check(f"{name}: every surface within 2 s ({time.time() - t:.1f} s)", good and time.time() - t < 2.5, [colours(), want])
        check(f"{name}: the Island's accents too", until(lambda: island_follows(pal["accent"], style == "light"), 2), [island_colours(), pal["accent"]])
        check(f"{name}: blur exactly where frosted", blur_is(bar == "frosted", menus == "frosted"), [blur_state(), panel_blurred()])
    pal = look.palette("light", "yellow", "solid", "solid", VIOLET); switch(look_style="light", look_colour="yellow", look_bar="solid", look_glass="solid")
    until(lambda: matches(expect(pal)), 3); got = {w: days(w) for w in ("clock", "island")}
    check("Light with yellow: today's number is white on a deepened yellow in both calendars (Yaru forces white)",
          all(days_right(got[w], pal, w) for w in got) and look.contrast(pal["select"], "#ffffff") >= 4.5, got)
    check("still the same shapes after all that", {k: shape(SURFACES[k]) for k in before_shape} == before_shape)
    old = sorted(os.listdir(LOOK_DIR))
    check("only the stylesheet and the two current switch pictures are kept", len([f for f in old if f.endswith(".svg")]) == 2 and "shell.css" in old, old)

    # ---- the keyboard's colour, live ----
    switch(look_style="dark", look_colour="keyboard", look_bar="frosted", look_glass="frosted")
    until(lambda: accent() == rgbtext(look.palette("dark", "keyboard", "frosted", "frosted", VIOLET)["accent"]), 3)
    show_tab("lights"); time.sleep(0.5)
    ev(f"({I}.panel._tabs.get('lights')._send({{colors: ['12ab34','12ab34','12ab34','12ab34'], effect: 'steady'}}),1)")
    green = look.palette("dark", "keyboard", "frosted", "frosted", ["12ab34"] * 4)["accent"]
    check("a new keyboard colour in the Lights tab: the desktop follows", until(lambda: accent() == rgbtext(green), 4), [accent(), green])
    ev(f"({I}.panel._tabs.get('lights')._send({{colors: {json.dumps(VIOLET)}, effect: 'steady'}}),1)"); close_island()
    until(lambda: accent() == rgbtext(look.palette("dark", "keyboard", "frosted", "frosted", VIOLET)["accent"]), 4)
    switch(lights=False)
    check("keyboard light off: blue, and Extras says why", until(lambda: accent() == rgbtext("0a84ff") and "keyboard light" in row("look"), 4), [accent(), row("look")])
    switch(lights=True)
    check("…and back to violet when it's on", until(lambda: accent() == rgbtext(look.palette("dark", "keyboard", "frosted", "frosted", VIOLET)["accent"]), 4), accent())
    pal = look.palette("dark", "keyboard", "frosted", "frosted", VIOLET); want = expect(pal)

    # ---- each part on its own ----
    switch(look_shell=False)
    check("top bar off: it and the menus go back to GNOME's, the Island keeps its colours",
          until(lambda: matches(before, only=["panel", "quick settings", "calendar menu", "tray menu"]) and matches(want, only=["island"]), 3), colours())
    check("…and Extras says Off for it", until(lambda: row("look_shell") == "Off", 3), row("look_shell"))
    check("top bar off: no top bar blur, the Island still blurred (as a menu)", until(lambda: blur_state() == 1 and not panel_blurred(), 5) and island_blurred(),
          [blur_state(), panel_blurred()])
    check("top bar off: the Island's own accents stay, the pill's countdown is light again on GNOME's dark bar",
          until(lambda: accent() == rgbtext(pal["accent"]) and island_follows(pal["accent"]), 3), [accent(), island_colours()])
    check("top bar off: the clock's calendar is GNOME's again, the Island's calendar keeps its colours",
          days("clock") == before_days["clock"] and days_right(days("island"), pal, "island"), [days("clock"), before_days["clock"]])
    switch(look_shell=True, look_island=False)
    check("Island off: only the Island goes back", until(lambda: matches(before, only=["island"]) and matches(want, only=["panel", "quick settings", "tray menu"]), 3), colours())
    check("Island off: the Island's accent is the theme's own again (the menus keep theirs)",
          until(lambda: accent() == before_acc, 3) and bg(f"{QS}.box") is not None, [accent(), before_acc])
    check("Island off: the Island's calendar is GNOME's again, the clock's keeps its colours",
          days("island") == before_days["island"] and days_right(days("clock"), pal, "clock"), [days("island"), before_days["island"]])
    switch(look_shell=False)
    check("both off: the add-ons stop and everything is GNOME's again",
          until(lambda: ev(f"{LOOKEXT}.state") != 1 and matches(before), 4) and blur_is(False, False), [ev(f"{LOOKEXT}.state"), blur_state(), colours()])
    check("…and the Island's accent is the theme's own again", until(lambda: accent() == before_acc, 3), [accent(), before_acc])
    switch(look_shell=True, look_island=True)
    check("both back on, blur too", until(lambda: matches(want), 5) and blur_is(True, True), colours())

    # ---- the clear top bar ----
    black = wallpaper("black", lambda im: None)
    white = wallpaper("white", lambda im: im.paste((255, 255, 255), (0, 0, 1920, 1080)))
    halves = wallpaper("halves", lambda im: im.paste((255, 255, 255), (0, 0, 960, 1080)))
    set_wallpaper(black); switch(look_bar="clear")
    check("clear over a black wallpaper: no bar background, white text with a soft dark shadow",
          until(lambda: bg("Main.panel")[3] == 0 and bar_text_now()[0] == [255, 255, 255] and bar_text_now()[1] is not None, 8),
          [bg("Main.panel"), bar_text_now()])
    check("…no top bar blur (nothing to blur behind), menus still blurred", until(lambda: blur_state() == 1 and not panel_blurred(), 5) and menu_blurred(QS))
    check("…and Extras says clear", until(lambda: "clear top bar, frosted menus" in row("look"), 3), row("look"))
    set_wallpaper(white)
    check("a white wallpaper: the text turns near-black, its shadow light", until(lambda: bar_text_now()[0] == list(look.rgb("1d1d1f")), 8), bar_text_now())
    set_wallpaper(halves)
    check("half white, half black: too busy for clear, so frosted, and Extras says why",
          until(lambda: bg("Main.panel")[3] > 0 and "too busy" in row("look"), 8) and until(panel_blurred, 5), [bg("Main.panel"), row("look")])
    set_wallpaper(f"{D}/missing.png")
    check("a missing wallpaper: frosted, and Extras says it can't be read", until(lambda: "can't be read" in row("look"), 8), row("look"))

    # ---- the wallpaper tint ----
    red = wallpaper("red", lambda im: im.paste((200, 30, 30), (0, 0, 1920, 1080)))
    bluewall = wallpaper("blue", lambda im: im.paste((30, 40, 220), (0, 0, 1920, 1080)))
    switch(look_bar="frosted", look_tint=True); set_wallpaper(red)
    pal = look.palette("dark", "keyboard", "frosted", "frosted", VIOLET, wall=(200, 30, 30))
    check("tint on, a red wallpaper: every surface takes a little red, and Extras says so",
          until(lambda: matches(expect(pal)), 8) and until(lambda: row("look_tint") == "On" and "wallpaper tint" in row("look"), 3),
          [colours(), expect(pal), row("look_tint")])
    set_wallpaper(bluewall); pal = look.palette("dark", "keyboard", "frosted", "frosted", VIOLET, wall=(30, 40, 220))
    check("a new wallpaper, blue: the tint follows", until(lambda: matches(expect(pal)), 8), [colours(), expect(pal)])
    switch(look_tint=False); pal = look.palette("dark", "keyboard", "frosted", "frosted", VIOLET); want = expect(pal)
    check("tint off: plain colours again", until(lambda: matches(want), 4) and until(lambda: row("look_tint") == "Off", 3), colours())
    sh(f"gsettings set org.gnome.desktop.background picture-uri {before_settings['picture-uri']}; "
       f"gsettings set org.gnome.desktop.background picture-uri-dark {before_settings['picture-uri-dark']}")

    # ---- Auto: Light by day (the hub's clock follows its time zone) ----
    switch(look_style="auto")
    # No position: the sun is up from 6 to 18 on whatever clock it gets, also when the test runs at night.
    c = json.load(open(f"{HERE}/config.json")); json.dump({k: v for k, v in c.items() if k not in ("latitude", "longitude")}, open(f"{D}/no-place.json", "w"))
    for hour, style in ((12, "light"), (0, "dark")):
        hub("stop"); hub("start", tz_at(hour))
        p = look.palette(style, "keyboard", "frosted", "frosted", VIOLET)
        check(f"Auto at about {hour:02d}:00: {style}, and Extras says so",
              until(lambda: matches(expect(p)), 10) and until(lambda: f"Auto ({style} now)" in row("look"), 5), [row("look"), colours()])
    hub("stop"); hub("start"); switch(look_style="dark")
    until(lambda: matches(want), 8)

    # ---- Deskbond's window (Qt) ----
    geo = dict(l.split("=") for l in xdo("getwindowgeometry", "--shell", win[-1]).split()) if win else {}
    if geo:
        X, Y, W, H = (int(geo[k]) for k in ("X", "Y", "WIDTH", "HEIGHT"))
        crop = lambda: shot().crop((X, Y, X + W, Y + H))
        switch(look_style="light"); light = look.STYLES["light"]["extras"]["bg"]
        check("Deskbond's window takes Light", until(lambda: share_near(crop(), light) > 0.1, 5), f"{share_near(crop(), light):.2f}")  # (more tiles now cover its background)
        switch(look_extras=False)
        check("Extras window off: it goes back to its own colours", until(lambda: share_near(crop(), light) < 0.02, 5), f"{share_near(crop(), light):.2f}")
        switch(look_extras=True, look_style="dark"); dark = look.STYLES["dark"]["extras"]["bg"]
        check("…and on again, Dark", until(lambda: share_near(crop(), dark) > 0.1, 5), f"{share_near(crop(), dark):.2f}")  # (as Light: more rows now)
        xdo("windowclose", win[-1])
    else:
        check("Deskbond's window opens", False, win)

    # ---- master off and on ----
    switch(look=False)
    check("master off: everything is GNOME's again, Blur my Shell off and nothing blurred",
          until(lambda: matches(before) and accent() == before_acc, 4) and blur_is(False, False), [colours(), blur_state()])
    check("…and each part says it waits for the master", until(lambda: all(row(k) == "On, but desktop colours are off" for k in look.COLOUR_PARTS), 3), [row(k) for k in look.COLOUR_PARTS])
    now = corners()
    check("…and the corners show the stripes exactly as before", corners_same(now, before_corners), [now, before_corners])
    switch(look=True)
    check("master on: all back, blur too", until(lambda: matches(want), 5) and blur_is(True, True), colours())

    # ---- every label and icon stays readable ----
    bus.call_sync("org.freedesktop.Notifications", "/org/freedesktop/Notifications", "org.freedesktop.Notifications", "Notify",
                  GLib.Variant("(susssasa{sv}i)", ("Test", 0, "", "A test message", "Its body text, a little longer, to check it reads", [], {}, -1)),
                  None, 0, 5000, None)  # as an app sends it (GNOME's own Main.notify ones vanish after their banner)
    xdo("mousemove", 600, 700); time.sleep(5)
    switch(look=False); until(lambda: matches(before), 4); time.sleep(0.5)
    own = readability(); own.update(readability())  # twice: a menu built on first opening is complete the second time
    weak_own = {k for k, v in own.items() if v < 3}
    areas = {}
    for k in own: areas[k[0]] = areas.get(k[0], 0) + 1
    seen_msg, seen_hint = any("test message" in k[1] for k in own), sum("hint-text" in k[2] for k in own)
    check(f"GNOME's own colours: {len(own)} labels and icons found (top bar, menus, calendar with a message, tray, 9 Island tabs)",
          len(own) > 200 and seen_msg and seen_hint >= 3 and len(areas) == 13, [len(own), seen_msg, seen_hint, areas])
    for style, colour, glass in (("dark", "keyboard", "frosted"), ("dark", "graphite", "solid"), ("light", "blue", "frosted"),
                                 ("light", "blue", "solid"), ("light", "yellow", "frosted"), ("dark", "orange", "frosted")):
        pal = look.palette(style, colour, glass, glass, VIOLET); switch(look=True, look_style=style, look_colour=colour, look_bar=glass, look_glass=glass)
        until(lambda: matches(expect(pal)), 5); time.sleep(0.5)
        got = readability(); weak = {k: round(v, 2) for k, v in got.items() if v < 3 and k not in weak_own}
        check(f"{style}, {colour}, {glass}: all {len(got)} labels and icons readable (3:1 or better)", not weak and len(got) > 200,
              sorted(weak.items(), key=lambda kv: kv[1])[:5])
    # Light shows any patch still in GNOME's dark colours: only the accent, its selection, the workspace dots and keyboard colours may be dark
    pal = look.palette("light", "blue", "solid", "solid", VIOLET); switch(look_style="light", look_colour="blue", look_bar="solid", look_glass="solid")
    until(lambda: matches(expect(pal)), 5); time.sleep(0.5)
    ok_dark = {tuple(look.rgb(pal[k][1:])) for k in ("accent", "select", "select_hover", "panel_text")}
    left = [(w, cls, c[:3]) for w, cls, c in painted() if (0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]) / 255 < 0.45
            and tuple(c[:3]) not in ok_dark and not re.search(r"island-(zone|swatch)", cls)]
    check("Light: no dark patch of GNOME's colours is left anywhere (top bar, menus, every Island tab)", not left, left[:5])
    for shell, island in ((False, True), (True, False)):  # one part alone must colour everything it touches
        pal = look.palette("light", "blue", "solid", "solid", VIOLET); switch(look_shell=shell, look_island=island)
        until(lambda: matches(expect(pal), only=["island"] if island else ["panel"]), 5); time.sleep(0.5)
        got = readability(); weak = {k: round(v, 2) for k, v in got.items() if v < 3 and k not in weak_own}
        check(f"Light with only the {'Island' if island else 'top bar and menus'} part on: all {len(got)} labels and icons readable",
              not weak and len(got) > 200, sorted(weak.items(), key=lambda kv: kv[1])[:5])
    switch(look_shell=True, look_island=True, look_style="dark", look_colour="keyboard", look_bar="frosted", look_glass="frosted")
    pal = look.palette("dark", "keyboard", "frosted", "frosted", VIOLET); want = expect(pal)
    until(lambda: matches(want), 5)

    # ---- trouble ----
    ev(f"(Main.extensionManager.disableExtension('look@deskbond'),1)")
    check("the add-on switched off elsewhere: its styles go with it", until(lambda: matches(before, only=["panel", "island"]), 3), colours())
    time.sleep(1); print(f"      (Extras then says: {row('look_shell')!r})")
    ev(f"(Main.extensionManager.enableExtension('look@deskbond'),1)")
    check("…and come back when it's on again", until(lambda: matches(want), 4), colours())
    ev(f"(Main.extensionManager.disableExtension('blur-my-shell@aunetx'),1)")
    check("Blur my Shell switched off in an extensions app: the blur goes, the colours stay, and Extras says so",
          until(lambda: not ev(BMS_NAMES), 4) and matches(want) and until(lambda: "disabled in the Extensions app" in row("look"), 4), [ev(BMS_NAMES), row("look")])
    switch(look_colour="green"); time.sleep(2)
    check("…the service leaves it off (it was the user's choice)", blur_state() != 1, blur_state())
    switch(look_colour="keyboard")
    ev(f"(Main.extensionManager.enableExtension('blur-my-shell@aunetx'),1)")
    check("…and switched on there again: the blur is back", blur_is(True, True), blur_state())
    shutil.rmtree(LOOK_DIR); time.sleep(1)
    check("the folder deleted: the colours stay", matches(want), colours())
    pal = look.palette("dark", "orange", "frosted", "frosted", VIOLET); want = expect(pal); switch(look_colour="orange")
    check("…and the next change still arrives (the new folder is watched)", until(lambda: matches(want) and accent() == rgbtext(pal["accent"]), 4), [colours(), want])
    os.unlink(f"{LOOK_DIR}/shell.css"); time.sleep(1)
    check("the stylesheet deleted: the colours stay", matches(want), colours())
    pal = look.palette("dark", "purple", "frosted", "frosted", VIOLET); want = expect(pal); switch(look_colour="purple")
    check("…and the next change writes it again", until(lambda: matches(want) and os.path.exists(f"{LOOK_DIR}/shell.css"), 4), colours())
    hub("stop"); time.sleep(1)
    check("the service stopped: the colours and the blur stay as they are", matches(want) and blur_state() == 1, colours())
    hub("start")
    check("…and started again: the same, and Extras says On", until(lambda: row("look").startswith("On: Dark, purple accent") and matches(want), 8), row("look"))
    try: ev("(imports.gi.Meta.restart('Restarting…', global.context),1)")  # what Alt+F2 r does
    except (RuntimeError, GLib.Error): pass
    time.sleep(3); until(lambda: ev("Main.layoutManager._startingUp") is False, 20)
    up = until(lambda: ev('Main.extensionManager.lookup("island@deskbond").state') == 1 and ev(f"{LOOKEXT}.state") == 1 and blur_state() == 1, 20)
    check("GNOME restarted (Alt+F2 r): all three add-ons come back, on the desktop (not the overview)", up and ev("Main.overview.visible") is False)
    check("…with the colours, the blur, and the Island's accent following even though it starts first",
          until(lambda: matches(want) and accent() == rgbtext(pal["accent"]), 8) and blur_is(True, True), [colours(), accent(), pal["accent"]])

    switch(look=False)
    check("finally off: GNOME's own colours, no blur", until(lambda: matches(before) and accent() == before_acc, 4) and blur_is(False, False), colours())
    check("app themes and the wallpaper settings are as they were", settings() == before_settings, [settings(), before_settings])
    check("the dock never changed (it is rebuilt after GNOME restarts)", until(lambda: [bg(js) for js in DOCKS] == before_docks, 5),
          [[bg(js) for js in DOCKS], before_docks])


try:
    run()
except Exception as e:  # noqa: BLE001
    import traceback; traceback.print_exc(); check(f"suite ran to the end ({type(e).__name__}: {e})", False)
e = errors(); check("no errors in GNOME's or the service's log", not e, " | ".join(e[:4]))
if DOCK_REBUILD: print(f"      (note: Ubuntu Dock's rebuild warning {len(DOCK_REBUILD)}x, not counted: {DOCK_REBUILD[0]})")
for name in ("shell.log", "hub.log"):  # kept for a look afterwards (the hidden desktop's folder goes)
    shutil.copy(f"{D}/{name}", f"{tempfile.gettempdir()}/deskbond-{name}")
subprocess.run(["bash", "-c", f"env -i PATH=$PATH HOME=$HOME DESK_DISPLAY=91 {HERE}/desk.sh stop"], env=base)
print(f"colours: {sum(results)} of {len(results)} passed"); sys.exit(0 if all(results) else 1)
