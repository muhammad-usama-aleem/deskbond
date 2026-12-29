#!/usr/bin/python3
"""Desktop colours (main laptop only), Mac-style: Dark/Light/Auto, an accent colour, frosted or clear glass and a tint
of the wallpaper, for the top bar and menus, the Island and the Extras window. Only colours change: sizes,
corners, shadows and the dock stay as they are. Imported by extras.py; the switches are in Deskflow's Extras
window. The top bar's styles are loaded by the small GNOME add-on look@deskbond from SHELL_CSS; the blur
behind frosted glass is Blur my Shell's (blur-my-shell@aunetx), switched on only while something is frosted."""
import colorsys
import datetime
import glob
import hashlib
import json
import os
import re
import subprocess
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # -I leaves our own folder out
import desktop  # noqa: E402
from desktop import GLib, Gio, ok, problem  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
LOOK_DIR = os.path.join(desktop.STATE_DIR, "look")
SHELL_CSS = os.path.join(LOOK_DIR, "shell.css")
ADDON = "look@deskbond"
PARTS = ("look_shell", "look_island", "look_extras", "look_apps")
COLOUR_PARTS = PARTS[:3]  # the parts our own colours are for (look_apps uses Ubuntu's themes)

# Each appearance: solid surfaces (rgb, see-through is added by palette), the text on them, and translucent tints.
# Close to the Mac's own: text is white (black) at 85% on the menu, dim text 55% (Apple's secondary grey).
# "glass": the tint of cards and raised buttons on frosted menus; "extras": the Extras window (Qt: solid only).
STYLES = {
    "dark": {
        "dark": True, "panel": (30, 30, 30), "menu": (40, 40, 40), "island": (34, 34, 36),
        "card": "#3a3a3c", "raised": "#48484a", "glass": (0.10, 0.16), "pill": 0.12,
        "panel_text": "#ffffff", "text": "#dfdfdf", "dim": "#9e9e9e", "tint": "255,255,255",
        "line": "rgba(255,255,255,0.1)", "hover": "rgba(255,255,255,0.08)", "pressed": "rgba(255,255,255,0.14)",
        "track": "#5a5a5e", "knob": "#ffffff", "shadow": "rgba(0,0,0,0.45)",
        "extras": {"bg": "#1e1e1e", "surface": "#282828", "raised": "#323232", "text": "#dfdfdf",
                   "dim": "#9e9e9e", "line": "#3a3a3c"}},
    "light": {
        "dark": False, "panel": (242, 242, 242), "menu": (246, 246, 246), "island": (244, 244, 244),
        "card": "#e8e8ea", "raised": "#dcdcde", "glass": (0.05, 0.10), "pill": 0.07,
        "panel_text": "#1d1d1f", "text": "#252525", "dim": "#6e6e73", "tint": "0,0,0",
        "line": "rgba(0,0,0,0.1)", "hover": "rgba(0,0,0,0.06)", "pressed": "rgba(0,0,0,0.12)",
        "track": "#d1d1d6", "knob": "#ffffff", "shadow": "rgba(0,0,0,0.18)",
        "extras": {"bg": "#ececec", "surface": "#f6f6f6", "raised": "#e0e0e2", "text": "#252525",
                   "dim": "#6e6e73", "line": "#d0d0d2"}},
}
APPEARANCES = ("dark", "light", "auto")
BARS = ("frosted", "clear", "solid")  # the top bar
MENUS = ("frosted", "solid")  # menus, quick settings, the calendar, notifications and the Island
# The least opacity of (top bar, menus, Island). palette() raises it where text would get hard to read.
ALPHA = {"frosted": (0.6, 0.75, 0.75), "solid": (1.0, 0.98, 0.97)}
WIDGET_ALPHA = 0.55  # the desktop widgets' least opacity
READABLE, READABLE_DIM = 4.5, 3.0  # text and dim text over a mid-grey backdrop (most wallpapers and windows)
WORST, WORST_DIM = 3.0, 2.0  # and over the worst one: a white page (black behind Light)
MID = (128, 128, 128)
# The Mac's accent colours, in their dark- and light-mode shades (Apple's system colours).
COLOURS = {"blue": ("0a84ff", "007aff"), "purple": ("bf5af2", "af52de"), "pink": ("ff375f", "ff2d55"),
           "red": ("ff453a", "ff3b30"), "orange": ("ff9f0a", "ff9500"), "yellow": ("ffd60a", "ffcc00"),
           "green": ("30d158", "34c759"), "graphite": ("98989d", "8e8e93")}
ACCENTS = (*COLOURS, "keyboard")
TINT, TINT_EXTRAS = 0.10, 0.08  # how much of the wallpaper's colour goes into the surfaces
APPEARANCE_NAMES = {"dark": "Dark", "light": "Light", "auto": "Auto"}
ACCENT_NAMES = dict({c: c for c in COLOURS}, keyboard="keyboard-colour")

