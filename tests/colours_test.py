#!/usr/bin/python3
"""Desktop colours without a desktop: palettes, readability, Auto, the clear top bar, the wallpaper tint (pictures,
slideshows and Hidamari videos), Blur my Shell's settings, the style templates, the catalog rows and the Look
switches (look.py, look-shell.css, look-island.css, extras.py). Run: colours_test.py"""
import colorsys, datetime, glob, json, os, re, shutil, subprocess, sys, tempfile, types
HERE = os.path.dirname(os.path.abspath(__file__)); W = tempfile.mkdtemp(prefix="colours-")
os.environ.update(XDG_STATE_HOME=f"{W}/state", EXTRAS_LIGHTS=f"{W}/dev", XDG_RUNTIME_DIR=f"{W}/run", HOME=f"{W}/home",
                  GSETTINGS_BACKEND="memory")  # nothing here reaches the real settings
os.environ.pop("DISPLAY", None)
HUB = os.path.join(os.path.dirname(HERE), "hub")
ISLAND = f"{HERE}/../extensions/island@deskbond" if os.path.isdir(f"{HERE}/../extensions/island@deskbond") else \
    os.path.expanduser("~/.local/share/gnome-shell/extensions/island@deskbond")
BMS = f"{HERE}/addons/blur-my-shell" if os.path.isdir(f"{HERE}/addons/blur-my-shell") else \
    os.path.expanduser("~/.local/share/gnome-shell/extensions/blur-my-shell@aunetx")
os.environ["DESKBOND_CONFIG"] = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json"); os.environ["TZ"] = "Etc/GMT-5"
sys.path.insert(0, HUB); sys.dont_write_bytecode = True
import gi; gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib
from PIL import Image
import look
results = []
def check(name, good, detail=""): results.append(bool(good)); print(f"{'pass' if good else 'FAIL'}  colours: {name}" + (f"   [{detail}]" if not good else ""))

STYLES, ACCENTS, BARS, MENUS = list(look.STYLES), list(look.ACCENTS), list(look.BARS), list(look.MENUS)
STYLES_DARK = {k: v['dark'] for k, v in look.STYLES.items()}
VIOLET = ["b030ff", "b030ff", "b030ff", "b030ff"]
WALLS = [None, (39, 117, 154), (255, 255, 255), (0, 0, 0), (200, 30, 30), (30, 40, 220), (128, 128, 128)]
def svg_uri(name, text): return f"file:///x/{name}.svg"
def parse(c):
    if c.startswith("#"): return look.rgb(c[1:]), 1.0
    m = re.fullmatch(r"rgba\((\d+),\s*(\d+),\s*(\d+),\s*([\d.]+)\)", c)
    return tuple(int(v) for v in m.groups()[:3]), float(m.group(4))
def seen(colour, under):
    rgb, a = parse(colour)
    return look.over(rgb, under, a)

# ---- every combination gives a full, filled-in palette ----
leftover, broken, combos = [], [], 0
for s in STYLES:
    for c in ACCENTS:
        for b in BARS:
            for m in MENUS:
                for zones in (VIOLET, None):
                    for wall in WALLS[:3]:
                        for text in ((None, "#ffffff", "#1d1d1f") if b == "clear" else (None,)):
                            combos += 1
                            try:
                                pal = look.palette(s, c, b, m, zones, wall=wall, bar_text=text)
                                css = look.shell_css(pal, True, True, svg_uri)
                                json.dumps(pal["extras"])
                            except Exception as e:  # noqa: BLE001
                                broken.append((s, c, b, m, repr(e))); continue
                            left = set(re.findall(r"@\w+@", css))
                            if left: leftover.append((s, c, b, m, left))
check(f"all {combos} appearance × accent × top bar × menus × wallpaper combinations build without trouble", not broken, broken[:3])
check("no @token@ is left unfilled in the stylesheet", not leftover, leftover[:3])

# ---- readable everywhere, tinted or not ----
bad = []
for s in STYLES:
    for m in MENUS:
        for b in ("frosted", "solid"):
            for wall in WALLS:
                pal = look.palette(s, "blue", b, m, None, wall=wall)
                base = look.STYLES[s]
                worst = (255, 255, 255) if base["dark"] else (0, 0, 0)
                text, dim, tint = pal["text"], pal["dim"], tuple(int(v) for v in base["tint"].split(","))
                # 4.5:1 text and 3:1 dim text over black/white and mid grey; over the worst page 3:1 and 2:1
                for backdrop in (worst, (0, 0, 0) if base["dark"] else (255, 255, 255), (128, 128, 128)):
                    need, need_dim = (3.0, 2.0) if backdrop == worst else (4.5, 3.0)
                    panel = look.hexa(look.over(tint, seen(pal["panel"], backdrop), base["pill"]))
                    if look.contrast(pal["panel_text"], panel) < need: bad.append((s, m, b, wall, "top bar", backdrop))
                    for surface in ("menu", "island"):
                        under = seen(pal[surface], backdrop)
                        for card in ("card", "raised"):
                            shown = look.hexa(seen(pal[card], under))
                            if look.contrast(text, shown) < need: bad.append((s, m, wall, surface, card, "text", backdrop))
                            if look.contrast(dim, shown) < need_dim: bad.append((s, m, wall, surface, card, "dim", backdrop))
                        plain = look.hexa(under)
                        if look.contrast(text, plain) < need or look.contrast(dim, plain) < need_dim: bad.append((s, m, wall, surface, backdrop))
                ex = pal["extras"]
                for t, sf, need in ((ex["text"], ex["surface"], 4.5), (ex["text"], ex["raised"], 4.5), (ex["dim"], ex["bg"], 3.0)):
                    if look.contrast(t, sf) < need: bad.append((s, m, wall, "extras", t, sf))
