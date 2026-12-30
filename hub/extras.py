#!/usr/bin/python3
"""deskbond - the service behind Deskbond's window, plus live captions.

  extras.py                   the hub, on the main laptop (deskbond.service)
  extras.py --agent           the other laptop's side, started over SSH by the hub (run-agent.sh)
  extras.py captions toggle   switch live captions on or off on this laptop (a keyboard shortcut)
  extras.py clipboard show    open the clipboard history on the main laptop (Super+V, while it is on)

Deskbond's window is a local addition to the patched Deskflow. It shows what the hub lists in
extras-catalog.json (in Deskflow's config folder), saves the user's switches in extras.json next
to it, and shows what the helpers report in
$XDG_RUNTIME_DIR/app/org.deskflow.deskflow/extras-status/<helper>.json. Its buttons leave a
request file in .../extras-actions/, and the hub runs the matching allow-listed command.

Who follows which switch:
  clipboard, files, drag, progress_panel,  clipsync, on both laptops (it passes them on)
  auto_unstick
  deskflow_watchdog                        this program, on the main laptop
  peer_screen                          second-screen, when it is asked to open the view
  captions, captions_language              this program
  smooth_screen, fonts, rounded_corners,   this program, on the main laptop (desktop.py)
  startup_desktop                          (with our GNOME add-on startup@deskbond)
  day_night_wallpaper, day/night_picture
  clipboard_history, clipboard_pick        this program, on the main laptop (cliphistory.py)
  lights, lights_*                         this program, on the main laptop (lights.py), with our driver
                                           omen-lights
  island, island_*                         this program, on the main laptop (island.py), with the GNOME
                                           add-on island@deskbond, which reads them itself
  look, look_*                             this program, on the main laptop (look.py)
  spotlight, spotlight_*                   this program, on the main laptop (spotlight.py), with the GNOME
                                           add-on spotlight@deskbond, which reads them itself
  quicklook, gestures, gestures_fingers    this program, on the main laptop (mactouch.py)
  effects, effects_*                       this program, on the main laptop (mactouch.py), with two reviewed GNOME
                                           add-ons by hermes83 (genie minimize, wobbly windows)
  widgets, widgets_*                       this program, on the main laptop (widgets.py), with the GNOME add-on
                                           widgets@deskbond, which reads them itself
Rows with a "locked" reason can't be switched in the window; second-screen's own "disabled"
list keeps those modes off as well.

Live captions: each laptop records what it plays (the default output's monitor, with parec) and
the speech engine (speech.py, on the main laptop's graphics card) turns it into text, which a bar at the
bottom of that laptop's screen shows. The other laptop sends its audio over the agent's SSH session.
Audio is only ever held in memory, and caption text is never logged.
"""
import collections
import glob
import json
import os
import signal
import socket
import struct
import subprocess
import sys
import threading
import time

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # -I leaves our own folder out
import config  # noqa: E402

CFG = config.load()
HOME = os.path.expanduser("~")
ROLE = "agent" if "--agent" in sys.argv else "cli" if sys.argv[1:2] in (["captions"], ["clipboard"]) else "hub"
CONFIG_DIR = os.path.join(HOME, ".var/app/org.deskflow.deskflow/config/Deskflow")
SETTINGS_FILE = os.path.join(CONFIG_DIR, "extras.json")
CATALOG_FILE = os.path.join(CONFIG_DIR, "extras-catalog.json")
LAYOUT_FILE = os.path.join(CONFIG_DIR, "Deskflow.conf")
RUNTIME = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
APP_RUNTIME = os.path.join(RUNTIME, "app/org.deskflow.deskflow")
STATUS_FILE = os.path.join(APP_RUNTIME, "extras-status", "extras.json")
ACTIONS_DIR = os.path.join(APP_RUNTIME, "extras-actions")
SOCKET_PATH = os.path.join(RUNTIME, "deskbond.sock")
# The EXTRAS_* variables are only for tests.
VENV_PYTHON = os.environ.get("EXTRAS_PYTHON") or os.path.join(HERE, "venv/bin/python")
SPEECH = os.path.join(HERE, "speech.py")
PEER_SSH = json.loads(os.environ["EXTRAS_SSH"]) if os.environ.get("EXTRAS_SSH") else config.ssh(CFG)
AGENT_COMMAND = os.environ.get("EXTRAS_AGENT_COMMAND") or ".local/share/deskbond/hub/run-agent.sh"

DESKFLOW_PORT = 24800
WATCHDOG_EVERY = 5  # seconds between looks at Deskflow's port
WATCHDOG_STUCK = 30  # seconds a laptop may wait to be let in before Deskflow is restarted
WATCHDOG_GAP = 120  # seconds at least between two restarts
# In its own systemd unit, so Deskflow doesn't belong to (and stop with) this service.
RESTART_DESKFLOW = ["systemd-run", "--user", "--collect", "--quiet", "--", "/bin/sh", "-c",
                    "pkill -TERM -u $(id -u) -x deskflow; sleep 3; pkill -KILL -u $(id -u) -x 'deskflow(-core)?'; sleep 1; "
                    "exec flatpak run --branch=stable --arch=x86_64 --command=deskflow org.deskflow.deskflow"]
# File drags leave at the side the other laptop is on: clipsync reads that when it starts.
RESTART_CLIPSYNC = json.loads(os.environ.get("EXTRAS_CLIPSYNC", "null")) or [
    "systemctl", "--user", "--no-block", "try-restart", "deskbond-clipsync.service"]
STATUS_EVERY = 10  # seconds; Deskbond's window calls a report older than 30 s stale
ACTION_TIMEOUT = 30  # seconds an action may run
ACTION_MAX_AGE = 120  # seconds; older requests (say, from before a restart) are dropped
ENGINE_IDLE = int(os.environ.get("EXTRAS_ENGINE_IDLE") or 120)  # seconds the speech engine stays
# loaded after the last captions are switched off
ENGINE_RETRIES = 3  # failed starts in a row before the hub stops trying
LINK_RETRY = (10, 30, 60)  # seconds between tries to reach the other laptop
AUDIO_CHUNK = 3200  # bytes: 100 ms of 16 kHz mono s16le
MAX_QUEUED = 2 * 1024 * 1024  # bytes waiting for a slow pipe before audio is dropped