# The wallpaper: Hidamari's video if it plays one, else GNOME's picture. Each frame is read this small; its top
# row is the strip behind the top bar (about 30 px of 1080).
HIDAMARI = os.path.expanduser("~/.var/app/io.github.jeffshee.Hidamari/config/hidamari/config.json")
HIDAMARI_PROCESS = "hidamari"  # its processes' names start so (the tests use a stand-in)
FRAME_W, FRAME_H, VIDEO_FRAMES = 64, 36, 8
BAR_TEXTS = ("#ffffff", "#1d1d1f")  # a clear top bar's text: white or near-black

# Blur my Shell: blur only (our colours tint it), dynamic (the wallpaper may be a video), and nothing but the
# top bar and the menus: the dock, overview, lock screen and app windows are always left alone.
BLUR = "blur-my-shell@aunetx"
BLUR_SCHEMA = "org.gnome.shell.extensions.blur-my-shell"
BLUR_SCHEMAS = os.path.expanduser(f"~/.local/share/gnome-shell/extensions/{BLUR}/schemas")
PIPELINE = "pipeline_deskflow"
PIPELINE_ENTRY = ("{'%s', {'name': <'Deskflow extras'>, 'effects': <[<{'type': <'dual_kawase_blur'>, "
                  "'id': <'effect_deskflow_blur'>, 'params': <{'unscaled_radius': <30>, 'brightness': <1.0>}>}>]>}}"
                  % PIPELINE)
BLUR_OFF = {"overview": {"blur": False}, "appfolder": {"blur": False}, "dash-to-dock": {"blur": False},
            "applications": {"blur": False}, "screenshot": {"blur": False}, "lockscreen": {"blur": False},
            "window-list": {"blur": False}, "coverflow-alt-tab": {"blur": False},
            "dash-to-panel": {"blur-original-panel": False}}
BLURRED_MENUS = ("menus", "candidates", "quick-settings", "submenus", "calendar", "notifications", "osds")
UNBLURRED_POPUPS = ("screenshot", "switchers", "resize-popups", "dialogs", "keyboard")  # not menus: GNOME's colours

# App windows: Ubuntu's own themes, light or dark, in the Yaru accent nearest ours (as its Appearance panel sets
# them). What they were is kept in APPS_BEFORE, with what we set, so that only our own values are ever put back.
APPS_BEFORE = os.path.join(LOOK_DIR, "apps-before.json")
INTERFACE = "org.gnome.desktop.interface"
APP_KEYS = ("color-scheme", "gtk-theme", "icon-theme")
YARU = {"": "e95420", "bark": "787859", "sage": "657b69", "olive": "4b8501", "viridian": "03875b",
        "prussiangreen": "308280", "blue": "0073e5", "purple": "7764d8", "magenta": "b34cb3", "red": "da3450"}
YARU_FOR = {"blue": "blue", "purple": "purple", "pink": "magenta", "red": "red", "orange": "", "yellow": "",
            "green": "viridian", "graphite": "bark"}  # Yaru has no yellow: its orange is the nearest warm one


# ---- colours ----
def rgb(hexa):
    return tuple(int(hexa[i:i + 2], 16) for i in (0, 2, 4))


def hexa(c):
    return "".join(f"{max(0, min(255, round(v))):02x}" for v in c)


def luminance(hex_):
    def lin(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(v) for v in rgb(hex_))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    la, lb = sorted((luminance(a.lstrip("#")), luminance(b.lstrip("#"))), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def mix(a, b, t):
    return hexa(x + (y - x) * t for x, y in zip(rgb(a), rgb(b)))


def over(top, under, alpha):
    """What the screen shows: an rgb colour at this opacity over another (both rgb tuples)."""
    return tuple(t * alpha + u * (1 - alpha) for t, u in zip(top, under))


def min_alpha(surface, start, backdrop, tint, overlay, texts):
    """The least opacity >= start at which every (text, ratio) stays readable on the surface over the backdrop,
    with a tint at `overlay` opacity on top (a card or the Island's pill)."""
    alpha = start
    while alpha < 1:
        seen = hexa(over(tint, over(surface, backdrop, alpha), overlay))
        if all(contrast(text, seen) >= need for text, need in texts):
            break
        alpha = round(alpha + 0.01, 2)
    return min(alpha, 1.0)


def keyboard_accent(zones):
    """The most colourful of the keyboard's zones (the Extras window's four colours), or None."""
    best = None
    for zone in zones or ():
        if not isinstance(zone, str) or len(zone) != 6:
            continue
        try:
            h, s, v = colorsys.rgb_to_hsv(*(c / 255 for c in rgb(zone)))
        except ValueError:
            continue
        if best is None or s * v > best[0]:
            best = (s * v, zone)
    return best[1] if best else None


def fit(accent, menu):
    """Keep the accent visible on its menu (3:1, as for any control): lighter, then paler, on Dark; deeper on
    Light."""
    h, s, v = colorsys.rgb_to_hsv(*(c / 255 for c in rgb(accent)))
    dark = luminance(menu) < 0.2
    while contrast(accent, menu) < 3:
        if dark and v < 1:
            v = min(1.0, v + 0.05)
        elif dark and s > 0:
            s = max(0.0, s - 0.05)
        elif not dark and v > 0.05:
            v = max(0.0, v - 0.05)
        else:
            break
        accent = hexa(c * 255 for c in colorsys.hsv_to_rgb(h, s, v))
    return accent


def for_white(accent):
    """The accent as a fill under white text (a selected menu item, today's date): deepened to 4.5:1, as the Mac's
    selection blue is deeper than its accent blue."""
    h, s, v = colorsys.rgb_to_hsv(*(c / 255 for c in rgb(accent)))
    while contrast("ffffff", accent) < READABLE and v > 0:
        v = max(0.0, v - 0.02)
        accent = hexa(c * 255 for c in colorsys.hsv_to_rgb(h, s, v))
    return accent


def deeper(accent, by=0.08):
    h, s, v = colorsys.rgb_to_hsv(*(c / 255 for c in rgb(accent)))
    return hexa(c * 255 for c in colorsys.hsv_to_rgb(h, s, max(0.0, v - by)))


def oklab(hex_):
    def lin(v):
        v /= 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(v) for v in rgb(hex_))
    lms = [(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3),
           (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3),
           (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)]
    return (0.2104542553 * lms[0] + 0.7936177850 * lms[1] - 0.0040720468 * lms[2],
            1.9779984951 * lms[0] - 2.4285922050 * lms[1] + 0.4505937099 * lms[2],
            0.0259040371 * lms[0] + 0.7827717662 * lms[1] - 0.8086757660 * lms[2])