check("text stays readable on the top bar, menus, the Island, their cards and the Extras window, frosted or solid, "
      "with any wallpaper tint, even over a white page", not bad, bad[:4])
weak = []
for s in STYLES:
    accents = [look.palette(s, c, "solid", "solid", VIOLET) for c in ACCENTS]
    for h in range(0, 360, 15):  # any colour the keyboard can be
        for sat, val in ((1, 1), (0.5, 0.7), (1, 0.3), (0.15, 0.9)):
            zone = look.hexa(v * 255 for v in colorsys.hsv_to_rgb(h / 360, sat, val))
            accents.append(look.palette(s, "keyboard", "solid", "solid", [zone]))
    menu = look.hexa(look.STYLES[s]["menu"])
    for p in accents:
        if look.contrast(p["select"], "#ffffff") < 4.5: weak.append((s, p["select"], "white on the selection"))
        if look.contrast(p["accent"], menu) < 3.0: weak.append((s, p["accent"], "accent on the menu"))
        if look.luminance(p["select"][1:]) > look.luminance(p["accent"][1:]) + 1e-9: weak.append((s, p["accent"], p["select"], "selection lighter"))
check("white text reads on the selection colour, the accent shows on its menu, for every accent and keyboard colour",
      not weak, weak[:4])
blue = look.palette("dark", "blue", "solid", "solid", None)
check("blue is the Mac's own accent blue, and the selection a deeper blue (as the Mac's)",
      blue["accent"] == "#0a84ff" and blue["select"] != blue["accent"] and look.palette("light", "blue", "solid", "solid", None)["accent"] == "#007aff",
      (blue["accent"], blue["select"]))

# ---- frosted really is see-through, solid is solid ----
for s in STYLES:
    f, so = look.palette(s, "blue", "frosted", "frosted", None), look.palette(s, "blue", "solid", "solid", None)
    check(f"{s}: frosted lets the background through (top bar ≥35%, menus and Island ≥20%)",
          f["alphas"]["panel"] <= 0.65 and f["alphas"]["menu"] <= 0.8 and f["alphas"]["island"] <= 0.8, f["alphas"])
    check(f"{s}: solid stays solid and its cards are plain colours, frosted cards are tints",
          so["alphas"]["panel"] == 1.0 and min(v for k, v in so["alphas"].items() if k != "widget") >= 0.97 and so["card"].startswith("#")
          and f["card"].startswith("rgba(") and f["raised"].startswith("rgba("), (so["alphas"], so["card"], f["card"]))

for s in STYLES:
    for m in MENUS:
        for wall in WALLS:
            p = look.palette(s, "blue", "frosted", m, None, wall=wall)
            a = p["alphas"]["widget"]
            back = (255, 255, 255) if STYLES_DARK[s] else (0, 0, 0)
            seen_bg = look.over(tuple(int(v) for v in p["widget"][5:-1].split(",")[:3]), back, a)  # the card over that wallpaper
            ok_ = look.contrast(p["text"][1:], look.hexa(seen_bg)) >= look.WORST and 0.55 <= a <= 0.95
            if not ok_:
                break
        else:
            continue
        break
check("desktop widgets: see-through (at least 5%), yet their text readable even over a white or black wallpaper",
      ok_, (s, m, wall, p["alphas"]["widget"]))

# ---- Auto: Light from sunrise to sunset ----
day = datetime.date(2026, 12, 23)
rise, sset = look.desktop.sun_times(day)
def at(minutes): return datetime.datetime.combine(day, datetime.time()) + datetime.timedelta(minutes=minutes)
cases = {"midnight": (0, "dark"), "noon": (720, "light"), "the sunrise instant": (rise + 1e-6, "light"), "just before sunrise": (rise - 0.5, "dark"),
         "just before sunset": (sset - 0.5, "light"), "the sunset instant": (sset + 1e-6, "dark"), "late night": (23 * 60 + 59, "dark")}
wrong = {k: look.appearance("auto", at(m)) for k, (m, want) in cases.items() if look.appearance("auto", at(m)) != want}
check("Auto picks Light from sunrise to sunset and Dark otherwise (midnight, the exact minutes, late night)", not wrong, wrong)
check("Dark and Light ignore the clock; an unknown choice is Dark",
      look.appearance("dark", at(720)) == "dark" and look.appearance("light", at(0)) == "light" and look.appearance("grey", at(720)) == "dark")

# ---- the clear top bar's text ----
WHITE, BLACK, MIDGREY = [(255, 255, 255)] * 64, [(0, 0, 0)] * 64, [(128, 128, 128)] * 64
check("clear bar over a white strip: dark text", look.bar_text([WHITE]) == "#1d1d1f", look.bar_text([WHITE]))
check("clear bar over a black strip: white text", look.bar_text([BLACK]) == "#ffffff")
check("half white, half black: neither reads, so no clear bar", look.bar_text([WHITE[:32] + BLACK[:32]]) is None)
check("mid grey: neither reaches 4.5:1, so no clear bar", look.bar_text([MIDGREY]) is None)
check("a dark strip with a few bright specks (under a tenth): white text, the shadow covers them",
      look.bar_text([BLACK[:60] + WHITE[:4]]) == "#ffffff")
check("dark frames but one bright frame in eight: no clear bar (it would vanish then)",
      look.bar_text([BLACK] * 7 + [WHITE]) is None)