CATALOG = {
    "version": 1,
    "machines": {"here": "{here}", "peer": "{peer}"},
    "sections": [
        {"title": "Between the laptops", "icon": "laptop", "rows": [
            {"key": "clipboard", "label": "Clipboard sync", "default": True,
             "help": "Copy text or an image on one laptop and paste it on the other."},
            {"key": "files", "label": "Copy files and folders", "default": True,
             "help": "Files and folders copied in Files can be pasted on the other laptop."},
            {"key": "files_send", "label": "Send copied files", "default": "paste",
             "choices": [{"value": "paste", "label": "When I paste on the other laptop"},
                         {"value": "copy", "label": "As soon as I copy them"}],
             "help": "When I paste: Ctrl+C only copies. Ctrl+V on the other laptop brings the files over "
                     "and pastes them once they have arrived."},
            {"key": "drag", "label": "Drag files across", "default": True,
             "help": "Drag files over the edge of the screen and drop them on the other laptop."},
            {"key": "progress_panel", "label": "Copy progress panel", "default": True,
             "help": "Shows how a copy is going, in the bottom-right corner of both screens."},
            {"key": "auto_unstick", "label": "Unstick {peer} keys by itself", "default": True,
             "help": "Each time the cursor comes back to {here}, release any keys left held down on "
                     "{peer}. A stuck Alt or Shift there turns clicks into moving windows."},
            {"key": "deskflow_watchdog", "label": "Restart mouse sharing if it gets stuck", "default": True,
             "help": "If {peer} knocks for 30 seconds and isn't let in, restart mouse sharing."},
        ]},
        {"title": "Screens", "icon": "video-display", "rows": [
            {"key": "peer_screen", "label": "{peer} Screen", "default": True,
             "help": "Show {peer}'s screen in a window on {here} (app menu: {peer} Screen)."},
            {"key": "extend", "label": "Extend to {peer}",
             "help": "Use {peer} as a second monitor for {here}.",
             "locked": "Off for safety: the virtual display it uses froze the screen in testing."},
            {"key": "show", "label": "{here} Screen on {peer}",
             "help": "Show {here}'s screen on {peer} and use it from there.",
             "locked": "Off: {peer}'s mouse and keyboard could loop back through mouse sharing."},
        ]},
        {"title": "Live captions", "icon": "media-view-subtitles", "rows": [
            {"key": "captions", "label": "Live captions", "machines": ["here", "peer"],
             "default": {"here": False, "peer": False},
             "help": "Subtitles at the bottom of the screen for whatever that laptop plays: Teams calls, "
                     "YouTube, videos. Ctrl+Alt+C switches them on that laptop. The speech is recognised "
                     "on {here}'s graphics card; audio is never saved."},
            {"key": "captions_language", "label": "Caption language", "default": "english",
             "choices": [{"value": "english", "label": "Always English (translate)"},
                         {"value": "as_spoken", "label": "As spoken"}],
             "help": "Always English translates Urdu and other languages as they are spoken."},
        ]},
        {"title": "Screen and look", "icon": "preferences-desktop-appearance", "rows": [
            {"key": "smooth_screen", "label": "Smooth screen", "default": False,
             "help": "The screen's fastest rate on the charger, for smoother scrolling and animations; 60 Hz on battery, "
                     "to save power. The screen blinks for a moment when it switches."},
            {"key": "fonts", "label": "Modern fonts", "default": False,
             "help": "Inter for menus and windows, JetBrains Mono for terminals. Your sizes are kept, "
                     "and switching off puts your earlier fonts back."},
            {"key": "rounded_corners", "label": "Rounded window corners", "default": False,
             "help": "Rounds the corners of every window, using the GNOME add-on Rounded Window Corners "
                     "Reborn (install it once with the button at the bottom)."},
            {"key": "startup_desktop", "label": "Start on the desktop after login", "default": False,
             "help": "After you log in, GNOME shows your desktop, not the overview, as Ubuntu's dock asks. Without "
                     "this, the add-ons that start before the dock can make it miss its moment. Follows the dock's "
                     "own \u201cShow overview on startup\u201d setting."},
            {"key": "day_night_wallpaper", "label": "Day-and-night wallpaper", "default": False,
             "help": "Fades from the night picture to the day picture around sunrise, and back around "
                     "sunset where you are. Switching off puts your earlier wallpaper back."},
            # The day and night picture rows are added by the hub, from the Pictures folder.
        ]},
        {"title": "Clipboard history", "icon": "edit-paste", "master": "clipboard_history", "rows": [
            {"key": "clipboard_history", "label": "Clipboard history (Super+V)", "default": False,
             "help": "Super+V lists what you copied recently, text and pictures, and you pick one. Kept "
                     "in memory only, never saved; password-manager copies are skipped. While it's on, "
                     "Super+M opens the notifications."},
            {"key": "clipboard_pick", "label": "Picking an item", "default": "paste",
             "choices": [{"value": "paste", "label": "Pastes it where you were"},
                         {"value": "copy", "label": "Only copies it"}],
             "help": "In VS Code's terminal, paste with Ctrl+Shift+V yourself."},
        ]},
        {"title": "Keyboard lights", "icon": "keyboard-brightness", "master": "lights", "rows": [
            {"key": "lights", "label": "Keyboard lights (everything)", "default": False,
             "help": "Colours and effects for your keyboard; you pick them in the Keyboard Lights window or the Island's "
                     "Lights tab. Off: "
                     "the keyboard gets back the colours it had before."},
            {"key": "lights_music", "label": "Take the song's colour", "default": True,
             "help": "While music plays, the keyboard takes the colour of the song's cover. Needs the Island on."},
            {"key": "lights_timer", "label": "Flash when a timer ends", "default": True,
             "help": "A few white flashes when the Island's timer is done."},
            {"key": "lights_memory", "label": "Amber when memory is nearly full", "default": True,
             "help": "The keyboard breathes amber until there is room again. Needs the Island on."},
            {"key": "lights_apps", "label": "Per-app looks", "default": True,
             "help": "While an app is in front, the keyboard wears the look you saved for it in the Keyboard Lights "
                     "window (button below)."},
        ]},
        {"title": "Island", "icon": "island-pill", "master": "island", "rows": [
            {"key": "island", "label": "Island (everything)", "default": False,
             "help": "The live pill in the top bar that opens into a panel when you point at it. Off: "
                     "GNOME's own clock and popups come back. Your choices below are kept."},
            {"key": "island_music", "label": "Pill: music", "short": "Music", "group": "In the pill", "default": True,
             "help": "The cover, moving bars and a new song's title while something plays."},
            {"key": "island_volume", "label": "Pill: volume", "short": "Volume", "group": "In the pill", "default": True,
             "help": "A small level bar in the pill instead of GNOME's box in the middle of the screen."},
            {"key": "island_brightness", "label": "Pill: brightness", "short": "Brightness", "group": "In the pill", "default": True,
             "help": "The same, for the screen's brightness."},
            {"key": "island_charger", "label": "Pill: charger", "short": "Charger", "group": "In the pill", "default": True,
             "help": "Says “Charging” or “On battery”, with the percentage, when you plug in or unplug."},
            {"key": "island_countdown", "label": "Pill: timer countdown", "short": "Timer countdown", "group": "In the pill", "default": True,
             "help": "The time left on a running timer, next to the clock."},
            {"key": "island_memory", "label": "Pill: memory warning", "short": "Memory warning", "group": "In the pill", "default": True,
             "help": "Warns before the memory is full, and names the app that holds the most. It never "
                     "closes anything."},
            {"key": "island_tab_calendar", "label": "Tab: Calendar", "short": "Calendar", "group": "Tabs", "default": True,
             "help": "The month, the day's events, and reminders in your own words, like “call mum 6pm”."},
            {"key": "island_tab_music", "label": "Tab: Music", "short": "Music", "group": "Tabs", "default": True,
             "help": "The big cover, play, pause, next, and a bar to jump within the song."},
            {"key": "island_tab_laptops", "label": "Tab: Laptops", "short": "Laptops", "group": "Tabs", "default": True,
             "help": "Is {peer} connected, what is being copied, and buttons for its screen, "
                     "captions and stuck keys."},
            {"key": "island_tab_shelf", "label": "Tab: File shelf", "short": "File shelf", "group": "Tabs", "default": True,
             "help": "Drop files on the island to park them, and drag them out later. It only remembers "
                     "where they are."},
            {"key": "island_tab_timer", "label": "Tab: Timer", "short": "Timer", "group": "Tabs", "default": True,
             "help": "A countdown and a stopwatch. Switching this off stops a running timer."},
            {"key": "island_tab_health", "label": "Tab: Laptop health", "short": "Laptop health", "group": "Tabs", "default": True,
             "help": "Memory, processor, graphics card, temperature, battery, and the apps that use the "
                     "most memory."},
            {"key": "island_tab_clipboard", "label": "Tab: Clipboard", "short": "Clipboard", "group": "Tabs", "default": True,
             "help": "Your last 20 copies; a click pastes one. Needs the clipboard history above."},
            {"key": "island_tab_notes", "label": "Tab: Notes", "short": "Notes", "group": "Tabs", "default": True,
             "help": "A scratch pad that saves itself. Your notes are kept while this is off."},
            {"key": "island_tab_lights", "label": "Tab: Lights", "short": "Lights", "group": "Tabs", "default": True,
             "help": "Colours, effects, brightness and speed of the keyboard lights."},
            {"key": "island_tab_phone", "label": "Tab: Phone", "short": "Phone", "group": "Tabs", "default": True,
             "help": "Your phone (paired in GSConnect): its battery, ring it, send it the clipboard, open the phone "
                     "mirror, and send files: drag them onto the Island, hold them over Phone, drop. Nothing on the phone "
                     "is changed."},
        ]},
        {"title": "Desktop colours", "icon": "preferences-color", "master": "look", "rows": [
            {"key": "look", "label": "Desktop colours (everything)", "default": False,
             "help": "Mac-style colours for the top bar, menus, the Island and this window: Dark, Light or Auto, an "
                     "accent colour, frosted glass and a tint of your wallpaper. Only colours change: sizes, corners "
                     "and the dock stay as they are. Off: back to before."},
            {"key": "look_style", "label": "Appearance", "default": "dark",
             "choices": [{"value": "dark", "label": "Dark"}, {"value": "light", "label": "Light"},
                         {"value": "auto", "label": "Auto (Light by day)"}],
             "help": "Auto is Light from sunrise to sunset and Dark at night."},
            {"key": "look_colour", "label": "Accent", "default": "blue",
             "choices": [{"value": "blue", "label": "Blue"}, {"value": "purple", "label": "Purple"},
                         {"value": "pink", "label": "Pink"}, {"value": "red", "label": "Red"},
                         {"value": "orange", "label": "Orange"}, {"value": "yellow", "label": "Yellow"},
                         {"value": "green", "label": "Green"}, {"value": "graphite", "label": "Graphite"},
                         {"value": "keyboard", "label": "The keyboard's colour"}],
             "help": "For the item under the pointer, switches, selections and today's date (the Mac's own colours). "
                     "The keyboard's colour follows the Lights tab."},
            {"key": "look_bar", "label": "Top bar", "default": "frosted",
             "choices": [{"value": "frosted", "label": "Frosted"}, {"value": "clear", "label": "Clear"},
                         {"value": "solid", "label": "Solid"}],
             "help": "Frosted blurs what's behind it. Clear has no background: its text turns white or black to suit "
                     "the wallpaper, and it stays frosted if the wallpaper is too busy for that."},
            {"key": "look_glass", "label": "Menus", "default": "frosted",
             "choices": [{"value": "frosted", "label": "Frosted"}, {"value": "solid", "label": "Solid"}],
             "help": "Menus, quick settings, the calendar, notifications and the Island. Frosted blurs what's behind "
                     "them; text always stays readable."},
            {"key": "look_tint", "label": "Wallpaper tint", "default": True,
             "help": "Bars, menus and this window take a little of the wallpaper's colour, as on a Mac."},
            {"key": "look_shell", "label": "Top bar and menus", "short": "Top bar and menus", "group": "Parts", "default": True,
             "help": "The top bar, quick settings, the calendar, notifications and every tray menu."},
            {"key": "look_island", "label": "Island", "short": "Island", "group": "Parts", "default": True,
             "help": "The Island's pill and panel."},
            {"key": "look_extras", "label": "Deskbond's window", "short": "Deskbond's window", "group": "Parts", "default": True,
             "help": "This window (colours only)."},
            {"key": "look_apps", "label": "App windows", "short": "App windows", "group": "Parts", "default": False,
             "help": "Files, Settings and other apps go light or dark with the Appearance above (Auto too), in Ubuntu's "
                     "colour nearest your accent. Off: your own theme comes back."},
        ]},
        {"title": "Spotlight", "icon": "edit-find", "master": "spotlight", "rows": [
            {"key": "spotlight", "label": "Spotlight (everything)", "default": False,
             "help": "Super+Space opens a search bar in the middle of the screen, as on a Mac: type, then Enter opens the "
                     "top hit. Esc clears, then closes. Super+Space stops switching keyboard layouts meanwhile (you have "
                     "one)."},
            {"key": "spotlight_apps", "label": "Apps", "short": "Apps", "group": "Results", "default": True,
             "help": "Your apps, and actions like Lock or Power off."},
            {"key": "spotlight_calculator", "label": "Maths and units", "short": "Maths and units", "group": "Results",
             "default": True, "help": "Sums and conversions, like 12*7 or 5 km in miles (GNOME's Calculator). Enter copies "
                                      "the answer."},
            {"key": "spotlight_settings", "label": "Settings", "short": "Settings", "group": "Results", "default": True,
             "help": "Pages of GNOME's Settings, like Wi-Fi or Sound."},
            {"key": "spotlight_files", "label": "Files and folders", "short": "Files and folders", "group": "Results",
             "default": True, "help": "From Files (GNOME's file search)."},
            {"key": "spotlight_calendar", "label": "Calendar events", "short": "Calendar events", "group": "Results",
             "default": True, "help": "From GNOME's Calendar."},
            {"key": "spotlight_more", "label": "Characters, clocks, terminal", "short": "Characters, clocks, terminal",
             "group": "Results", "default": True, "help": "Emoji and symbols, world clocks and open terminal tabs."},
        ]},
        {"title": "Desktop widgets", "icon": "view-grid", "master": "widgets", "rows": [
            {"key": "widgets", "label": "Desktop widgets (everything)", "default": False,
             "help": "A clock, the calendar, the weather and the batteries on the desktop, over your wallpaper and under "
                     "your windows, as on a Mac. Clicks go through them to your desktop icons."},
            {"key": "widgets_clock", "label": "Clock", "short": "Clock", "group": "Widgets", "default": True,
             "help": "The time, the day and the date."},
            {"key": "widgets_calendar", "label": "Calendar", "short": "Calendar", "group": "Widgets", "default": True,
             "help": "This month, and what's next in your calendar today and tomorrow."},
            {"key": "widgets_weather", "label": "Weather", "short": "Weather", "group": "Widgets", "default": True,
             "help": "Your city's weather from Open-Meteo, every 30 minutes (only the city's position is sent)."},
            {"key": "widgets_battery", "label": "Batteries", "short": "Batteries", "group": "Widgets", "default": True,
             "help": "This laptop's battery, and your phone's when GSConnect has it connected."},
            {"key": "widgets_corner", "label": "Where", "default": "top-left",
             "choices": [{"value": "top-left", "label": "Top left"}, {"value": "top-right", "label": "Top right"},
                         {"value": "bottom-left", "label": "Bottom left"}, {"value": "bottom-right", "label": "Bottom right"}],
             "help": "Picking a corner puts them back there after you've dragged them."},
            {"key": "widgets_move", "label": "Move them by dragging", "default": False,
             "help": "While this is on, drag the widgets anywhere on the desktop; they stay where you leave them. Switch it "
                     "off again so clicks go through to your desktop icons."},
        ]},
        {"title": "Mac touches", "icon": "input-touchpad", "rows": [
            {"key": "quicklook", "label": "Quick Look (Space in Files)", "default": True,
             "help": "In Files, press Space to preview the file you picked; Space again closes it."},
            {"key": "gestures", "label": "Touchpad gestures", "default": False,
             "help": "Swipe up for the overview, down to go back, left and right to change desktops. Needs Touchégg "
                     "and the X11 Gestures add-on; Touchégg's own gestures rest while this is on."},
            {"key": "gestures_fingers", "label": "Fingers for swiping", "default": "3",
             "choices": [{"value": "3", "label": "Three"}, {"value": "4", "label": "Four"}],
             "help": "How many fingers a swipe takes."},
        ]},
        {"title": "Window effects", "icon": "focus-windows", "master": "effects", "rows": [
            {"key": "effects", "label": "Window effects (everything)", "default": False,
             "help": "Mac-style motion for your windows. Needs GNOME's animations on (Settings → Accessibility: Reduce "
                     "Animation off)."},
            {"key": "effects_genie", "label": "Genie minimize", "short": "Genie minimize", "group": "Effects",
             "default": True,
             "help": "Minimising pours the window into its dock icon, and it pours back out when you open it again."},
            {"key": "effects_wobbly", "label": "Wobbly windows", "short": "Wobbly windows", "group": "Effects",
             "default": True, "help": "Windows wobble like jelly while you drag them, and settle when you let go."},
        ]},
    ],
    "actions": [
        {"key": "unstick-keys", "icon": "input-keyboard", "label": "Unstick {peer} keys",
         "help": "If typing on {peer} acts strangely (switching tabs, selecting things), "
                 "release any keys stuck down there."},
        {"key": "clear-clipboard-history", "icon": "edit-paste", "label": "Clear clipboard history",
         "help": "Forget everything in the clipboard history now."},
        {"key": "install-rounded-corners", "icon": "preferences-desktop-appearance", "label": "Install the rounded corners add-on",
         "help": "Downloads Rounded Window Corners Reborn from extensions.gnome.org. GNOME asks you "
                 "to confirm first."},
        {"key": "island-all-on", "icon": "island-pill", "label": "Island: switch every part on",
         "help": "Switches on the Island and all its pill parts and tabs."},
        {"key": "open-lights", "icon": "keyboard-brightness", "label": "Open Keyboard Lights",
         "help": "The keyboard lights in a window of their own: colours, effects, saved looks, a look per app and "
                 "screen sync."},
    ],
}
LOOK_SECTION = "Screen and look"
LIGHTS_DEVICE = os.environ.get("EXTRAS_LIGHTS") or "/sys/devices/platform/omen-lights"