def yaru_for(colour, zones):
    """The Yaru accent (a name; "" is its orange) for one of our accents; the keyboard's colour takes the
    nearest one (blue while the keyboard has none)."""
    if colour in YARU_FOR:
        return YARU_FOR[colour]
    accent = keyboard_accent(zones)
    if accent is None:
        return "blue"
    lab = oklab(accent)
    return min(YARU, key=lambda name: sum((p - q) ** 2 for p, q in zip(lab, oklab(YARU[name]))))


def app_theme(style, colour, zones):
    dark = style == "dark"
    name = yaru_for(colour, zones)
    theme = "-".join(["Yaru"] + ([name] if name else []) + (["dark"] if dark else []))
    return {"color-scheme": "prefer-dark" if dark else "default", "gtk-theme": theme, "icon-theme": theme}


def appearance(choice, now):
    """Dark or Light; Auto is Light from sunrise to sunset."""
    if choice != "auto":
        return choice if choice in STYLES else "dark"
    sunrise, sunset = desktop.sun_times(now.date())
    minute = now.hour * 60 + now.minute + now.second / 60 + now.microsecond / 6e7
    return "light" if sunrise <= minute < sunset else "dark"


def tinted(base, wall, text_checks, t):
    """The base's surfaces (rgb tuples or "#hex") with `t` of the wallpaper's colour as hex, less if any
    (text, surface, ratio) would drop below its ratio. Returns (surfaces, t used)."""
    def as_rgb(v):
        return rgb(v.lstrip("#")) if isinstance(v, str) else v
    while t > 0:
        out = {k: hexa(over(wall, as_rgb(v), t)) for k, v in base.items()}
        if all(contrast(text, out[surface]) >= need for text, surface, need in text_checks):
            return out, t
        t = round(t - 0.02, 2)
    return {k: hexa(as_rgb(v)) for k, v in base.items()}, 0