check("nothing read: no clear bar", look.bar_text([]) is None and look.bar_text([[]]) is None)
p = look.palette("dark", "blue", "clear", "frosted", None, bar_text="#1d1d1f")
css = look.shell_css(p, True, False, svg_uri)
check("clear bar: no background, dark text with a light shadow, the bar's tints follow its text",
      p["alphas"]["panel"] == 0 and p["panel"].endswith(",0)") and p["panel_text"] == "#1d1d1f" and "rgba(255,255,255,0.5)" in p["bar_shadow"]
      and p["pill"].startswith("rgba(0,0,0,") and p["bar_hover"].startswith("rgba(0,0,0,") and "text-shadow: 0 1px 2px" in css, (p["panel"], p["pill"]))
p = look.palette("light", "blue", "clear", "frosted", None, bar_text=None, bar_note="too busy")
check("clear without a text colour stays frosted and says why", p["bar"] == "frosted" and p["note"] == "too busy" and "text-shadow" not in look.shell_css(p, True, False, svg_uri))
check("frosted and solid bars have no shadow rules", "text-shadow" not in look.shell_css(look.palette("dark", "blue", "frosted", "frosted", None), True, True, svg_uri))

# ---- the wallpaper's colour ----
def hue_of(c): return colorsys.rgb_to_hsv(*(v / 255 for v in parse(c)[0]))
for s in STYLES:
    red, bluish = look.palette(s, "blue", "solid", "solid", None, wall=(200, 30, 30)), look.palette(s, "blue", "solid", "solid", None, wall=(30, 40, 220))
    grey = look.palette(s, "blue", "solid", "solid", None, wall=(128, 128, 128))
    r_rgb, b_rgb, g_rgb = parse(red["menu"])[0], parse(bluish["menu"])[0], parse(grey["menu"])[0]
    check(f"{s}: a red wallpaper warms the menus, a blue one cools them, a grey one leaves them grey",
          r_rgb[0] > r_rgb[2] and b_rgb[2] > b_rgb[0] and g_rgb[0] == g_rgb[1] == g_rgb[2] and red["tinted"] and bluish["tinted"],
          (r_rgb, b_rgb, g_rgb))
    check(f"{s}: the tint is gentle (no channel moves more than 10% of the way)",
          all(abs(a - b) <= 0.1 * 255 + 1 for a, b in zip(r_rgb, look.STYLES[s]["menu"])), r_rgb)
    ex = red["extras"]
    check(f"{s}: the Extras window takes the tint too", ex["bg"] != look.STYLES[s]["extras"]["bg"], ex["bg"])
check("no wallpaper known: no tint", look.palette("dark", "blue", "solid", "solid", None)["tinted"] is False)
_, t = look.tinted({"menu": (40, 40, 40)}, (255, 255, 255), [("#dfdfdf", "menu", 15.0)], 0.10)
check("a tint that would make text harder to read than allowed is cut back (here to none)", t == 0, t)

# ---- reading the wallpaper: pictures, slideshows, videos ----
pics = f"{W}/pics"; os.makedirs(pics)
def picture(name, colour, top=None):
    im = Image.new("RGB", (640, 360), colour)
    if top: im.paste(top, (0, 0, 640, 12))
    im.save(f"{pics}/{name}"); return f"{pics}/{name}"
white, black = picture("white.png", (255, 255, 255)), picture("black.png", (0, 0, 0))
toplight = picture("toplight.jpg", (20, 20, 60), top=(250, 250, 250))
a = look.analyse(look.picture_frames(white))
check("a white picture: average white, a white strip", [round(v) for v in a["mean"]] == [255, 255, 255] and len(a["strips"]) == 1 and len(a["strips"][0]) == 64)
a = look.analyse(look.picture_frames(toplight))
check("the strip is the top of the picture only (a light band over a dark picture gives dark text)", look.bar_text(a["strips"]) == "#1d1d1f", a["strips"][0][:2])
xml = f"{pics}/slideshow.xml"
open(xml, "w").write(f"<background><static><file>{white}</file></static><transition><from>{white}</from><to>{black}</to></transition>"
                     f"<static><file>{pics}/missing.png</file></static></background>")
frames = look.picture_frames(xml)
check("a GNOME slideshow gives each of its pictures (missing ones skipped), so a day/night pair can't have a clear bar",
      len(frames) == 2 and look.bar_text(look.analyse(frames)["strips"]) is None, len(frames))
broken_pic = f"{pics}/broken.png"; open(broken_pic, "wb").write(b"not a picture")
try: look.analyse(look.picture_frames(broken_pic)); ok_broken = False
except Exception: ok_broken = True
check("a broken picture raises (the Look shows it can't be read)", ok_broken)
videos = f"{W}/videos"; os.makedirs(videos)
def video(name, parts):
    inputs = sum((["-f", "lavfi", "-i", f"color=c={c}:s=320x180:d={d}:r=10"] for c, d in parts), [])
    chain = "".join(f"[{i}:v]" for i in range(len(parts))) + f"concat=n={len(parts)}:v=1:a=0[v]"
    subprocess.run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", chain, "-map", "[v]", "-pix_fmt", "yuv420p",
                    f"{videos}/{name}"], check=True, timeout=60)
    return f"{videos}/{name}"