def convert_old(saved):
    """Switches saved before Deskbond had its name used other names for the two laptops."""
    old = {"omen": "here", "latitude": "peer"}
    out = {"peer_screen" if k == "latitude_screen" else k: v for k, v in saved.items() if k != "latitude_screen" or "peer_screen" not in saved}
    if isinstance(out.get("captions"), dict):
        per = out["captions"]
        out["captions"] = {old.get(k, k): v for k, v in per.items() if k not in old or old[k] not in per}
    return out


# The only commands a request file can start.
ACTIONS = {"unstick-keys": [os.path.join(os.path.dirname(HERE), "bin/unstick-peer-keys")]}


def build_catalog(extra_look_rows=()):
    """CATALOG, with rows that depend on this laptop (the pictures to pick from) added."""
    names = {k: json.dumps(CFG[k])[1:-1] for k in ("here", "peer")}
    catalog = json.loads(config.fill(json.dumps(CATALOG), names))
    if not os.path.isdir(LIGHTS_DEVICE):  # no driver for this keyboard: no switches for it either
        catalog["sections"] = [s for s in catalog["sections"] if s.get("master") != "lights"]
        catalog["actions"] = [a for a in catalog["actions"] if a["key"] != "open-lights"]
        for section in catalog["sections"]:
            section["rows"] = [r for r in section["rows"] if r["key"] != "island_tab_lights"]
    for section in catalog["sections"]:
        if section["title"] == LOOK_SECTION:
            section["rows"].extend(extra_look_rows)
    for item in catalog["sections"] + catalog["actions"]:
        svg = icon_svg(item.get("icon", ""))
        if svg:
            item["icon_svg"] = svg
    return catalog


PILL_SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 16 16"><rect x="0.5" y="4.5" width="15" height="7" rx="3.5" fill="#000"/></svg>'


def icon_svg(name):
    """A symbolic icon's SVG text, for Deskbond's window to draw in its own colours ("" if none)."""
    if name == "island-pill":
        return PILL_SVG
    if not name or "/" in name:
        return ""
    for pattern in ("/usr/share/icons/Adwaita/symbolic/*/{}-symbolic.svg", "/usr/share/icons/Yaru/scalable/*/{}-symbolic.svg"):
        for path in sorted(glob.glob(pattern.format(name))):
            try:
                if os.path.getsize(path) <= 16384:
                    with open(path, encoding="utf-8") as f:
                        return f.read()
            except OSError:
                pass
    return ""


# Yaru's accent colours, by the theme's name (Yaru-magenta-dark → magenta).
YARU_ACCENTS = {"": "e95420", "bark": "787859", "sage": "657b69", "olive": "4b8501", "viridian": "03875b",
                "prussiangreen": "308280", "blue": "0073e5", "purple": "7764d8", "magenta": "b34cb3", "red": "da3450"}


def desktop_accent(theme):
    parts = theme.split("-")
    if parts[0] != "Yaru":
        return None
    parts = [p for p in parts[1:] if p != "dark"]
    return YARU_ACCENTS.get(parts[0] if parts else "")


def defaults_of(catalog):
    return {row["key"]: row.get("default") for section in catalog["sections"]
            for row in section["rows"] if "locked" not in row}


DEFAULTS = defaults_of(CATALOG)


def log(msg):
    try:
        print(f"deskbond[{ROLE}]: {msg}", file=sys.stderr, flush=True)
    except (OSError, ValueError):
        try:
            sys.stderr = open(os.devnull, "w")  # noqa: SIM115 - stderr was a pipe that is gone
        except OSError:
            pass


def write_file(path, text):
    """Replace a small file in one go, so a reader never sees half of it."""
    tmp = f"{path}.{os.getpid()}.tmp"
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
        return True
    except OSError as e:
        log(f"could not write {path}: {e.strerror or e}")
        try:
            os.unlink(tmp)
        except OSError:
            pass
        return False


# ---- frames: a 4-byte length, a JSON header, then the header's "bytes" of payload ----
def frame(header, payload=b""):
    if payload:
        header = dict(header, bytes=len(payload))
    data = json.dumps(header).encode()
    return struct.pack(">I", len(data)) + data + payload


class FrameReader:
    def __init__(self):
        self.buf = bytearray()

    def feed(self, data):
        self.buf += data
        while len(self.buf) >= 4:
            (n,) = struct.unpack(">I", self.buf[:4])
            if n > 65536:
                raise ValueError("frame header too large")
            if len(self.buf) < 4 + n:
                return
            header = json.loads(self.buf[4: 4 + n])
            size = int(header.get("bytes", 0))
            if size < 0 or size > 4 * 1024 * 1024:
                raise ValueError("frame payload too large")
            if len(self.buf) < 4 + n + size:
                return
            payload = bytes(self.buf[4 + n: 4 + n + size])
            del self.buf[: 4 + n + size]
            yield header, payload


class Pipe:
    """Writes to a pipe without ever blocking the main loop. If the other end falls far behind,
    droppable writes (audio) are skipped rather than piling up."""

    def __init__(self, fileobj, name):
        # The file object owns the descriptor: closing goes through it, so the descriptor is
        # closed exactly once (a second close could hit an unrelated file opened since).
        self.fileobj, self.fd, self.name = fileobj, fileobj.fileno(), name
        os.set_blocking(self.fd, False)
        self.out = bytearray()
        self.watch = None
        self.dropped = 0
        self.broken = False

    def send(self, data, droppable=False):
        if self.broken:
            return False
        if droppable and len(self.out) > MAX_QUEUED:
            self.dropped += 1
            if self.dropped in (1, 100, 1000):
                log(f"{self.name}: falling behind, dropped {self.dropped} audio chunks")
            return False
        self.out += data
        self.flush()
        return not self.broken

    def flush(self, *_args):
        while self.out:
            try:
                n = os.write(self.fd, self.out[:65536])
            except BlockingIOError:
                break
            except OSError:
                self.broken = True
                self.out.clear()
                break
            del self.out[:n]
        if self.out and self.watch is None and not self.broken:
            self.watch = GLib.io_add_watch(self.fd, GLib.PRIORITY_DEFAULT, GLib.IO_OUT | GLib.IO_ERR | GLib.IO_HUP,
                                           self.on_writable)
        return False

    def on_writable(self, _fd, cond):
        self.watch = None
        if cond & (GLib.IO_ERR | GLib.IO_HUP):
            self.broken = True
            self.out.clear()
            return False
        self.flush()
        return False

    def close(self):
        if self.watch is not None:
            GLib.source_remove(self.watch)
            self.watch = None
        self.broken = True
        self.out.clear()
        try:
            self.fileobj.close()
        except OSError:
            pass