def palette(style, colour, bar, menus, zones, wall=None, bar_text=None, bar_note=""):
    """Everything the look needs. style: dark or light (Auto is decided by the caller); zones: the keyboard's
    colours, or None; wall: the wallpaper's average colour (rgb) to tint with, or None; bar_text: a clear top bar's
    text colour once the wallpaper has been checked, or None (then the bar is frosted and bar_note says why)."""
    style = style if style in STYLES else "dark"
    colour = colour if colour in ACCENTS else "blue"
    bar = bar if bar in BARS else "frosted"
    menus = menus if menus in MENUS else "frosted"
    base, notes = dict(STYLES[style]), []
    dark = base["dark"]
    if bar == "clear" and not bar_text:
        bar = "frosted"
        notes.append(bar_note or "the top bar is frosted until the wallpaper is checked")
    tint_amount = 0
    if wall is not None:  # surfaces take a little of the wallpaper's colour; text must stay as readable
        checks = [(base["text"], "menu", READABLE), (base["dim"], "menu", READABLE_DIM),
                  (base["text"], "card", READABLE), (base["dim"], "raised", READABLE_DIM),
                  (base["text"], "island", READABLE), (base["dim"], "island", READABLE_DIM)]
        if bar != "clear":
            checks.append((base["panel_text"], "panel", READABLE))
        surfaces, tint_amount = tinted({k: base[k] for k in ("panel", "menu", "island", "card", "raised")},
                                       wall, checks, TINT)
        base.update({k: rgb(surfaces[k]) for k in ("panel", "menu", "island")},
                    card=f"#{surfaces['card']}", raised=f"#{surfaces['raised']}")
        ex = base["extras"]
        ex_surfaces, _ = tinted({k: ex[k] for k in ("bg", "surface", "raised")}, wall,
                                [(ex["text"], "surface", READABLE), (ex["dim"], "bg", READABLE_DIM),
                                 (ex["text"], "raised", READABLE), (ex["dim"], "surface", READABLE_DIM)], TINT_EXTRAS)
        base["extras"] = dict(ex, **{k: f"#{v}" for k, v in ex_surfaces.items()})
    if colour == "keyboard":
        accent = keyboard_accent(zones)
        if accent is None:
            accent = COLOURS["blue"][0 if dark else 1]
            notes.append("blue until the keyboard light is on")
        accent = fit(accent, hexa(base["menu"]))
    else:
        accent = fit(COLOURS[colour][0 if dark else 1], hexa(base["menu"]))
    select = for_white(accent)
    r, g, b = rgb(accent)
    tint = tuple(int(v) for v in base["tint"].split(","))
    backdrop = (255, 255, 255) if dark else (0, 0, 0)  # the worst thing to have behind: a white page
    frosted = menus == "frosted"
    card_tint = base["glass"][1] if frosted else 0  # solid cards are their own colour, checked by the tests
    if frosted:  # dim text a little nearer the text on glass, as the Mac's vibrancy does, so menus can stay clear
        base["dim"] = f"#{mix(base['dim'][1:], base['text'][1:], 0.35)}"

    def least(surface, start, overlay, text, dim_=None):
        """The least opacity >= start that keeps the text readable over a mid grey and over the worst backdrop."""
        mid, worst = [(text, READABLE)], [(text, WORST)]
        if dim_:
            mid, worst = mid + [(dim_, READABLE_DIM)], worst + [(dim_, WORST_DIM)]
        return max(min_alpha(base[surface], start, MID, tint, overlay, mid),
                   min_alpha(base[surface], start, backdrop, tint, overlay, worst))
    menu_alpha, island_alpha = ALPHA[menus][1:]
    alphas = {"panel": 0.0 if bar == "clear" else least("panel", ALPHA[bar][0], base["pill"], base["panel_text"]),
              "menu": least("menu", menu_alpha, card_tint, base["text"], base["dim"]),
              "island": least("island", island_alpha, card_tint, base["text"], base["dim"]),
              # the desktop widgets: plain see-through over the wallpaper (never blurred), as clear as text allows
              "widget": least("menu", WIDGET_ALPHA, 0, base["text"], base["dim"])}
    pal = {k: v for k, v in base.items() if isinstance(v, (str, bool))}
    pal.update({k: "rgba({},{},{},{:g})".format(*base["menu" if k == "widget" else k], a) for k, a in alphas.items()})
    bar_tint, pill = base["tint"], base["pill"]
    if bar == "clear":  # nothing behind the bar's text but the wallpaper, so its own tints follow the text
        pal["panel_text"] = bar_text
        bar_tint, pill = ("255,255,255", 0.14) if luminance(bar_text[1:]) > 0.5 else ("0,0,0", 0.10)
        shade = "0,0,0" if bar_tint == "255,255,255" else "255,255,255"
        pal["bar_shadow"] = f"0 1px 2px rgba({shade},0.5)"
    pal.update(pill=f"rgba({bar_tint},{pill:g})",
               bar_hover=f"rgba({bar_tint},0.1)" if bar == "clear" else base["hover"],
               bar_pressed=f"rgba({bar_tint},0.18)" if bar == "clear" else base["pressed"],
               alphas=alphas, accent=f"#{accent}", select=f"#{select}", on_select="#ffffff",
               select_hover=f"#{deeper(select)}", accent_line=f"rgba({r},{g},{b},0.45)",
               focus=f"rgba({r},{g},{b},0.75)", note="; ".join(notes), style=style, colour=colour, bar=bar,
               menus=menus, tinted=tint_amount > 0)
    if frosted:  # cards as tints, so they don't sit like solid blocks on the glass
        pal["card"], pal["raised"] = (f"rgba({base['tint']},{a:g})" for a in base["glass"])
    pal["extras"] = dict(base["extras"], accent=f"#{select}", onAccent="#ffffff", dark=dark, style=style)
    return pal


# ---- the shell's styles ----
CLEAR_CSS = ("/* ---- a clear top bar: a soft shadow keeps its text readable on any wallpaper ---- */\n"
             "#panel .panel-button { text-shadow: @bar_shadow@; }\n"
             "#panel .panel-button StIcon { icon-shadow: @bar_shadow@; }\n")


def toggle_svg(track, knob, on):
    """Yaru's own switch (46×26, a 20px knob with its shadow), in our colours."""
    x = 23 if on else 3
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="46" height="26">'
            f'<rect width="46" height="26" rx="13" fill="{track}"/>'
            f'<circle cx="{x + 10}" cy="14" r="10" fill="#000" fill-opacity=".2"/>'
            f'<circle cx="{x + 10}" cy="13" r="10" fill="{knob}"/></svg>')


def fill(template, tokens):
    for key, value in tokens.items():
        if isinstance(value, str):
            template = template.replace(f"@{key}@", value)
    return template