dark_vid, flash_vid = video("dark.mp4", [("0x101828", 4)]), video("flash.mp4", [("black", 3.5), ("white", 0.5)])
fr = look.video_frames(dark_vid)
check("a video gives 8 small frames; a dark one gets white text", len(fr) == 8 and look.bar_text(look.analyse(fr)["strips"]) == "#ffffff", len(fr))
fr = look.video_frames(flash_vid)
check("a mostly dark video with a bright moment: one frame in eight is bright, so no clear bar", len(fr) == 8 and look.bar_text(look.analyse(fr)["strips"]) is None)
bad_vid = f"{videos}/bad.mp4"; open(bad_vid, "wb").write(b"\0" * 100)
fr = look.video_frames(bad_vid)
try: look.analyse(fr); bad_ok = False
except ValueError: bad_ok = True
check("a broken video gives no frames, and that reads as 'can't be read'", fr == [] and bad_ok, len(fr))
# Hidamari counts only while it runs: a stand-in process named like it
look.HIDAMARI_PROCESS = "hidamari-stand"  # the real Hidamari may be running here
cfg = look.HIDAMARI; os.makedirs(os.path.dirname(cfg))
json.dump({"mode": "MODE_VIDEO", "data_source": {"eDP-1": dark_vid, "Default": dark_vid}}, open(cfg, "w"))
check("Hidamari's video doesn't count while Hidamari isn't running", look.hidamari_video() is None)
os.symlink(shutil.which("sleep"), f"{W}/hidamari-standin")
standin = subprocess.Popen([f"{W}/hidamari-standin", "60"])
try:
    import time; time.sleep(0.2)
    check("…and counts while it runs", look.hidamari_video() == dark_vid, look.hidamari_video())
    json.dump({"mode": "MODE_VIDEO", "data_source": {"Default": f"{videos}/gone.mp4"}}, open(cfg, "w"))
    check("a video that's gone doesn't count", look.hidamari_video() is None)
    json.dump({"mode": "MODE_STREAM", "data_source": {"Default": dark_vid}}, open(cfg, "w"))
    check("Hidamari showing something else (not a video file) doesn't count", look.hidamari_video() is None)
    open(cfg, "w").write("{broken")
    check("a broken Hidamari config doesn't count", look.hidamari_video() is None)
    json.dump({"mode": "MODE_VIDEO", "data_source": dark_vid}, open(cfg, "w"))
    check("an older config with one plain path counts", look.hidamari_video() == dark_vid)
finally:
    standin.kill(); standin.wait()
os.unlink(cfg)

# ---- Blur my Shell's settings ----
ALWAYS_OFF = ["overview", "appfolder", "dash-to-dock", "applications", "screenshot", "lockscreen", "window-list", "coverflow-alt-tab"]
odd = []
for bar in (False, True):
    for menus in (False, True):
        v = look.blur_values(bar, menus)
        if any(v[k]["blur"] for k in ALWAYS_OFF) or v["dash-to-panel"]["blur-original-panel"]: odd.append((bar, menus, "something else blurred"))
        if v["panel"]["blur"] != bar or v["popup"]["blur"] != menus: odd.append((bar, menus, "wrong parts"))
        for part in ("panel", "popup"):
            if v[part]["static-blur"] or v[part]["override-background"] or v[part]["pipeline-auto-mode"] or v[part]["pipeline"] != look.PIPELINE:
                odd.append((bar, menus, part, "its own look"))
        if v["popup"]["override-corner-radii"] or v["popup"]["blur-behind-dialogs"] or any(v["popup"][f"blur-{k}"] for k in look.UNBLURRED_POPUPS):
            odd.append((bar, menus, "popups that aren't menus"))
check("Blur my Shell gets the top bar and menus only; the dock, overview, lock screen, app windows, dialogs and "
      "switchers are always off; dynamic blur, our colours, the theme's own corners", not odd, odd)
schemas = f"{W}/bms-schemas"; shutil.copytree(f"{BMS}/schemas", schemas)
subprocess.run(["glib-compile-schemas", schemas], check=True)
look.write_blur(look.blur_values(True, False), schemas)
src = Gio.SettingsSchemaSource.new_from_directory(schemas, Gio.SettingsSchemaSource.get_default(), False)
def bms(child=None):
    return Gio.Settings.new_full(src.lookup(look.BLUR_SCHEMA + (f".{child}" if child else ""), False), None, None)
pipes = bms().get_value("pipelines")
check("written: panel blur on, popup blur off, the dock and lock screen off, dynamic, our pipeline added and the "
      "default ones kept",
      bms("panel").get_boolean("blur") and not bms("popup").get_boolean("blur") and not bms("dash-to-dock").get_boolean("blur")
      and not bms("lockscreen").get_boolean("blur") and not bms("panel").get_boolean("static-blur")
      and bms("panel").get_string("pipeline") == look.PIPELINE and pipes.lookup_value(look.PIPELINE, None) is not None
      and pipes.lookup_value("pipeline_default", None) is not None)
ours = pipes.lookup_value(look.PIPELINE, None).unpack()
check("our pipeline is a plain blur at full brightness (our colours do the tinting)",
      ours["effects"] == [{"type": "dual_kawase_blur", "id": "effect_deskflow_blur", "params": {"unscaled_radius": 30, "brightness": 1.0}}], ours)
n = pipes.n_children(); look.write_blur(look.blur_values(True, True), schemas)
check("writing again changes only what differs and doesn't add the pipeline twice",
      bms().get_value("pipelines").n_children() == n and bms("popup").get_boolean("blur"))
empty = f"{W}/no-schemas"; os.makedirs(empty)
for where, label in ((f"{W}/nowhere", "a missing folder"), (empty, "a folder without compiled settings")):
    try: look.write_blur(look.blur_values(True, True), where); raised = False
    except LookupError: raised = True
    check(f"Blur my Shell's settings in {label}: a clear error, nothing else", raised)

# ---- odd or old saved choices ----
p = look.palette("grey", "none", "lot", "medium", None)
check("old or unknown choices fall back: Dark, blue, frosted top bar and menus",
      (p["style"], p["colour"], p["bar"], p["menus"], p["accent"]) == ("dark", "blue", "frosted", "frosted", "#0a84ff"), (p["style"], p["colour"], p["bar"], p["menus"]))