# ---- recording what a laptop plays ----
class AudioCapture:
    """Records the default output's monitor (what the speakers or headphones play) as 16 kHz
    mono s16le, and follows the default output when it changes (headphones plugged in, say).
    Captions use it as it is; the keyboard's music effects (lightshub.py) start one of their own.
    command: a recorder in place of parec (the tests' tone maker)."""

    def __init__(self, on_audio, on_problem, rate=16000, chunk=AUDIO_CHUNK, name="Deskbond captions",
                 command=None):
        self.on_audio, self.on_problem = on_audio, on_problem
        self.rate, self.chunk, self.name, self.command = rate, chunk, name, command
        self.proc = self.watch = self.timer = None
        self.sink = None
        self.failures = 0
        self.reported = False  # a problem was reported and hasn't cleared yet
        self.buf = bytearray()

    @property
    def running(self):
        return self.timer is not None

    def start(self):
        if self.timer is None:
            self.failures = 0
            self.timer = GLib.timeout_add_seconds(2, self.check)
            self.spawn()

    def stop(self):
        if self.timer is not None:
            GLib.source_remove(self.timer)
            self.timer = None
        self.kill()

    def kill(self):
        if self.watch is not None:
            GLib.source_remove(self.watch)
            self.watch = None
        if self.proc is not None:
            self.proc.kill()
            self.proc.wait()
            self.proc.stdout.close()
            self.proc = None
        self.buf.clear()

    @staticmethod
    def default_sink():
        try:
            out = subprocess.run(["pactl", "get-default-sink"], capture_output=True, text=True, timeout=3)
        except (OSError, subprocess.TimeoutExpired):
            return None
        return out.stdout.strip() or None

    def spawn(self):
        self.kill()
        self.sink = self.default_sink() or ("stand-in" if self.command else None)
        if not self.sink:
            self.reported = True
            self.on_problem("No sound output found")
            return
        latency = max(20, self.chunk * 1000 // (2 * self.rate))
        try:
            self.proc = subprocess.Popen(
                self.command or ["parec", "--format=s16le", f"--rate={self.rate}", "--channels=1",
                                 f"--latency-msec={latency}", f"--client-name={self.name}", "-d", f"{self.sink}.monitor"],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except OSError as e:
            self.reported = True
            self.on_problem(f"Can't record the sound: {e.strerror or e}")
            return
        os.set_blocking(self.proc.stdout.fileno(), False)
        self.watch = GLib.io_add_watch(self.proc.stdout.fileno(), GLib.PRIORITY_DEFAULT,
                                       GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR, self.on_readable)
        log(f"{self.name}: recording the sound output ({'headphones' if 'blue' in self.sink.lower() else 'default'})")

    def on_readable(self, fd, _cond):
        try:
            data = os.read(fd, 65536)
        except BlockingIOError:
            return True
        except OSError:
            data = b""
        if not data:
            self.watch = None
            self.failures += 1
            log("the recorder stopped")
            return False  # check() starts it again
        self.failures = 0
        if self.reported:
            self.reported = False
            self.on_problem("")  # recording works again
        self.buf += data
        while len(self.buf) >= self.chunk:
            self.on_audio(bytes(self.buf[:self.chunk]))
            del self.buf[:self.chunk]
        return True

    def check(self):
        sink = self.default_sink()
        if self.proc is None or self.proc.poll() is not None or (sink and sink != self.sink and not self.command):
            if sink and sink != self.sink and self.sink is not None:
                log("the sound output changed: following it")
            if self.failures >= 5 and not self.reported:
                self.reported = True
                self.on_problem("Recording keeps stopping")
            self.spawn()
        return True


# ---- the caption bar ----
class CaptionBar:
    """Captions at the bottom of the screen: never takes the focus, and clicks go through it."""

    WIDTH_SHARE = 0.62
    BOTTOM = 70
    HIDE_AFTER = 7  # seconds after the last caption

    def __init__(self):
        self.win = self.label = None
        self.finals = collections.deque(maxlen=3)
        self.partial = ""
        self.hide_timer = None
        self.note_timer = None

    def ensure(self):
        if self.win is not None:
            return True
        if Gdk.Display.get_default() is None:
            return False
        import cairo  # noqa: PLC0415 - only needed once the bar exists

        self.cairo = cairo
        self.win = Gtk.Window(type=Gtk.WindowType.POPUP)
        self.win.set_accept_focus(False)
        screen = self.win.get_screen()
        self.rgba = screen.is_composited() and screen.get_rgba_visual() is not None
        if self.rgba:
            self.win.set_visual(screen.get_rgba_visual())
        self.win.set_app_paintable(True)
        self.win.connect("draw", self.on_draw)
        self.label = Gtk.Label(wrap=True, justify=Gtk.Justification.CENTER, xalign=0.5)
        self.label.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        self.label.set_margin_start(24)
        self.label.set_margin_end(24)
        self.label.set_margin_top(12)
        self.label.set_margin_bottom(12)
        self.win.add(self.label)
        self.label.show()
        # An empty input area, so clicks go to whatever is under the bar. GTK 3 resets it when the
        # label inside is sized, so it is applied again whenever the window is mapped or resized.
        self.win.connect("map-event", self.pass_clicks)
        self.win.connect("size-allocate", lambda *_a: GLib.idle_add(self.pass_clicks))
        return True

    def pass_clicks(self, *_args):
        gdk_window = self.win.get_window() if self.win is not None else None
        if gdk_window is not None:
            gdk_window.input_shape_combine_region(self.cairo.Region(), 0, 0)
        return False

    def on_draw(self, win, cr):
        w, h = win.get_allocated_width(), win.get_allocated_height()
        cr.set_operator(self.cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        r = 14 if self.rgba else 0
        cr.new_sub_path()
        cr.arc(w - r, r, r, -1.5708, 0)
        cr.arc(w - r, h - r, r, 0, 1.5708)
        cr.arc(r, h - r, r, 1.5708, 3.1416)
        cr.arc(r, r, r, 3.1416, 4.7124)
        cr.close_path()
        cr.set_source_rgba(0.05, 0.05, 0.05, 0.80 if self.rgba else 1.0)
        cr.fill()
        cr.set_operator(self.cairo.OPERATOR_OVER)
        return False

    def geometry(self):
        display = Gdk.Display.get_default()
        monitor = display.get_primary_monitor() or display.get_monitor(0)
        return monitor.get_workarea()

    def caption(self, kind, text):
        if kind == "final":
            if text:
                self.finals.append(text)
            self.partial = ""
        else:
            self.partial = text
        self.render()

    def note(self, text, seconds=3):
        """A short message in the bar (captions on, off, starting...)."""
        self.finals.clear()
        self.partial = ""
        self.render(note=text)
        if self.note_timer:
            GLib.source_remove(self.note_timer)
        self.note_timer = GLib.timeout_add_seconds(seconds, self.end_note)

    def end_note(self):
        self.note_timer = None
        if not self.finals and not self.partial:
            self.hide()
        return False

    def clear(self):
        self.finals.clear()
        self.partial = ""
        self.hide()

    def render(self, note=None):
        if not self.ensure():
            return
        area = self.geometry()
        width = max(360, int(area.width * self.WIDTH_SHARE))
        font_px = max(18, min(30, area.height // 44))
        chars = max(30, int((width - 48) / (font_px * 0.52)) * 2)  # about two lines' worth
        esc = GLib.markup_escape_text
        if note is not None:
            markup = f"<span foreground='#d8d8d8'>{esc(note)}</span>"
        else:
            final, partial = " ".join(self.finals), self.partial
            if not final and not partial:
                self.hide()
                return
            sep = " " if final and partial else ""
            full = final + sep + partial
            boundary = len(final) + len(sep)  # where the greyed, still-changing words start
            prefix = ""
            if len(full) > chars:  # keep the newest words, cut at a space
                cut = len(full) - chars
                space = full.find(" ", cut)
                if 0 <= space - cut < 20:
                    cut = space + 1
                full, boundary, prefix = full[cut:], max(0, boundary - cut), "…"
            markup = (f"<span foreground='#ffffff'>{esc(prefix + full[:boundary])}</span>"
                      f"<span foreground='#b0b0b0'>{esc(full[boundary:])}</span>")
        self.label.set_markup(f"<span font_desc='Sans {font_px}px'>{markup}</span>")
        self.label.set_size_request(width - 48, -1)
        self.win.resize(width, 1)
        _min, nat = self.win.get_preferred_size()
        self.win.resize(width, nat.height)
        self.win.move(area.x + (area.width - width) // 2, area.y + area.height - nat.height - self.BOTTOM)
        self.win.show()
        if self.hide_timer:
            GLib.source_remove(self.hide_timer)
        self.hide_timer = GLib.timeout_add_seconds(self.HIDE_AFTER, self.on_idle)

    def on_idle(self):
        self.hide_timer = None
        self.finals.clear()
        self.partial = ""
        self.hide()
        return False

    def hide(self):
        if self.win is not None:
            self.win.hide()


# ---- the speech engine (hub only) ----
class SpeechEngine:
    """Runs speech.py in its own process with the venv's Python, so the GPU memory it takes is
    given back as soon as it exits."""

    def __init__(self, on_caption, on_state):
        self.on_caption, self.on_state = on_caption, on_state
        self.proc = self.pipe = self.watch = None
        self.state = "stopped"  # stopped, starting, ready, failed
        self.error = ""
        self.failures = 0
        self.linebuf = bytearray()
        self.configs = {}
        self.waiting = {}  # stream -> audio chunks kept while the model loads

    def env(self):
        env = dict(os.environ)
        libs = []
        site = os.path.join(os.path.dirname(os.path.dirname(VENV_PYTHON)), "lib")
        for root, dirs, _files in os.walk(site):
            if os.path.basename(root) == "nvidia":
                for d in sorted(dirs):
                    lib = os.path.join(root, d, "lib")
                    if os.path.isdir(lib):
                        libs.append(lib)
                break
        env["LD_LIBRARY_PATH"] = ":".join(libs + [p for p in env.get("LD_LIBRARY_PATH", "").split(":") if p])
        env["HF_HUB_OFFLINE"] = "1"
        return env

    def ensure(self):
        if self.state in ("starting", "ready"):
            return
        if self.failures >= ENGINE_RETRIES:
            return
        try:
            self.proc = subprocess.Popen([VENV_PYTHON, "-I", SPEECH], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         env=self.env(), start_new_session=True)
        except OSError as e:
            self.fail(f"can't start: {e.strerror or e}")
            return
        self.pipe = Pipe(self.proc.stdin, "speech engine")
        os.set_blocking(self.proc.stdout.fileno(), False)
        self.watch = GLib.io_add_watch(self.proc.stdout.fileno(), GLib.PRIORITY_DEFAULT,
                                       GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR, self.on_output)
        self.set_state("starting")
        for stream, mode in self.configs.items():
            self.pipe.send(frame({"type": "config", "stream": stream, "mode": mode}))
        log("starting the speech engine")

    def set_state(self, state, error=""):
        self.state, self.error = state, error
        self.on_state()

    def fail(self, error):
        self.failures += 1
        log(f"speech engine: {error}")
        self.cleanup()
        self.set_state("failed", error)

    def cleanup(self):
        if self.watch is not None:
            GLib.source_remove(self.watch)
            self.watch = None
        self.waiting = {}
        if self.pipe is not None:
            self.pipe.close()
            self.pipe = None
        if self.proc is not None:
            if self.proc.poll() is None:
                try:
                    os.killpg(self.proc.pid, signal.SIGKILL)
                except OSError:
                    pass
            self.proc.wait()
            self.proc.stdout.close()
            self.proc = None
        self.linebuf.clear()

    def stop(self):
        if self.proc is not None:
            log("stopping the speech engine (captions are off)")
        self.cleanup()  # kills it: the driver gives its GPU memory back at once
        self.failures = 0
        self.set_state("stopped")

    def on_output(self, fd, _cond):
        try:
            data = os.read(fd, 65536)
        except BlockingIOError:
            return True
        except OSError:
            data = b""
        if not data:
            self.watch = None
            code = self.proc.wait() if self.proc else None
            if self.state != "failed":
                self.fail(self.error or f"stopped unexpectedly (exit status {code})")
            return False
        self.linebuf += data
        while b"\n" in self.linebuf:
            line, _, rest = self.linebuf.partition(b"\n")
            self.linebuf = bytearray(rest)
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            kind = msg.get("type")
            if kind == "ready":
                self.failures = 0
                log(f"speech engine ready ({msg.get('model')}, loaded in {msg.get('load_s')} s)")
                self.set_state("ready")
                waiting, self.waiting = self.waiting, {}
                for stream, chunks in waiting.items():
                    for data in chunks:
                        self.audio(stream, data)
            elif kind == "caption":
                self.on_caption(msg)
            elif kind == "error":
                self.error = str(msg.get("message", ""))[:300]
                log(f"speech engine: {self.error}")
        return True

    def configure(self, stream, mode):
        self.configs[stream] = mode
        if self.pipe is not None:
            self.pipe.send(frame({"type": "config", "stream": stream, "mode": mode}))

    def reset(self, stream):
        self.waiting.pop(stream, None)
        if self.pipe is not None:
            self.pipe.send(frame({"type": "reset", "stream": stream}))

    def audio(self, stream, data):
        if self.state == "ready" and self.pipe is not None:
            self.pipe.send(frame({"type": "audio", "stream": stream}, data), droppable=True)
        elif self.state == "starting":
            # Keep what is said while the model loads (a few seconds), so the first words aren't lost.
            self.waiting.setdefault(stream, collections.deque(maxlen=150)).append(data)


# ---- the SSH session to the other laptop (hub only) ----
class AgentLink:
    def __init__(self, hub):
        self.hub = hub
        self.proc = self.pipe = self.watch = None
        self.reader = FrameReader()
        self.connected = False
        self.tries = 0
        self.retry_timer = None
        self.capture_problem = ""

    def start(self):
        self.retry_timer = None
        if self.hub.closing or PEER_SSH is None:  # None: config.json names no other laptop
            return False
        try:
            self.proc = subprocess.Popen(PEER_SSH + [AGENT_COMMAND], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        except OSError as e:
            log(f"can't start ssh: {e.strerror or e}")
            self.schedule_retry()
            return False
        self.pipe = Pipe(self.proc.stdin, CFG["peer"])
        os.set_blocking(self.proc.stdout.fileno(), False)
        self.watch = GLib.io_add_watch(self.proc.stdout.fileno(), GLib.PRIORITY_DEFAULT,
                                       GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR, self.on_output)
        return False

    def schedule_retry(self):
        delay = LINK_RETRY[min(self.tries, len(LINK_RETRY) - 1)]
        self.tries += 1
        if self.retry_timer is None and not self.hub.closing:
            self.retry_timer = GLib.timeout_add_seconds(delay, self.start)

    def send(self, header, payload=b""):
        if self.connected and self.pipe is not None:
            self.pipe.send(frame(header, payload))

    def on_output(self, fd, _cond):
        try:
            data = os.read(fd, 1 << 20)
        except BlockingIOError:
            return True
        except OSError:
            data = b""
        if not data:
            self.watch = None
            self.disconnected()
            return False
        try:
            for header, payload in self.reader.feed(data):
                self.dispatch(header, payload)
        except (ValueError, KeyError, TypeError) as e:
            log(f"{CFG['peer']}: bad message ({type(e).__name__}), reconnecting")
            self.close()
            self.disconnected()
            return False
        return True

    def dispatch(self, header, payload):
        kind = header.get("type")
        if kind == "hello":
            self.connected, self.tries = True, 0
            log(f"{CFG['peer']} connected")
            self.hub.peer_connected()
        elif kind == "audio":
            self.hub.engine.audio("peer", payload)
        elif kind == "toggle" and header.get("what") == "captions":
            self.hub.toggle_captions("peer")
        elif kind == "capture_problem":
            self.capture_problem = str(header.get("text", ""))[:200]
            self.hub.write_status()

    def close(self):
        if self.watch is not None:
            GLib.source_remove(self.watch)
            self.watch = None
        if self.pipe is not None:
            self.pipe.close()
            self.pipe = None
        if self.proc is not None:
            if self.proc.poll() is None:
                self.proc.terminate()
                try:
                    self.proc.wait(3)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
                    self.proc.wait()
            self.proc.stdout.close()
            self.proc = None

    def disconnected(self):
        was = self.connected
        self.connected = False
        self.close()
        if was:
            log(f"{CFG['peer']} disconnected")
        self.capture_problem = ""
        self.hub.peer_disconnected()
        self.schedule_retry()


def deskflow_waiting():
    """How many connections Deskflow has left waiting at its port (0 if it isn't listening). For a
    listening socket, the kernel's rx_queue is the number not yet accepted."""
    waiting = 0
    for name in ("tcp", "tcp6"):
        try:
            with open(f"{os.environ.get('EXTRAS_PROC') or '/proc'}/net/{name}", encoding="ascii") as f:
                lines = f.read().splitlines()[1:]
        except OSError:
            continue
        for line in lines:
            parts = line.split()
            if len(parts) > 4 and parts[3] == "0A" and parts[1].endswith(f":{DESKFLOW_PORT:04X}"):
                waiting += int(parts[4].split(":")[1], 16)
    return waiting


class DeskflowWatchdog:
    """Deskflow 1.27's server could lock up when a laptop dropped off, and then never let it back in
    (fixed in our build by reconnect-deadlock.patch, 2026-12-29). This is the safety net."""

    def __init__(self, notify):
        self.notify = notify
        self.stuck_since = self.restarted = None

    def check(self, on, now):
        """True if Deskflow was restarted."""
        if not on or not deskflow_waiting():
            self.stuck_since = None
            return False
        if self.stuck_since is None:
            self.stuck_since = now
        if now - self.stuck_since < WATCHDOG_STUCK or (self.restarted is not None and now - self.restarted < WATCHDOG_GAP):
            return False
        self.stuck_since, self.restarted = None, now
        log("watchdog: Deskflow isn't letting the other laptop in, restarting it")
        try:
            subprocess.Popen(RESTART_DESKFLOW, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
        except OSError as e:
            log(f"watchdog: could not restart Deskflow: {e.strerror or e}")
            return False
        self.notify("Mouse sharing was stuck", f"It wasn't letting {CFG['peer']} connect, so it was restarted.")
        return True


class Hub:
    def __init__(self, loop):
        self.watchdog = DeskflowWatchdog(self.desktop_notice)
        self.loop = loop
        self.settings = {}
        self.settings_ok = True
        self.results = {}  # action key -> {"text", "problem"}
        self.running = {}  # action key -> subprocess.Popen
        self.monitors = []
        self.side = config.layout_side(LAYOUT_FILE) or CFG["peer_side"]  # what clipsync started with
        self.settings_timer = self.actions_timer = None
        self.closing = False
        self.engine = SpeechEngine(self.on_caption, self.on_engine_state)
        self.capture = AudioCapture(lambda data: self.engine.audio("here", data), self.on_capture_problem)
        self.capture_problem = ""
        self.link = AgentLink(self)
        self.bar = CaptionBar()
        self.idle_timer = None
        self.control = None
        self.applied = {"here": False, "peer": False}
        self.catalog, self.defaults = build_catalog(), DEFAULTS
        self.pictures_timer = None
        self.picture_watches = set()
        self.desktop = self.history = self.island = self.lights = self.look = None
        self.mac = self.spotlight = self.lightshub = self.phone = self.widgets = None
        self.desktop_error = ""
        try:
            if HERE not in sys.path:
                sys.path.insert(0, HERE)  # -I leaves our own folder out
            import cliphistory
            import desktop
            self.desktop_mod = desktop
            self.desktop = desktop.Desktop(log, write_file, self.status_soon, self.resumed)
            self.history = cliphistory.ClipboardHistory(
                log, self.desktop.owned, cliphistory.shortcut_command(sys.executable, os.path.abspath(__file__)),
                self.history_changed)
            self.active_window, self.clip_preview = cliphistory.active_window, cliphistory.preview
            import look
            import mactouch
            import spotlight
            self.look = look.Look(self.desktop, write_file)
            self.mac = mactouch.MacTouches(self.desktop, write_file)
            self.spotlight = spotlight.Spotlight(self.desktop, write_file)
        except Exception as e:  # noqa: BLE001 - captions and the rest still work without them
            self.desktop_error = f"{type(e).__name__}: {e}"
            log(f"the screen, look and clipboard switches can't work: {self.desktop_error}")
        self.island_error = self.desktop_error
        try:
            if self.history is not None:
                import island
                import lights
                self.island_parts = island.PARTS
                self.lights_mod = lights
                import lightshub
                import phone
                self.phone = phone.Phone(self.desktop.session, log, self.phone_changed)
                self.lights = lights.Lights(log, island.save_private, self.lights_changed)
                self.island = island.Island(self, log, Pipe)
                self.lightshub = lightshub.LightsHub(self, log, Pipe, AudioCapture)
                import widgets
                self.widgets = widgets.Widgets(self.desktop, write_file, self.phone)
        except Exception as e:  # noqa: BLE001 - everything else works without it
            self.island_error = f"{type(e).__name__}: {e}"
            log(f"the island can't work: {self.island_error}")
        self.builtin_actions = {"clear-clipboard-history": self.clear_history,
                                "install-rounded-corners": self.install_corners,
                                "island-all-on": self.island_all_on,
                                "open-lights": self.open_lights}
        self.status_timer = None
        # The desktop's accent colour, for Deskbond's window when the keyboard's colours aren't shown.
        source = Gio.SettingsSchemaSource.get_default()
        self.interface = None
        if source is not None and source.lookup("org.gnome.desktop.interface", True) is not None:
            self.interface = Gio.Settings.new("org.gnome.desktop.interface")
            self.interface.connect("changed::gtk-theme", lambda *_: self.status_soon())

    # ---- start and stop ----
    def start(self):
        self.write_catalog()
        self.read_settings()
        os.makedirs(ACTIONS_DIR, exist_ok=True)
        self.watch(CONFIG_DIR, self.on_config_dir)
        self.watch(ACTIONS_DIR, self.on_actions_dir)
        if self.desktop is not None:
            self.desktop.start()
            self.watch_pictures()
        if self.lightshub is not None:
            self.lightshub.start()
        if self.phone is not None:
            self.phone.start()
        self.scan_actions()
        self.open_control()
        self.link.start()
        self.apply_captions()
        self.apply_desktop()
        self.write_status()
        GLib.timeout_add_seconds(STATUS_EVERY, self.write_status)
        GLib.timeout_add_seconds(WATCHDOG_EVERY, self.watch_deskflow)
        log("running")

    def watch_deskflow(self):
        self.watchdog.check(self.is_on("deskflow_watchdog"), time.monotonic())
        return True

    def desktop_notice(self, summary, body):
        if self.desktop is not None and self.desktop.session is not None:
            self.desktop.session.call(
                "org.freedesktop.Notifications", "/org/freedesktop/Notifications", "org.freedesktop.Notifications",
                "Notify", GLib.Variant("(susssasa{sv}i)", ("Deskbond", 0, "input-mouse", summary, body, [], {}, -1)),
                None, Gio.DBusCallFlags.NONE, 5000, None, None)

    def stop(self):
        if self.closing:
            return False
        self.closing = True
        try:
            for proc in self.running.values():
                if proc is None:
                    continue  # a built-in action
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except OSError:
                    pass
            self.capture.stop()
            self.engine.stop()
            self.link.close()
            if self.history is not None:
                self.history.stop()  # the shortcut stays: the service comes straight back
            if self.island is not None:
                self.island.stop()  # the add-on stays on and waits for us
            if self.lightshub is not None:
                self.lightshub.stop()  # open windows wait for us
            if self.phone is not None:
                self.phone.stop()
            if self.lights is not None:
                self.lights.stop()  # the keyboard keeps its colours
            for part in (self.mac, self.spotlight, self.widgets):
                if part is not None:
                    part.stop()  # they stay as they are
            if self.look is not None:
                self.look.stop()  # the look stays as it is
            if self.desktop is not None:
                self.desktop.stop()  # the looks stay as they are
            close_control(self.control)
            try:
                os.unlink(STATUS_FILE)
            except OSError:
                pass
        except Exception as e:  # noqa: BLE001 - nothing may keep us from quitting
            log(f"cleanup on exit failed: {type(e).__name__}: {e}")
        finally:
            self.loop.quit()
        return False

    def watch(self, path, handler):
        try:
            monitor = Gio.File.new_for_path(path).monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, None)
        except GLib.Error as e:
            log(f"can't follow {path}: {e.message}")
            return
        monitor.connect("changed", handler)
        self.monitors.append(monitor)  # a monitor stops when nothing holds it

    # ---- the catalog and the switches ----
    def write_catalog(self):
        if not os.path.isdir(CONFIG_DIR):
            log(f"{CONFIG_DIR} is missing (is Deskflow installed?): nothing to show the switches in")
            return
        if self.desktop is not None:
            self.catalog = build_catalog(self.desktop_mod.picture_rows())
            self.defaults = defaults_of(self.catalog)
        text = json.dumps(self.catalog, indent=2, ensure_ascii=False) + "\n"
        try:
            with open(CATALOG_FILE, encoding="utf-8") as f:
                if f.read() == text:
                    return
        except OSError:
            pass
        if write_file(CATALOG_FILE, text):
            log("listed the switches for Deskbond's window")

    def read_settings(self):
        try:
            with open(SETTINGS_FILE, encoding="utf-8") as f:
                saved = json.load(f)
        except FileNotFoundError:
            saved = {}
        except (OSError, ValueError) as e:
            log(f"could not read the switches, keeping them as they were: {e}")
            self.settings_ok = False
            return
        if not isinstance(saved, dict):
            log("the switches file is not an object, keeping them as they were")
            self.settings_ok = False
            return
        self.settings_ok = True
        saved = convert_old(saved)
        if saved != self.settings:
            self.settings = saved
            log("switches: " + ", ".join(f"{k} {self.describe(k)}" for k in self.defaults
                                         if k not in ("day_picture", "night_picture")))

    def describe(self, key):
        default = self.defaults[key]
        if isinstance(default, dict):
            return "/".join(f"{m} {'on' if self.is_on(key, m) else 'off'}" for m in default)
        if isinstance(default, str):
            return self.choice(key)
        return "on" if self.is_on(key) else "off"

    def is_on(self, key, machine=None):
        value, default = self.settings.get(key), self.defaults.get(key)
        if machine is not None:
            value = value.get(machine) if isinstance(value, dict) else None
            default = default.get(machine) if isinstance(default, dict) else default
        return value if isinstance(value, bool) else bool(default)

    def choice(self, key):
        row = next(r for s in self.catalog["sections"] for r in s["rows"] if r["key"] == key)
        value = self.settings.get(key)
        return value if value in [c["value"] for c in row["choices"]] else row["default"]

    def on_config_dir(self, _monitor, file, other, _event):
        names = {f.get_basename() for f in (file, other) if f is not None}
        if "extras-catalog.json" in names and not self.closing:
            GLib.idle_add(self.write_catalog_once)  # put it back if someone deletes or edits it
        if os.path.basename(SETTINGS_FILE) in names:
            if self.settings_timer:
                GLib.source_remove(self.settings_timer)
            self.settings_timer = GLib.timeout_add(200, self.settings_changed)
        if "Deskflow.conf" in names:
            GLib.timeout_add(200, self.layout_changed)

    def layout_changed(self):
        side = config.layout_side(LAYOUT_FILE)
        if side and side != self.side and not self.closing:
            log(f"the other laptop is now on the {side}: file drags follow")
            self.side = side
            try:
                subprocess.Popen(RESTART_CLIPSYNC, stdin=subprocess.DEVNULL, start_new_session=True)
            except OSError as e:
                log(f"could not restart clipsync: {e.strerror or e}")
        return False

    def write_catalog_once(self):
        self.write_catalog()
        return False

    def settings_changed(self):
        self.settings_timer = None
        self.read_settings()
        self.apply_captions()
        self.apply_desktop()
        self.write_status()
        return False

    # ---- the main laptop's screen, look and clipboard history (desktop.py, cliphistory.py) ----
    def apply_desktop(self):
        if self.closing or self.desktop is None or not self.settings_ok:
            return
        self.desktop.apply(self.is_on, self.choice)
        try:
            self.history.apply(self.is_on("clipboard_history"), self.choice("clipboard_pick"))
        except Exception as e:  # noqa: BLE001 - shown in Deskbond's window
            self.history.problem = f"{type(e).__name__}: {e}"
            log(f"clipboard history: {self.history.problem}")
        if self.lights is not None:
            self.lights.apply(self.is_on("lights"), {k: self.is_on(f"lights_{k}") for k in self.lights.reacts})
            self.lights_changed()
        else:
            self.apply_look()
        if self.island is not None:
            try:
                self.island.apply(self.is_on)
            except Exception as e:  # noqa: BLE001 - shown in Deskbond's window
                self.island.problem = f"{type(e).__name__}: {e}"
                log(f"island: {self.island.problem}")
        for name, step in (("mac touches", lambda: self.mac.apply(self.is_on, self.choice)),
                           ("spotlight", lambda: self.spotlight.apply(self.is_on)),
                           ("widgets", lambda: self.widgets is not None and self.widgets.apply(self.is_on))):
            try:
                step()
            except Exception as e:  # noqa: BLE001 - one feature's trouble mustn't stop the others
                log(f"{name}: {type(e).__name__}: {e}")

    def apply_look(self):
        if self.closing or self.look is None or not self.settings_ok:
            return
        zones = self.lights.accent() if self.lights is not None and self.is_on("lights") else None
        self.look.apply(self.is_on, self.choice, zones)

    def lights_changed(self):
        self.apply_look()  # the keyboard's colour may be the look's
        self.status_soon()
        if self.island is not None:
            self.island.lights_changed()

    def history_changed(self):
        self.status_soon()
        if self.island is not None:
            self.island.history_changed()

    def paste_clip(self, item):
        """Picked in the Island: the window that had the keyboard still has it."""
        self.history.picked(item, self.active_window())

    def resumed(self):
        if self.island is not None:
            self.island.resumed()
        if self.lights is not None:
            GLib.timeout_add_seconds(2, lambda: self.lights.resumed() or False)

    def phone_changed(self):
        if self.island is not None:
            self.island.phone_changed()
        if self.widgets is not None:
            self.widgets.phone_changed()

    def open_lights(self, done=None):
        if self.lightshub is None:
            if done:
                done(False, "the keyboard lights aren't available")
            return
        self.lightshub.open_window(done)

    def island_all_on(self, done):
        if self.island is None:
            done(False, "the island isn't available")
        elif self.set_switches(dict.fromkeys(("island",) + self.island_parts, True)):
            done(True, "")
        else:
            done(False, "Deskbond's switches file is damaged or can't be saved")

    def set_switches(self, changes):
        """Flip switches in extras.json, as Deskbond's window would (which then shows them)."""
        self.read_settings()
        if not self.settings_ok:
            return False
        settings = {**self.settings, **changes, "version": 1}
        if not write_file(SETTINGS_FILE, json.dumps(settings, indent=4) + "\n"):
            return False
        self.settings = settings
        log("switched on: " + ", ".join(changes))
        self.apply_desktop()
        self.write_status()
        return True

    def watch_pictures(self):
        root = self.desktop_mod.PICTURES
        for folder in self.desktop_mod.picture_folders():
            path = os.path.join(root, folder) if folder else root
            if path not in self.picture_watches and os.path.isdir(path):
                self.picture_watches.add(path)
                self.watch(path, self.on_pictures)

    def on_pictures(self, *_args):
        if self.pictures_timer is not None:
            GLib.source_remove(self.pictures_timer)
        self.pictures_timer = GLib.timeout_add(1000, self.pictures_changed)

    def pictures_changed(self):
        self.pictures_timer = None
        if not self.closing:
            self.watch_pictures()  # a wallpapers folder may have been made
            self.write_catalog()
            self.apply_desktop()  # a chosen picture may have gone
            self.write_status()
        return False

    def status_soon(self):
        """A feature's state changed: tell Deskbond's window (several changes, one write)."""
        if self.status_timer is None and not self.closing:
            self.status_timer = GLib.timeout_add(100, self.status_now)

    def status_now(self):
        self.status_timer = None
        self.write_status()
        return False

    def clear_history(self, done):
        if self.history is None:
            done(False, "clipboard history isn't available")
            return
        self.history.clear()
        done(True, "")

    def install_corners(self, done):
        if self.desktop is None:
            done(False, "the look switches aren't available")
            return
        self.desktop.corners.install(done)

    def toggle_captions(self, machine):
        """The keyboard shortcut on one of the laptops: flip its captions switch in extras.json, as
        Deskbond's window would (which then shows the change)."""
        self.read_settings()
        if not self.settings_ok:
            self.notice(machine, "Can't switch captions: Deskbond's switches file is damaged")
            return None
        on = not self.is_on("captions", machine)
        settings = dict(self.settings)
        per = settings.get("captions") if isinstance(settings.get("captions"), dict) else {}
        per = {m: self.is_on("captions", m) for m in CATALOG["machines"]} | {k: v for k, v in per.items()}
        per[machine] = on
        settings["captions"] = per
        settings["version"] = 1
        if write_file(SETTINGS_FILE, json.dumps(settings, indent=4) + "\n"):
            self.settings = settings
            log(f"captions {'on' if on else 'off'} on the {machine} (keyboard shortcut)")
            self.apply_captions()
            self.write_status()
        return on

    # ---- live captions ----
    def apply_captions(self):
        if self.closing:
            return
        mode = self.choice("captions_language")
        want = {m: self.is_on("captions", m) for m in ("here", "peer")}
        want["peer"] = want["peer"] and self.link.connected
        for machine in ("here", "peer"):
            self.engine.configure(machine, mode)
        newly_on = any(want[m] and not self.applied[m] for m in want)
        if newly_on and self.engine.state == "failed":
            self.engine.failures = 0  # switched on again: worth another try
            self.engine.state = "stopped"
        if any(want.values()):
            if self.idle_timer is not None:
                GLib.source_remove(self.idle_timer)
                self.idle_timer = None
            self.engine.ensure()
        elif self.engine.state in ("starting", "ready") and self.idle_timer is None:
            self.idle_timer = GLib.timeout_add_seconds(ENGINE_IDLE, self.engine_idle)
        # This laptop.
        if want["here"] and not self.applied["here"]:
            self.capture_problem = ""
            self.capture.start()
            self.notice("here", "Live captions on" if self.engine.state == "ready" else "Starting live captions…")
        elif not want["here"] and self.applied["here"]:
            self.capture.stop()
            self.engine.reset("here")
            self.notice("here", "Live captions off", 2)
        # The other laptop.
        if want["peer"] != self.applied["peer"]:
            self.link.send({"type": "capture", "on": want["peer"]})
            if not want["peer"]:
                self.engine.reset("peer")
            if self.link.connected:
                self.notice("peer", ("Live captions on" if self.engine.state == "ready" else
                                         "Starting live captions…") if want["peer"] else "Live captions off",
                            3 if want["peer"] else 2)
        self.applied = want

    def engine_idle(self):
        self.idle_timer = None
        if not any(self.applied.values()):
            self.engine.stop()
        return False

    def notice(self, machine, text, seconds=3):
        if machine == "here":
            self.bar.note(text, seconds)
        else:
            self.link.send({"type": "note", "text": text, "seconds": seconds})

    def on_caption(self, msg):
        stream = msg.get("stream")
        if not self.applied.get(stream):
            return  # switched off since
        kind, text = msg.get("kind"), str(msg.get("text", ""))
        if stream == "here":
            self.bar.caption(kind, text)
        elif stream == "peer":
            self.link.send({"type": "caption", "kind": kind, "text": text})

    def on_engine_state(self):
        state = self.engine.state
        if state == "ready":
            for machine in ("here", "peer"):
                if self.applied[machine]:
                    self.notice(machine, "Live captions on", 2)
        elif state == "failed":
            for machine in ("here", "peer"):
                if self.applied[machine]:
                    self.notice(machine, "Live captions couldn't start: see Live captions in Deskbond", 6)
        self.write_status()

    def on_capture_problem(self, text):
        self.capture_problem = text
        self.write_status()

    def peer_connected(self):
        self.applied["peer"] = False  # a new agent: tell it again
        self.apply_captions()
        self.write_status()

    def peer_disconnected(self):
        if self.applied["peer"]:
            self.engine.reset("peer")
        self.applied["peer"] = False
        self.apply_captions()
        self.write_status()

    def captions_status(self, machine):
        if not self.is_on("captions", machine):
            return {"text": "Off", "problem": False}
        if machine == "peer" and not self.link.connected:
            return {"text": f"On, but {CFG['peer']} isn't connected", "problem": False}
        problem = self.capture_problem if machine == "here" else self.link.capture_problem
        state = self.engine.state
        if state == "failed":
            return {"text": friendly(self.engine.error), "problem": True}
        if problem:
            return {"text": problem, "problem": True}
        if state == "starting":
            return {"text": "Starting the speech engine…", "problem": False}
        return {"text": "On", "problem": False}

    # ---- the keyboard shortcut ----
    def open_control(self):
        self.control = open_control(self.on_command)

    def on_command(self, cmd):
        if cmd == "captions toggle":
            if self.engine.state == "failed":
                self.engine.failures = 0  # the user is asking again: try again
            on = self.toggle_captions("here")
            return "refused: the switches file is damaged" if on is None else "on" if on else "off"
        words = cmd.split()
        if words[:2] == ["clipboard", "show"]:
            if self.history is None:
                return "clipboard history isn't available"
            stamp = words[2] if len(words) > 2 else ""
            timestamp = int(stamp.rsplit("_TIME", 1)[1]) if "_TIME" in stamp and stamp.rsplit("_TIME", 1)[1].isdigit() else 0
            return self.history.show(timestamp)
        return "unknown command"

    # ---- what Deskbond's window shows ----
    def write_status(self):
        if self.closing:
            return False
        rows = {"peer_screen": {"text": "On" if self.is_on("peer_screen") else "Off", "problem": False}}
        rows["deskflow_watchdog"] = {"text": "On" if self.is_on("deskflow_watchdog") else "Off", "problem": False}
        for machine in ("here", "peer"):
            rows[f"captions@{machine}"] = self.captions_status(machine)
        if self.desktop is not None:
            rows.update(self.desktop.status_rows())
            rows["clipboard_history"] = self.history.status()
            rows.update(self.look.status_rows())
            rows.update(self.mac.status_rows())
            rows.update(self.spotlight.status_rows())
            if self.island is not None:
                rows.update(self.island.status_rows())
                rows.update(self.widgets.status_rows())
                rows["lights"] = self.lights.status()
                for key in self.lights.reacts:
                    on = self.is_on(f"lights_{key}")
                    rows[f"lights_{key}"] = {"text": "Off" if not on else "On" if self.lights.on else "On, but the lights are off",
                                             "problem": False}
            else:
                rows["island"] = {"text": f"Not available: {self.island_error[:200]}", "problem": True}
        elif self.desktop_error:
            broken = {"text": f"Not available: {self.desktop_error[:200]}", "problem": True}
            for key in ("smooth_screen", "fonts", "rounded_corners", "startup_desktop", "day_night_wallpaper",
                        "clipboard_history", "look", "look_tint", "look_shell", "look_island", "look_extras", "look_apps", "spotlight",
                        "quicklook", "gestures", "widgets", "effects", "effects_genie",
                        "effects_wobbly"):
                rows[key] = broken
        for key, result in self.results.items():
            rows[f"action:{key}"] = result
        theme = {"zones": self.lights.accent() if self.lights is not None and self.is_on("lights") else None,
                 "desktop": desktop_accent(self.interface.get_string("gtk-theme")) if self.interface else None,
                 "look": self.look.extras if self.look is not None else None}
        write_file(STATUS_FILE, json.dumps({"updated": time.time(), "rows": rows, "theme": theme}))
        return True

    # ---- buttons in Deskbond's window ----
    def on_actions_dir(self, *_args):
        if self.actions_timer is None:
            self.actions_timer = GLib.timeout_add(100, self.scan_actions)

    def scan_actions(self):
        self.actions_timer = None
        try:
            names = os.listdir(ACTIONS_DIR)
        except OSError:
            return False
        now = time.time()
        for name in names:
            path = os.path.join(ACTIONS_DIR, name)
            try:
                age = now - os.stat(path).st_mtime
            except OSError:
                continue
            if name not in ACTIONS and name not in self.builtin_actions:
                if age > 300:  # an unknown or half-written request left behind
                    remove(path)
                continue
            remove(path)
            if age > ACTION_MAX_AGE:
                log(f"dropped an old request: {name}")
            else:
                self.run_action(name)
        return False

    def run_action(self, key):
        if key in self.running:
            log(f"{key}: already running")
            return
        if key in self.builtin_actions:
            self.running[key] = None
            self.results[key] = {"text": "Working…", "problem": False}
            self.write_status()
            log(f"{key}: started")
            try:
                self.builtin_actions[key](lambda ok, message="": GLib.idle_add(self.finish_action, key, ok, message))
            except Exception as e:  # noqa: BLE001 - shown on the button's row
                self.finish_action(key, False, f"{type(e).__name__}: {e}")
            return
        try:
            # Its own session, so a timeout can stop everything it started (ssh, say): a child
            # left behind would keep the output pipe open.
            proc = subprocess.Popen(ACTIONS[key], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, start_new_session=True)
        except OSError as e:
            self.finish_action(key, False, e.strerror or str(e))
            return
        log(f"{key}: started")
        self.running[key] = proc
        self.results[key] = {"text": "Working…", "problem": False}
        self.write_status()

        def wait():
            try:
                out, _ = proc.communicate(timeout=ACTION_TIMEOUT)
                ok, message = proc.returncode == 0, out.decode("utf-8", "replace")
            except subprocess.TimeoutExpired:
                log(f"{key}: took longer than {ACTION_TIMEOUT} s, stopping it")
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except OSError:
                    pass
                proc.wait()
                ok, message = False, f"took longer than {ACTION_TIMEOUT} s and was stopped"
            lines = [line for line in message.splitlines() if line.strip()]
            GLib.idle_add(self.finish_action, key, ok, lines[-1] if lines else "")

        threading.Thread(target=wait, daemon=True).start()

    def finish_action(self, key, ok, message):
        if self.closing:
            return False
        self.running.pop(key, None)
        # unstick-peer-keys reports an unreachable laptop on its output, with exit status 0.
        problem = not ok or message.startswith("Couldn't")
        when = time.strftime("%H:%M")
        text = f"{'Failed' if problem else 'Done'} at {when}" + (f": {message[:160]}" if message else "")
        self.results[key] = {"text": text, "problem": problem}
        log(f"{key}: {'failed' if problem else 'done'}")  # the message may name keys: not logged
        self.write_status()
        return False


def friendly(error):
    """The speech engine's error, in words that say what to do."""
    hints = [("no CUDA-capable device", "The graphics card isn't available (is the NVIDIA driver working?)"),
             ("out of memory", "The graphics card is out of memory (close other GPU apps and switch on again)"),
             ("LocalEntryNotFound", "The speech model isn't downloaded"),
             ("cannot be loaded", "A graphics library is missing from the speech engine's folder"),
             ("can't start", "The speech engine's Python is missing")]
    for needle, text in hints:
        if needle.lower() in (error or "").lower():
            return f"{text}. Details: {error[:160]}"
    return f"The speech engine failed: {error or 'unknown error'}"


def remove(path):
    try:
        os.unlink(path)
    except OSError:
        pass


# ---- the keyboard shortcut's socket (hub and agent) ----
def open_control(on_command):
    """Listen on SOCKET_PATH for one-line commands from `extras.py captions toggle`."""
    remove(SOCKET_PATH)
    try:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.bind(SOCKET_PATH)
        os.chmod(SOCKET_PATH, 0o600)
        sock.listen(4)
    except OSError as e:
        log(f"keyboard shortcut off: {e.strerror or e}")
        return None
    ino = os.stat(SOCKET_PATH).st_ino

    def accept(_fd, _cond):
        try:
            conn, _addr = sock.accept()
        except OSError:
            return True
        with conn:
            try:
                conn.settimeout(2)
                reply = on_command(conn.recv(256).decode("utf-8", "replace").strip())
                conn.sendall(f"{reply}\n".encode())
            except OSError:
                pass
        return True

    GLib.io_add_watch(sock.fileno(), GLib.PRIORITY_DEFAULT, GLib.IO_IN, accept)
    return sock, ino


def close_control(control):
    if not control:
        return
    sock, ino = control
    sock.close()
    try:
        if os.stat(SOCKET_PATH).st_ino == ino:  # not a newer copy's socket
            os.unlink(SOCKET_PATH)
    except OSError:
        pass


# ---- the other laptop's side ----
class Agent:
    def __init__(self, loop):
        self.loop = loop
        self.reader = FrameReader()
        self.out = Pipe(sys.stdout, "hub")
        self.capture = AudioCapture(self.send_audio, self.on_capture_problem)
        self.bar = CaptionBar()
        self.control = None
        self.closing = False

    def start(self):
        GLib.io_add_watch(sys.stdin.fileno(), GLib.PRIORITY_DEFAULT, GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR,
                          self.on_input)
        os.set_blocking(sys.stdin.fileno(), False)
        self.control = open_control(self.on_command)
        self.send({"type": "hello"})
        parent = os.getppid()

        def check_parent():
            if os.getppid() != parent:
                log("the SSH session is gone")
                self.stop()
                return False
            return True

        GLib.timeout_add_seconds(5, check_parent)
        log("running")

    def send(self, header, payload=b"", droppable=False):
        if not self.out.send(frame(header, payload), droppable) and self.out.broken:
            self.stop()

    def send_audio(self, data):
        self.send({"type": "audio"}, data, droppable=True)

    def on_capture_problem(self, text):
        self.send({"type": "capture_problem", "text": text})

    def on_command(self, cmd):
        if cmd == "captions toggle":
            self.send({"type": "toggle", "what": "captions"})
            return f"asked {CFG['peer']}"
        return "unknown command"

    def on_input(self, fd, _cond):
        try:
            data = os.read(fd, 1 << 20)
        except BlockingIOError:
            return True
        except OSError:
            data = b""
        if not data:
            log("the hub closed the connection")
            self.stop()
            return False
        try:
            for header, _payload in self.reader.feed(data):
                self.dispatch(header)
        except (ValueError, KeyError, TypeError) as e:
            log(f"bad message from the hub ({type(e).__name__})")
            self.stop()
            return False
        return True

    def dispatch(self, header):
        kind = header.get("type")
        if kind == "capture":
            if header.get("on"):
                self.capture.start()
            else:
                self.capture.stop()
                self.bar.clear()
        elif kind == "caption":
            self.bar.caption(str(header.get("kind")), str(header.get("text", "")))
        elif kind == "note":
            self.bar.note(str(header.get("text", "")), int(header.get("seconds", 3)))

    def stop(self):
        if self.closing:
            return False
        self.closing = True
        try:
            self.capture.stop()
            close_control(self.control)
        except Exception as e:  # noqa: BLE001 - nothing may keep us from quitting
            log(f"cleanup on exit failed: {type(e).__name__}: {e}")
        finally:
            self.loop.quit()
        return False


def older_agents():
    """Other agents of this user: copies left by SSH sessions that are gone."""
    found = []
    for entry in os.listdir("/proc"):
        if not entry.isdigit() or int(entry) == os.getpid():
            continue
        try:
            if os.stat(f"/proc/{entry}").st_uid != os.getuid():
                continue
            with open(f"/proc/{entry}/cmdline", "rb") as f:
                args = [a.decode(errors="replace") for a in f.read().split(b"\0") if a]
        except OSError:
            continue
        if any(os.path.basename(a) == "extras.py" for a in args[:3]) and "--agent" in args:
            found.append(int(entry))
    return found


def replace_older_agents():
    found = older_agents()
    for pid in found:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    deadline = time.monotonic() + 3
    pids = found
    while pids and time.monotonic() < deadline:
        time.sleep(0.1)
        pids = [p for p in pids if os.path.exists(f"/proc/{p}")]
    for pid in pids:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
    if found:
        log(f"stopped {len(found)} older copies ({len(pids)} had to be killed)")


def cli():
    args = sys.argv[1:]
    if args == ["captions", "toggle"]:
        line = "captions toggle"
    elif args == ["clipboard", "show"]:
        # The shortcut's launch id carries the key press time, which lets the list take the focus.
        startup = "".join(c for c in os.environ.get("DESKTOP_STARTUP_ID", "") if c.isalnum() or c in "_-.:")
        line = f"clipboard show {startup[:150]}".strip()
    else:
        sys.exit(__doc__)
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(3)
            s.connect(SOCKET_PATH)
            s.sendall(f"{line}\n".encode())
            print(s.recv(256).decode("utf-8", "replace").strip())
    except OSError as e:
        print(f"Deskbond isn't running here: {e.strerror or e}", file=sys.stderr)
        sys.exit(1)


def main():
    if ROLE == "cli":
        cli()
        return
    if ROLE == "agent":
        replace_older_agents()
    Gtk.init_check()  # the caption bar needs the display; without one, captions just aren't shown
    loop = GLib.MainLoop()
    service = Agent(loop) if ROLE == "agent" else Hub(loop)
    for sig in (signal.SIGTERM, signal.SIGINT):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, service.stop)
    service.start()
    loop.run()
    if ROLE == "agent":
        sys.exit(1)


if __name__ == "__main__":
    main()