def shell_css(pal, shell, island, write_svg):
    """The add-on's stylesheet: the top bar and menus, and/or the Island. write_svg(name, text) -> file URI."""
    tokens = dict(pal)
    knob_on = "#1d1d1f" if luminance(pal["accent"][1:]) > 0.6 else "#ffffff"
    tokens["toggle_on"] = write_svg("toggle-on", toggle_svg(pal["accent"], knob_on, True))
    tokens["toggle_off"] = write_svg("toggle-off", toggle_svg(pal["track"], pal["knob"], False))
    parts = ["/* Desktop colours, written by the deskbond service. Don't edit: it's rewritten. */\n"]
    if shell:
        with open(os.path.join(HERE, "look-shell.css"), encoding="utf-8") as f:
            parts.append(fill(f.read(), tokens))
        if pal["bar"] == "clear":
            parts.append(fill(CLEAR_CSS, tokens))
    if island:
        with open(os.path.join(HERE, "look-island.css"), encoding="utf-8") as f:
            parts.append(fill(f.read(), tokens))
    return "".join(parts)


# ---- the wallpaper ----
def hidamari_video():
    """The video Hidamari is playing, or None."""
    try:
        with open(HIDAMARI, encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(cfg, dict) or cfg.get("mode") != "MODE_VIDEO":
        return None
    source = cfg.get("data_source")
    path = (source.get("Default") or next(iter(source.values()), None)) if isinstance(source, dict) else source
    if not isinstance(path, str) or not os.path.isfile(path):
        return None
    for comm in glob.glob("/proc/[0-9]*/comm"):
        try:
            with open(comm, encoding="utf-8") as f:
                if f.read().startswith(HIDAMARI_PROCESS):
                    return path
        except OSError:
            continue
    return None


def wallpaper_source(background, interface):
    """What is behind the top bar: ("video", path, mtime), ("picture", path, mtime) or None."""
    video = hidamari_video()
    if video:
        return "video", video, os.path.getmtime(video)
    dark = interface is not None and interface.get_string("color-scheme") == "prefer-dark"
    uri = background.get_string("picture-uri-dark" if dark else "picture-uri") if background is not None else ""
    path = Gio.File.new_for_uri(uri).get_path() if uri else None
    if not path or not os.path.isfile(path):
        return None
    return "picture", path, os.path.getmtime(path)


def picture_frames(path):
    """One small frame per picture; a GNOME slideshow (.xml, as the day/night wallpaper writes) gives each of its
    pictures, so the bar's text must read on all of them."""
    from PIL import Image  # only needed here
    paths = [path]
    if path.endswith(".xml"):
        with open(path, encoding="utf-8") as f:
            found = re.findall(r"<(?:file|from|to)>\s*([^<]+?)\s*</", f.read())
        paths = [p for p in dict.fromkeys(found) if os.path.isfile(p)][:4]
    frames = []
    for p in paths:
        with Image.open(p) as im:
            frames.append(im.convert("RGB").resize((FRAME_W, FRAME_H), Image.BOX).tobytes())
    return frames


def video_frames(path, run=subprocess.run):
    """VIDEO_FRAMES small frames spread over the video (ffmpeg)."""
    out = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
              capture_output=True, text=True, timeout=15)
    try:
        duration = float(out.stdout.strip())
    except ValueError:
        duration = 0.0
    frames, size = [], FRAME_W * FRAME_H * 3
    for k in range(VIDEO_FRAMES if duration > 0 else 1):
        t = duration * (k + 0.5) / VIDEO_FRAMES
        got = run(["ffmpeg", "-v", "error", "-nostdin", "-ss", f"{t:.2f}", "-i", path, "-frames:v", "1",
                   "-vf", f"scale={FRAME_W}:{FRAME_H}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                  capture_output=True, timeout=20)
        if len(got.stdout) == size:
            frames.append(got.stdout)
    return frames


def read_frames(source):
    kind, path, _mtime = source
    return video_frames(path) if kind == "video" else picture_frames(path)


def analyse(frames):
    """The wallpaper's average colour and, per frame, the strip of colours behind the top bar."""
    if not frames:
        raise ValueError("no picture could be read")
    total, count, strips = [0, 0, 0], 0, []
    for frame in frames:
        pixels = [tuple(frame[i:i + 3]) for i in range(0, len(frame), 3)]
        for i in range(3):
            total[i] += sum(p[i] for p in pixels)
        count += len(pixels)
        strips.append(pixels[:FRAME_W])
    return {"mean": tuple(t / count for t in total), "strips": strips}


def bar_text(strips):
    """A clear top bar's text colour: white or near-black, whichever reads better, if it reads at 4.5:1 on the
    strip's average and at 3:1 on all but its worst tenth (a soft shadow helps there). None if neither does."""
    blocks = [hexa(c) for strip in strips for c in strip]
    if not blocks:
        return None
    mean = hexa(tuple(sum(rgb(b)[i] for b in blocks) / len(blocks) for i in range(3)))
    best = None
    for text in BAR_TEXTS:
        ratios = sorted(contrast(text, b) for b in blocks)
        tenth = ratios[len(ratios) // 10]
        if contrast(text, mean) >= READABLE and tenth >= WORST and (best is None or tenth > best[0]):
            best = (tenth, text)
    return best[1] if best else None


# ---- Blur my Shell's settings ----
def blur_values(bar, menus):
    values = {k: dict(v) for k, v in BLUR_OFF.items()}
    values["panel"] = {"blur": bar, "pipeline": PIPELINE, "pipeline-auto-mode": False, "static-blur": False,
                       "override-background": False}
    values["popup"] = {"blur": menus, "pipeline": PIPELINE, "pipeline-auto-mode": False, "static-blur": False,
                       "override-background": False, "override-corner-radii": False, "blur-behind-dialogs": False,
                       **{f"blur-{k}": True for k in BLURRED_MENUS}, **{f"blur-{k}": False for k in UNBLURRED_POPUPS}}
    return values


def write_blur(values, schemas=None):
    """Give Blur my Shell our settings (only those that differ). Raises LookupError if they can't be read."""
    try:
        source = Gio.SettingsSchemaSource.new_from_directory(schemas or BLUR_SCHEMAS,
                                                             Gio.SettingsSchemaSource.get_default(), False)
    except GLib.Error as e:
        raise LookupError(f"Blur my Shell's settings can't be read: {e.message}") from None
    root = source.lookup(BLUR_SCHEMA, False)
    if root is None:
        raise LookupError("Blur my Shell's settings can't be read")
    settings = Gio.Settings.new_full(root, None, None)
    pipelines = settings.get_value("pipelines")
    ours = GLib.Variant.parse(GLib.VariantType.new("{sa{sv}}"), PIPELINE_ENTRY, None, None)
    if pipelines.lookup_value(PIPELINE, None) != ours.get_child_value(1):
        builder = GLib.VariantBuilder.new(GLib.VariantType.new("a{sa{sv}}"))
        for i in range(pipelines.n_children()):
            entry = pipelines.get_child_value(i)
            if entry.get_child_value(0).get_string() != PIPELINE:
                builder.add_value(entry)
        builder.add_value(ours)
        settings.set_value("pipelines", builder.end())
    for child, keys in values.items():
        schema = source.lookup(f"{BLUR_SCHEMA}.{child}", False)
        if schema is None:
            raise LookupError(f"Blur my Shell has no {child} settings")
        s = Gio.Settings.new_full(schema, None, None)
        for key, value in keys.items():
            if not schema.has_key(key):
                raise LookupError(f"Blur my Shell has no {child} setting {key}")
            current = s.get_value(key)
            if current.unpack() != value:
                s.set_value(key, GLib.Variant(current.get_type_string(), value))
    Gio.Settings.sync()


def read_json(path):
    """A small JSON object from a file of ours, or None if it's missing or damaged."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def gsettings(schema):
    source = Gio.SettingsSchemaSource.get_default()
    found = source.lookup(schema, True) if source else None
    return Gio.Settings.new_full(found, None, None) if found else None


# ---- the add-ons ----
class AddOn(desktop.AddOn):
    uuid, name = ADDON, "desktop colours"
    missing = "One step left: press Alt+F2, type r and press Enter, so GNOME finds it (or log out and in)"


class Blur(desktop.AddOn):
    uuid, name = BLUR, "Blur my Shell"
    missing = "no blur yet: Blur my Shell isn't installed or GNOME hasn't found it (Alt+F2, r)"


class Look:
    def __init__(self, desk, write_file):
        self.desktop, self.write_file = desk, write_file
        self.addon, self.blur = AddOn(desk), Blur(desk)
        self.on = self.tint = False
        self.parts = dict.fromkeys(PARTS, False)
        self.wanted = set()
        self.pick = "dark"  # the Appearance choice; self.shown: what Auto showed last
        self.shown = "dark"
        self.pal = None
        self.extras = None  # the Extras window's palette while that part is on
        self.written = None  # the stylesheet last written
        self.blur_written = None  # the (top bar, menus) Blur my Shell was last given
        self.blur_problem = ""
        self.status = {key: ok() for key in PARTS}
        self.args = None  # the last apply's, for Auto and wallpaper changes
        self.now = datetime.datetime.now  # the tests swap the clock
        self.auto_timer = 0
        self.wall = None  # analyse()'s result, or {"error": text}
        self.wall_source = self.reading = None  # where it was read from; what is being read
        self.wall_timer = 0
        self.watch = None  # (background settings, interface settings, Hidamari's file monitor) once followed
        self.run_later = lambda work: threading.Thread(target=work, daemon=True).start()
        self.deliver = GLib.idle_add
        self.zones = None
        self.interface = None  # GNOME's interface settings, once app windows are followed

    # ---- switches ----
    def apply(self, is_on, choice, zones):
        self.args = (is_on, choice, zones)
        self.on = is_on("look")
        self.wanted = {p for p in PARTS if is_on(p)}
        self.parts = {p: self.on and p in self.wanted for p in PARTS}
        self.tint = is_on("look_tint")
        showing = any(self.parts[p] for p in COLOUR_PARTS)
        self.pick = choice("look_style") if choice("look_style") in APPEARANCES else "dark"
        self.shown = appearance(self.pick, self.now())
        self.follow_auto((showing or self.parts["look_apps"]) and self.pick == "auto")
        bar = choice("look_bar")
        if showing and (self.tint or bar == "clear"):
            self.follow_wallpaper()
        wall = self.wall if self.wall and "mean" in self.wall else None
        text, note = None, ""
        if bar == "clear" and wall:
            text = bar_text(wall["strips"])
            note = "the wallpaper behind the top bar is too busy for clear, so it's frosted"
        elif bar == "clear" and self.wall:
            note = f"the wallpaper can't be read ({self.wall['error']}), so the top bar is frosted"
        self.pal = palette(self.shown, choice("look_colour"), bar, choice("look_glass"), zones,
                           wall=wall["mean"] if wall and self.tint else None, bar_text=text, bar_note=note)
        self.zones = zones
        for key, step in (("look_shell", self.apply_styles), ("look_extras", self.apply_extras),
                          ("look_apps", self.apply_apps)):
            try:
                step()
            except Exception as e:  # noqa: BLE001 - one part's trouble mustn't stop the others
                self.desktop.log(f"{key}: {type(e).__name__}: {e}")
                self.status[key] = problem(str(e) if isinstance(e, (RuntimeError, LookupError, OSError))
                                           else f"{type(e).__name__}: {e}")
        try:
            self.apply_blur()
        except Exception as e:  # noqa: BLE001 - shown in the Extras window
            self.desktop.log(f"blur: {type(e).__name__}: {e}")
            self.blur_problem = str(e) if isinstance(e, (LookupError, GLib.Error)) else f"{type(e).__name__}: {e}"

    def apply_styles(self):
        shell, island = self.parts["look_shell"], self.parts["look_island"]
        if shell or island:
            os.makedirs(LOOK_DIR, exist_ok=True)
            kept = set()

            def write_svg(name, text):
                path = os.path.join(LOOK_DIR, f"{name}-{hashlib.sha1(text.encode()).hexdigest()[:10]}.svg")
                kept.add(path)
                if not os.path.exists(path) and not self.write_file(path, text):
                    raise OSError(f"couldn't write {path}")
                return "file://" + path  # a new name per colour: GNOME keeps pictures by name
            css = shell_css(self.pal, shell, island, write_svg)
            if css != self.written or not os.path.exists(SHELL_CSS):
                if not self.write_file(SHELL_CSS, css):
                    raise OSError(f"couldn't write {SHELL_CSS}")
                self.written = css
                for old in glob.glob(os.path.join(LOOK_DIR, "toggle-*.svg")):
                    if old not in kept:
                        os.unlink(old)
        self.addon.apply(shell or island)
        for key in ("look_shell", "look_island"):
            self.status[key] = self.addon.status if self.parts[key] else ok()

    def apply_blur(self):
        """Blur my Shell on while something is frosted, given our settings first; off otherwise."""
        shell, island = self.parts["look_shell"], self.parts["look_island"]
        bar = shell and self.pal["bar"] == "frosted"
        menus = (shell or island) and self.pal["menus"] == "frosted"  # the Island is blurred as a menu
        want = bar or menus
        self.blur_problem = ""
        if want and self.blur_written != (bar, menus) and os.path.isdir(BLUR_SCHEMAS):
            write_blur(blur_values(bar, menus))
            self.blur_written = (bar, menus)
        self.blur.apply(want)

    def apply_extras(self):
        self.extras = self.pal["extras"] if self.parts["look_extras"] else None
        self.status["look_extras"] = ok("On" if self.extras else "Off")

    # ---- app windows: Ubuntu's own light or dark theme ----
    def apply_apps(self):
        """Set the app windows' theme when what we want changes (an Auto switch, a new accent), never every tick,
        so a choice made meanwhile in Ubuntu's Settings stays until then. Off: what was there before comes back,
        for each setting that still holds our value."""
        saved = read_json(APPS_BEFORE)
        want = self.parts["look_apps"]
        if not want and saved is None:
            self.status["look_apps"] = ok()
            return
        if self.interface is None:
            self.interface = gsettings(INTERFACE)
            if self.interface is None:
                raise RuntimeError("GNOME's interface settings can't be read")
        iface = self.interface
        if not want:
            ours, before = saved.get("ours") or {}, saved.get("before") or {}
            for key in APP_KEYS:
                if key in ours and key in before and iface.get_string(key) == ours[key]:
                    iface.set_string(key, before[key])
            Gio.Settings.sync()
            os.unlink(APPS_BEFORE)
            self.status["look_apps"] = ok()
            return
        theme = app_theme(self.shown, self.pal["colour"], self.zones)
        if saved is None or not isinstance(saved.get("before"), dict):
            saved = {"before": {key: iface.get_string(key) for key in APP_KEYS}}
        if saved.get("ours") != theme or not saved.get("done"):
            saved.update(ours=theme, done=False)  # written first: a crash before the end still puts it back
            if not self.write_file(APPS_BEFORE, json.dumps(saved)):
                raise OSError(f"couldn't write {APPS_BEFORE}")
            for key in APP_KEYS:
                if iface.get_string(key) != theme[key]:
                    iface.set_string(key, theme[key])
            Gio.Settings.sync()
            saved["done"] = True
            self.write_file(APPS_BEFORE, json.dumps(saved))
        accent = theme["gtk-theme"].replace("-dark", "").replace("Yaru-", "").replace("Yaru", "orange")
        self.status["look_apps"] = ok(f"On: {self.shown}, Ubuntu's {accent} accent")

    # ---- Auto: Light by day ----
    def follow_auto(self, on):
        if on and not self.auto_timer:
            self.auto_timer = GLib.timeout_add_seconds(60, self.auto_tick)  # also right after a suspend
        elif not on and self.auto_timer:
            GLib.source_remove(self.auto_timer)
            self.auto_timer = 0

    def auto_tick(self):
        if self.args and appearance("auto", self.now()) != self.shown:
            self.apply(*self.args)
            self.desktop.changed()
        return True

    # ---- the wallpaper, read in the background ----
    def follow_wallpaper(self):
        if self.watch is None:
            background = gsettings("org.gnome.desktop.background")
            interface = gsettings("org.gnome.desktop.interface")
            monitor = Gio.File.new_for_path(HIDAMARI).monitor_file(Gio.FileMonitorFlags.NONE, None)
            for obj, signal in ((background, "changed"), (interface, "changed::color-scheme"), (monitor, "changed")):
                if obj is not None:
                    obj.connect(signal, lambda *_: self.wallpaper_soon())
            self.watch = (background, interface, monitor)
        self.check_wallpaper()

    def wallpaper_soon(self):
        if not self.wall_timer:
            self.wall_timer = GLib.timeout_add(1000, self.wallpaper_timeout)  # Hidamari writes in steps

    def wallpaper_timeout(self):
        self.wall_timer = 0
        if self.check_wallpaper() and self.args:
            self.apply(*self.args)
            self.desktop.changed()
        return False

    def check_wallpaper(self):
        """Start reading the wallpaper if it changed. True if what is known changed right away (none left)."""
        try:
            source = wallpaper_source(*self.watch[:2])
        except OSError:
            source = None
        if self.reading or (source == self.wall_source and self.wall is not None):
            return False  # being read (its end checks again), or known
        if source is None:
            self.wall_source, self.wall = None, {"error": "no wallpaper picture"}
            return True
        self.reading = source

        def work():
            try:
                result = analyse(read_frames(source))
            except Exception as e:  # noqa: BLE001 - any picture trouble just means no tint
                result = {"error": f"{type(e).__name__}: {e}"}
            self.deliver(self.wallpaper_read, source, result)
        self.run_later(work)
        return False

    def wallpaper_read(self, source, result):
        self.reading = None
        self.wall_source, self.wall = source, result
        if self.args:
            self.apply(*self.args)
            self.desktop.changed()
        return False

    # ---- the Extras window ----
    def status_rows(self):
        pal, rows = self.pal, {}
        if not self.on or pal is None:
            rows["look"] = ok()
        else:
            name = f"Auto ({self.shown} now)" if self.pick == "auto" else APPEARANCE_NAMES[self.pick]
            glass = (f"{pal['bar']} top bar and menus" if pal["bar"] == pal["menus"]
                     else f"{pal['bar']} top bar, {pal['menus']} menus")
            text = f"On: {name}, {ACCENT_NAMES[pal['colour']]} accent, {glass}" + (", wallpaper tint" if pal["tinted"] else "")
            notes = [pal["note"]] if pal["note"] else []
            blur = self.blur.status
            if self.blur.on and blur["text"] != "On":
                notes.append(blur["text"])
            if self.blur_problem:
                notes.append(self.blur_problem)
            rows["look"] = (problem if self.blur_problem or blur.get("problem") else ok)(
                text + (f" ({'; '.join(notes)})" if notes else ""))
        for part in PARTS:
            live = self.status[part]
            if part in ("look_shell", "look_island") and not live.get("problem"):
                live = self.addon.status  # it changes after GNOME answers
            rows[part] = live if self.parts[part] else ok("On, but desktop colours are off"
                                                          if not self.on and part in self.wanted else "Off")
        if not self.tint:
            rows["look_tint"] = ok("Off")
        elif not self.on:
            rows["look_tint"] = ok("On, but desktop colours are off")
        elif pal is not None and pal["tinted"]:
            rows["look_tint"] = ok("On")
        elif self.wall and "error" in self.wall:
            rows["look_tint"] = ok(f"On, but the wallpaper can't be read ({self.wall['error']})")
        elif self.wall:
            rows["look_tint"] = ok("On, but the wallpaper's colour would make text harder to read, so it's left out")
        else:
            rows["look_tint"] = ok("On (reading the wallpaper)")
        return rows

    def stop(self):
        self.addon.stop()
        self.blur.stop()
        for timer in (self.auto_timer, self.wall_timer):
            if timer:
                GLib.source_remove(timer)
        self.auto_timer = self.wall_timer = 0