p = look.palette("dark", "keyboard", "solid", "solid", None)
check("keyboard light off: blue, and the note says why", p["accent"] == "#0a84ff" and "keyboard light" in p["note"], p["accent"])
p = look.palette("light", "keyboard", "solid", "solid", ["zz", None, "12345", 5, "gg0000"])
check("damaged keyboard colours count as off", p["accent"] == "#007aff" and p["note"], p["accent"])
p = look.palette("dark", "keyboard", "solid", "solid", ["000000", "330066", "202020", "000000"])
check("a dim keyboard colour is lifted so it shows on Dark", look.luminance(p["accent"][1:]) > look.luminance("330066") and not p["note"], p["accent"])
p = look.palette("light", "keyboard", "solid", "solid", ["ffff00"] * 4)
check("a pale keyboard colour is deepened so it shows on Light", look.contrast(p["accent"], "f6f6f6") >= 3, p["accent"])
check("the palette for the Extras window is plain colours only",
      all(isinstance(v, (str, bool)) for v in p["extras"].values()) and set(p["extras"]) >= {"bg", "surface", "raised", "text", "dim", "line", "accent", "onAccent", "dark"})

# ---- the templates change colours and nothing else ----
COLOUR_PROPS = {"background-color", "color", "border-color", "-arrow-background-color", "-arrow-border-color",
                "-barlevel-active-background-color", "-barlevel-background-color", "selection-background-color",
                "selected-color", "caret-color", "background-image", "box-shadow"}
island_css = open(f"{ISLAND}/stylesheet.css").read()
own_shadow = re.search(r"\.island-panel\s*\{[^}]*box-shadow:\s*([^;]*?)\s+rgba", island_css).group(1)
odd = []
for name, text in (("look-shell.css", open(f"{HUB}/look-shell.css").read()), ("look-island.css", open(f"{HUB}/look-island.css").read()),
                   ("CLEAR_CSS", look.CLEAR_CSS)):
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    for selector, body in re.findall(r"([^{}]+)\{([^}]*)\}", text):
        for decl in filter(None, (d.strip() for d in body.split(";"))):
            prop, value = (x.strip() for x in decl.split(":", 1))
            value = value.replace("!important", "").strip()
            if name == "CLEAR_CSS":
                if prop not in ("text-shadow", "icon-shadow") or value != "@bar_shadow@": odd.append((name, prop, value))
            elif prop not in COLOUR_PROPS: odd.append((name, prop))
            elif prop == "background-image" and not re.fullmatch(r'url\("@toggle_(on|off)@"\)', value): odd.append((name, value))
            elif prop == "box-shadow" and not re.fullmatch(r"inset 0 0 0 \d+px .+", value) and \
                    not (".island-panel" in selector and value == f"{own_shadow} @shadow@"):
                odd.append((name, selector.strip(), value))
check("the stylesheets set only colours (no sizes, corners, spacing or new shadows; a clear bar's soft text shadow only)", not odd, odd[:4])
check("the menus' outer frames stay clear, as in Yaru (painting them shows square corners)",
      "-arrow-background-color" not in open(f"{HUB}/look-shell.css").read())
check("the Island panel's shadow keeps the Island's own size", own_shadow == "0 10px 30px", own_shadow)
check("the Island panel asks Blur my Shell for blur (as a menu, so only while menus are frosted)",
      "'island-panel bms-popup-blur-target'" in open(f"{ISLAND}/panel.js").read())
yaru = "/usr/share/gnome-shell/theme/Yaru-magenta-dark/toggle-on-magenta-dark.svg"
on, off = look.toggle_svg("#123456", "#fff", True), look.toggle_svg("#123456", "#fff", False)
def knob(svg): return [(int(cx) - int(r), int(cy) - int(r), 2 * int(r)) for cx, cy, r in re.findall(r'cx="(\d+)" cy="(\d+)" r="(\d+)"', svg)]
ref = open(yaru).read() if os.path.exists(yaru) else ""
check("the switches have Yaru's own shape: 46×26, a 20px knob at 23 (on) or 3 (off), its shadow 1px lower",
      'width="46" height="26"' in on and knob(on) == [(23, 4, 20), (23, 3, 20)] and knob(off) == [(3, 4, 20), (3, 3, 20)]
      and (not ref or ('width="46" height="26"' in ref and 'width="20" height="20" x="23"' in ref)), (knob(on), knob(off)))

# ---- the catalog rows ----
sys.argv = ["extras.py"]
extras = types.ModuleType("extras"); extras.__file__ = f"{HUB}/extras.py"
exec(compile(open(f"{HUB}/extras.py").read(), "extras.py", "exec"), extras.__dict__)
cat = extras.build_catalog()
sec = next((s for s in cat["sections"] if s.get("master") == "look"), None)
rows = {r["key"]: r for r in sec["rows"]} if sec else {}
check("one 'Desktop colours' section with the master and its rows",
      sec and sec["title"] == "Desktop colours" and list(rows) == ["look", "look_style", "look_colour", "look_bar", "look_glass", "look_tint",
                                                                   "look_shell", "look_island", "look_extras", "look_apps"], list(rows))
check("it ships off, with the wallpaper tint ready under the master", rows["look"]["default"] is False and rows["look_tint"]["default"] is True)
check("Appearance, Accent, Top bar and Menus offer exactly what look.py knows; defaults Dark, blue, frosted, frosted",
      [c["value"] for c in rows["look_style"]["choices"]] == list(look.APPEARANCES) and [c["value"] for c in rows["look_colour"]["choices"]] == ACCENTS
      and [c["value"] for c in rows["look_bar"]["choices"]] == BARS and [c["value"] for c in rows["look_glass"]["choices"]] == MENUS
      and (rows["look_style"]["default"], rows["look_colour"]["default"], rows["look_bar"]["default"], rows["look_glass"]["default"]) == ("dark", "blue", "frosted", "frosted"))
check("every part has a short name and the Parts group; the colour parts start on under the master, app windows off",
      all(rows[k].get("short") and rows[k].get("group") == "Parts" for k in look.PARTS)
      and all(rows[k]["default"] is True for k in look.COLOUR_PARTS) and rows["look_apps"]["default"] is False)
src_text = open(f"{HUB}/extras.py").read()
check("if the screen module is broken, the tint and app-window rows show it too",
      '"look", "look_tint", "look_shell", "look_island", "look_extras", "look_apps"' in src_text)

# ---- the switches (Look, with stand-ins for GNOME's add-ons) ----
class FakeAddOn:
    def __init__(self, desk): self.on, self.calls, self.status = False, [], look.ok("On")
    def apply(self, on): self.on = on; self.calls.append(on)
    def stop(self): self.calls.append("stop")
look.AddOn = look.Blur = FakeAddOn
look.BLUR_SCHEMAS = schemas
class Desk:
    def __init__(self): self.lines, self.changes = [], 0
    def log(self, m): self.lines.append(m)
    def changed(self): self.changes += 1
written, fail = {}, set()
def write_file(path, text):
    if any(path.endswith(f) for f in fail): return False
    os.makedirs(os.path.dirname(path), exist_ok=True); open(path, "w").write(text); written[path] = text; return True
desk = Desk(); lk = look.Look(desk, write_file)
lk.run_later = lambda work: work(); lk.deliver = lambda fn, *a: fn(*a)  # read the wallpaper right away
clock = [at(720)]; lk.now = lambda: clock[0]
background = Gio.Settings.new("org.gnome.desktop.background")
background.set_string("picture-uri", f"file://{black}"); background.set_string("picture-uri-dark", f"file://{black}")
state = {"look": True, "look_shell": True, "look_island": True, "look_extras": True, "look_tint": False}
pick = {"look_style": "dark", "look_colour": "blue", "look_bar": "frosted", "look_glass": "frosted"}
def go(zones=None): lk.apply(lambda k: state.get(k, False), lambda k: pick[k], zones)
def css(): return open(look.SHELL_CSS).read() if os.path.exists(look.SHELL_CSS) else ""
def svgs(): return sorted(glob.glob(os.path.join(look.LOOK_DIR, "toggle-*.svg")))

go()
r = lk.status_rows()
check("on: the stylesheet has both parts, both add-ons are on, the window gets the selection blue",
      "#panel {" in css() and "#uiGroup .island-panel" in css() and lk.addon.on and lk.blur.on and lk.extras["accent"] == lk.pal["select"], lk.blur.calls)
check("the status says what is on", r["look"]["text"] == "On: Dark, blue accent, frosted top bar and menus" and not r["look"]["problem"], r["look"])
check("Blur my Shell was given the top bar and menus", lk.blur_written == (True, True) and bms("popup").get_boolean("blur") and bms("panel").get_boolean("blur"))
check("two switch pictures, both used by the stylesheet", len(svgs()) == 2 and all(f"file://{p}" in css() for p in svgs()), svgs())
check("no wallpaper is read while neither the tint nor a clear bar needs it", lk.watch is None and lk.wall is None)
first = svgs(); pick["look_colour"] = "green"; go()
def kind(paths, k): return [p for p in paths if f"/toggle-{k}-" in p]
check("a new accent gives a new 'on' switch picture and removes the old one; the grey 'off' one stays",
      len(svgs()) == 2 and kind(first, "on") != kind(svgs(), "on") and kind(first, "off") == kind(svgs(), "off"), svgs())
before = written.get(look.SHELL_CSS); n = len(written); go()
check("nothing changed: nothing is written again", len(written) == n and css() == before)
os.unlink(look.SHELL_CSS); go()
check("a deleted stylesheet is written again", os.path.exists(look.SHELL_CSS))
pick["look_glass"] = "solid"; go()
check("menus solid: Blur my Shell keeps the top bar only", lk.blur.on and lk.blur_written == (True, False) and not bms("popup").get_boolean("blur"))
pick["look_bar"] = "solid"; go()
check("top bar and menus solid: Blur my Shell is off", lk.blur.on is False)
pick.update(look_bar="frosted", look_glass="frosted"); state["look_shell"] = False; go()
check("top bar part off, Island frosted: blur for menus only (the Island is blurred as one)",
      lk.blur.on and lk.blur_written == (False, True) and "#panel {" not in css())
pick["look_glass"] = "solid"; go()
check("…and with solid menus, no blur at all", lk.blur.on is False)
pick["look_glass"] = "frosted"; state["look_island"] = False; go()
check("both shell parts off: no stylesheet add-on and no blur", lk.addon.on is False and lk.blur.on is False)
state.update(look_shell=True, look_island=True)
saved = look.BLUR_SCHEMAS; look.BLUR_SCHEMAS = f"{W}/nowhere"; lk.blur_written = None; go()
check("Blur my Shell not installed: nothing written, no problem (its own status says so), the colours still work",
      lk.blur_written is None and not lk.status_rows()["look"]["problem"] and "#panel {" in css())
look.BLUR_SCHEMAS = empty; go()
r = lk.status_rows()
check("its settings can't be read: the status shows a problem, the colours still work", r["look"]["problem"] and "#panel {" in css(), r["look"])
look.BLUR_SCHEMAS = saved; go()
check("…and it recovers", not lk.status_rows()["look"]["problem"] and lk.blur_written == (True, True))
state["look_extras"] = False; go()
check("Extras window off: the window goes back to its own colours", lk.extras is None and lk.status_rows()["look_extras"]["text"] == "Off")
state["look_extras"] = True; state["look"] = False; go()
r = lk.status_rows()
check("master off: both add-ons off, window palette gone, each part says it waits for the master",
      lk.addon.on is False and lk.blur.on is False and lk.extras is None and r["look"]["text"] == "Off"
      and all(r[p]["text"] == "On, but desktop colours are off" for p in look.COLOUR_PARTS), r)
state["look"] = True

# Auto
pick["look_style"] = "auto"; go()
r = lk.status_rows()
check("Auto at noon: Light, and the status says so", lk.pal["style"] == "light" and "Auto (light now)" in r["look"]["text"] and lk.auto_timer, r["look"])
changes = desk.changes; clock[0] = at(sset + 1); lk.auto_tick()
check("Auto after sunset: the next minute's check switches to Dark and tells the window", lk.pal["style"] == "dark" and desk.changes == changes + 1)
changes = desk.changes; lk.auto_tick()
check("no change: the check does nothing", desk.changes == changes)
pick["look_style"] = "dark"; go()
check("Dark again: the minute check stops", lk.auto_timer == 0)
clock[0] = at(720)

# the wallpaper tint and the clear bar
state["look_tint"] = True; go()
r = lk.status_rows()
check("tint on: the wallpaper (black here) is read and used", lk.wall and lk.wall_source[1] == black and r["look_tint"]["text"] == "On"
      and lk.pal["tinted"] and "wallpaper tint" in r["look"]["text"], r["look_tint"])
pick["look_bar"] = "clear"; go()
check("clear bar over a black wallpaper: no background, white text", lk.pal["bar"] == "clear" and lk.pal["panel_text"] == "#ffffff" and "text-shadow" in css())
background.set_string("picture-uri-dark", f"file://{white}"); background.set_string("picture-uri", f"file://{white}")
changes = desk.changes; lk.wallpaper_timeout()
check("a new wallpaper (white) is read again: dark text on the clear bar, and the window is told",
      lk.wall_source[1] == white and lk.pal["panel_text"] == "#1d1d1f" and desk.changes > changes, lk.pal["panel_text"])
background.set_string("picture-uri-dark", f"file://{xml}"); background.set_string("picture-uri", f"file://{xml}"); lk.wallpaper_timeout()
r = lk.status_rows()
check("a day/night slideshow too busy for clear: frosted, and the status says why",
      lk.pal["bar"] == "frosted" and "too busy" in r["look"]["text"], r["look"]["text"])
background.set_string("picture-uri-dark", f"file://{pics}/missing.png"); background.set_string("picture-uri", f"file://{pics}/missing.png"); lk.wallpaper_timeout()
r = lk.status_rows()
check("a missing wallpaper: no tint and no clear bar, and both say why",
      not lk.pal["tinted"] and lk.pal["bar"] == "frosted" and "can't be read" in r["look_tint"]["text"] and "can't be read" in r["look"]["text"], (r["look_tint"], r["look"]))
background.set_string("picture-uri-dark", f"file://{broken_pic}"); background.set_string("picture-uri", f"file://{broken_pic}"); lk.wallpaper_timeout()
check("a broken picture: the same, without trouble", not lk.pal["tinted"] and "can't be read" in lk.status_rows()["look_tint"]["text"])
os.makedirs(os.path.dirname(cfg), exist_ok=True)
json.dump({"mode": "MODE_VIDEO", "data_source": {"Default": dark_vid}}, open(cfg, "w"))
standin = subprocess.Popen([f"{W}/hidamari-standin", "60"])
try:
    time.sleep(0.2); lk.wallpaper_timeout()
    check("Hidamari playing: its video counts, not GNOME's picture (white text over the dark video)",
          lk.wall_source[0] == "video" and lk.pal["bar"] == "clear" and lk.pal["panel_text"] == "#ffffff", lk.wall_source)
finally:
    standin.kill(); standin.wait()
lk.wallpaper_timeout()
check("Hidamari stopped: back to GNOME's picture", lk.wall_source is None or lk.wall_source[0] == "picture", lk.wall_source)
state["look_tint"] = False; pick["look_bar"] = "frosted"; go()
check("tint off: plain colours again", not lk.pal["tinted"] and lk.status_rows()["look_tint"]["text"] == "Off")

pick["look_colour"] = "keyboard"; go(None)
check("keyboard colour while its light is off: the note shows in the status", "keyboard light" in lk.status_rows()["look"]["text"])
go(VIOLET)
check("…and the colour follows once the light is on", "keyboard light" not in lk.status_rows()["look"]["text"] and lk.pal["accent"] != "#0a84ff", lk.pal["accent"])
fail.add("shell.css"); os.unlink(look.SHELL_CSS); go(VIOLET)
r = lk.status_rows()
check("a stylesheet that can't be written shows a problem, and the window still gets its colours",
      r["look_shell"]["problem"] and lk.extras is not None and any("look_shell" in line for line in desk.lines), r["look_shell"])
fail.clear(); go(VIOLET)
check("…and it recovers on the next change", not lk.status_rows()["look_shell"]["problem"] and os.path.exists(look.SHELL_CSS))
# ---- app windows: Ubuntu's own themes follow the Appearance and accent ----
iface = Gio.Settings.new(look.INTERFACE)
def theme(): return {k: iface.get_string(k) for k in look.APP_KEYS}
MINE = {"color-scheme": "prefer-dark", "gtk-theme": "Yaru-magenta-dark", "icon-theme": "Yaru-magenta-dark"}
for k, v in MINE.items(): iface.set_string(k, v)
expect = {"blue": "blue", "purple": "purple", "pink": "magenta", "red": "red", "orange": "", "yellow": "", "green": "viridian",
          "graphite": "bark"}
names = {c: look.app_theme(s, c, None)["gtk-theme"] for c in look.COLOURS for s in ("dark", "light")}
check("every accent has its Ubuntu theme, light and dark (Yaru has no yellow: orange)",
      all(look.app_theme("dark", c, None)["gtk-theme"] == "-".join(["Yaru"] + ([e] if e else []) + ["dark"])
          and look.app_theme("light", c, None)["gtk-theme"] == "-".join(["Yaru"] + ([e] if e else [])) for c, e in expect.items()), names)
check("each named theme exists on this laptop, as a theme and as icons",
      all(os.path.isdir(f"/usr/share/themes/{t}") and os.path.isdir(f"/usr/share/icons/{t}") for t in names.values()),
      [t for t in names.values() if not os.path.isdir(f"/usr/share/themes/{t}")])
check("light and dark set GNOME's style too", look.app_theme("light", "blue", None)["color-scheme"] == "default"
      and look.app_theme("dark", "blue", None)["color-scheme"] == "prefer-dark")
check("the keyboard's colour takes the nearest Ubuntu accent (violet: purple or magenta; green: a green; no light yet: blue)",
      look.yaru_for("keyboard", VIOLET) in ("purple", "magenta") and look.yaru_for("keyboard", ["20ff20"] * 4) in ("viridian", "olive", "sage")
      and look.yaru_for("keyboard", None) == "blue", [look.yaru_for("keyboard", VIOLET), look.yaru_for("keyboard", ["20ff20"] * 4)])
pick.update(look_style="dark", look_colour="blue", look_bar="frosted", look_glass="frosted"); state["look_apps"] = False; go()
check("app windows off: nothing of the user's theme is touched", theme() == MINE and not os.path.exists(look.APPS_BEFORE))
state["look_apps"] = True; go()
check("on: Dark with the blue accent, and what was there is kept",
      theme() == {"color-scheme": "prefer-dark", "gtk-theme": "Yaru-blue-dark", "icon-theme": "Yaru-blue-dark"}
      and look.read_json(look.APPS_BEFORE)["before"] == MINE and look.read_json(look.APPS_BEFORE)["done"], theme())
check("the status says so", lk.status_rows()["look_apps"]["text"] == "On: dark, Ubuntu's blue accent", lk.status_rows()["look_apps"])
pick["look_style"] = "light"; go()
check("Light: GNOME's light style and Yaru-blue", theme() == {"color-scheme": "default", "gtk-theme": "Yaru-blue", "icon-theme": "Yaru-blue"}, theme())
iface.set_string("icon-theme", "Yaru-red"); go()
check("the user picks other icons meanwhile: nothing changed on our side, so their choice stays", theme()["icon-theme"] == "Yaru-red")
pick["look_colour"] = "pink"; go()
check("a new accent sets all three again", theme() == {"color-scheme": "default", "gtk-theme": "Yaru-magenta", "icon-theme": "Yaru-magenta"}, theme())
iface.set_string("gtk-theme", "Adwaita"); state["look_apps"] = False; go()
check("off: ours go back to what was there, but the theme the user chose meanwhile stays",
      theme() == {"color-scheme": "prefer-dark", "gtk-theme": "Adwaita", "icon-theme": "Yaru-magenta-dark"} and not os.path.exists(look.APPS_BEFORE), theme())
for k, v in MINE.items(): iface.set_string(k, v)
state["look_apps"] = True; pick["look_style"] = "auto"; clock[0] = at(720); go()
check("Auto at noon: light", theme()["color-scheme"] == "default")
lk.follow_auto(True); clock[0] = at(23 * 60); lk.auto_tick()
check("Auto at night (the timer's tick): dark, without any switch moved", theme() == {"color-scheme": "prefer-dark", "gtk-theme": "Yaru-magenta-dark",
                                                                                "icon-theme": "Yaru-magenta-dark"}, theme())
sunrise, sunset = look.desktop.sun_times(clock[0].date())
flips = []
for minute in (sunrise - 0.01, sunrise + 0.01, sunset - 0.01, sunset + 0.01):
    clock[0] = at(minute); lk.auto_tick(); flips.append(theme()["color-scheme"])
check("…and it flips at sunrise and sunset", flips == ["prefer-dark", "default", "default", "prefer-dark"], flips)
state["look"] = False; go()
check("the master off puts the user's theme back too", theme() == MINE and not os.path.exists(look.APPS_BEFORE), theme())
state["look"] = True; go(); saved = look.read_json(look.APPS_BEFORE); saved["done"] = False
open(look.APPS_BEFORE, "w").write(json.dumps(saved)); iface.set_string("gtk-theme", "Adwaita")
go()
check("stopped half-way last time (the record says not done): it finishes the job", theme()["gtk-theme"] == saved["ours"]["gtk-theme"]
      and look.read_json(look.APPS_BEFORE)["done"], theme())
lk2 = look.Look(desk, write_file); lk2.now = lambda: clock[0]
lk2.apply(lambda k: dict(state, look_apps=False).get(k, False), lambda k: pick[k], None)
check("the service starts with app windows off but a record left: the user's theme comes back", theme() == MINE and not os.path.exists(look.APPS_BEFORE), theme())
open(look.APPS_BEFORE, "w").write("{broken"); go()
check("a damaged record: treated as none, the theme is set and a new record kept", look.read_json(look.APPS_BEFORE) is not None and theme()["gtk-theme"].startswith("Yaru"), theme())
state["look_apps"] = False; go(); clock[0] = at(720)
for k, v in MINE.items(): iface.set_string(k, v)

pick["look_style"] = "auto"; go(VIOLET)
lk.stop()
check("stopping stops both add-on watchers and the timers, and leaves the colours as they are",
      lk.addon.calls[-1] == "stop" and lk.blur.calls[-1] == "stop" and lk.auto_timer == 0 and os.path.exists(look.SHELL_CSS))

shutil.rmtree(W, ignore_errors=True)
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
