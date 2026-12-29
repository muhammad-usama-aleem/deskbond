#!/usr/bin/python3
"""Keyboard Lights: the keyboard lights in a window of their own, like HP's Light Studio. The four zones'
colours, effects, speed and brightness; saved looks; a look per app; and what the keyboard reacts to.

The deskbond service owns the keyboard (lights.py): this window only asks it, over
$XDG_RUNTIME_DIR/deskbond-lights.sock (one JSON object per line), and shows what it reports about 8
times a second. Started from the app grid, from Deskflow's Extras window or from the Island's Lights tab;
a second start brings the open window forward."""
import json
import os
import sys

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Pango, PangoCairo  # noqa: E402

APP_ID = "local.deskbond.Lights"
RUNTIME = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
SOCKET_PATH = os.path.join(RUNTIME, "deskbond-lights.sock")
RETRY = 2  # seconds between tries to reach the service
MAX_LINE = 1024 * 1024
ZONES = ("Right", "Centre", "Left", "WASD")  # the firmware's order
COLORS = ("ff0000", "ff4000", "ff8020", "ffc000", "c0ff00", "20ff20", "00ff90", "00ffe0", "00b0ff", "2060ff",
          "6030ff", "b030ff", "ff30e0", "ff3080", "ffffff", "000000")
EFFECTS = (("steady", "Steady"), ("breathing", "Breathing"), ("wave", "Wave"), ("rainbow", "Rainbow"),
           ("candle", "Candle"), ("aurora", "Aurora"), ("screen", "Screen"), ("pulse", "Pulse"), ("spectrum", "Spectrum"))
OWN = ("steady", "breathing", "wave", "candle", "pulse", "spectrum")  # effects that use the zones' own colours
WHY = {"song": "Showing the song's colour. Yours come back when it stops.",
       "memory": "Amber, because memory is nearly full.", "timer": "A timer just ended.",
       "app": "Showing the look saved for the app in front."}
HOLD = 1.2  # seconds a control keeps what you set before the service's reports may move it again
PROBE = os.environ.get("EXTRAS_PROBE")  # tests only: a file where the window says where its controls are

# The HP OMEN 16's keys, row by row: (label, width in key units). Zones by where a key sits, as on the keyboard.
ROWS = [
    [("Esc", 1)] + [(f"F{i}", 1) for i in range(1, 13)] + [("Ins", 1), ("Del", 1)],
    [("`", 1)] + [(c, 1) for c in "1234567890-="] + [("⌫", 2)],
    [("Tab", 1.5)] + [(c, 1) for c in "QWERTYUIOP[]"] + [("\\", 1.5)],
    [("Caps", 1.75)] + [(c, 1) for c in "ASDFGHJKL;'"] + [("Enter", 2.25)],
    [("Shift", 2.25)] + [(c, 1) for c in "ZXCVBNM,./"] + [("Shift", 1.75), ("↑", 1)],
    [("Ctrl", 1.25), ("Fn", 1), ("❖", 1), ("Alt", 1.25), ("", 5.5), ("Alt", 1), ("Ctrl", 1), ("←", 1), ("↓", 1),
     ("→", 1)],
]
WASD = {(2, 2), (3, 1), (3, 2), (3, 3)}  # (row, index) of W, A, S, D
UNITS = 15


def zone_of(row, index, centre):
    """centre: the key's middle, 0-1 across the keyboard."""
    if (row, index) in WASD:
        return 3
    return 2 if centre < 0.34 else 1 if centre < 0.67 else 0


def keys():
    """Every key: (label, x, y, w, h, zone) in key units (the function row is lower)."""
    out, y = [], 0.0
    for r, row in enumerate(ROWS):
        height = 0.7 if r == 0 else 1.0
        total = sum(w for _, w in row)
        scale = UNITS / total
        x = 0.0
        for i, (label, width) in enumerate(row):
            w = width * scale
            out.append((label, x, y, w, height, zone_of(r, i, (x + w / 2) / UNITS)))
            x += w
        y += height
    return out, y


KEYS, KEYS_HEIGHT = keys()


def rgb(color):
    return tuple(int(color[i:i + 2], 16) / 255 for i in (0, 2, 4))


def valid(color):
    return isinstance(color, str) and len(color) == 6 and all(c in "0123456789abcdef" for c in color)


def hex_of(text):
    text = text.strip().lower().lstrip("#")
    return text if valid(text) else None


CSS = ("".join(f".swatch-{c} {{ background: #{c}; }}\n" for c in COLORS) + """
.keyboard-card { background-color: #121214; border-radius: 18px; padding: 18px; }
.swatch { min-width: 30px; min-height: 30px; border-radius: 99px; padding: 0; border: 2px solid alpha(white, 0.15); }
.swatch:hover { border-color: alpha(white, 0.6); }
.note-warn { color: #ffb84d; }
.zone-chips button:checked { font-weight: bold; }
""").encode()


class Link:
    """The connection to the service, tried again every few seconds while it isn't there."""

    def __init__(self, on_message, on_state):
        self.on_message, self.on_state = on_message, on_state
        self.conn = self.reader = None
        self.cancel = None
        self.connected = False
        self.retry = 0
        self.connect()

    def connect(self):
        self.retry = 0
        self.cancel = Gio.Cancellable()
        Gio.SocketClient().connect_async(Gio.UnixSocketAddress.new(SOCKET_PATH), self.cancel, self.on_connected)
        return False

    def on_connected(self, client, result):
        try:
            self.conn = client.connect_finish(result)
        except GLib.Error:
            self.later()
            return
        self.reader = Gio.DataInputStream.new(self.conn.get_input_stream())
        self.reader.set_newline_type(Gio.DataStreamNewlineType.LF)
        self.connected = True
        self.on_state(True)
        self.read()

    def later(self):
        if self.retry == 0 and self.cancel is not None and not self.cancel.is_cancelled():
            self.retry = GLib.timeout_add_seconds(RETRY, self.connect)

    def read(self):
        self.reader.read_line_async(GLib.PRIORITY_DEFAULT, self.cancel, self.on_line)

    def on_line(self, reader, result):
        try:
            line, _length = reader.read_line_finish_utf8(result)
        except GLib.Error:
            line = None
        if line is None:
            self.lost()
            return
        if len(line) <= MAX_LINE:
            try:
                message = json.loads(line)
            except ValueError:
                message = None
            if isinstance(message, dict):
                self.on_message(message)
        self.read()

    def lost(self):
        if self.conn is not None:
            self.conn.close_async(GLib.PRIORITY_DEFAULT, None, None)
        self.conn = self.reader = None
        if self.connected:
            self.connected = False
            self.on_state(False)
        self.later()

    def send(self, **message):
        if self.conn is None:
            return False
        try:
            self.conn.get_output_stream().write_all((json.dumps(message) + "\n").encode(), None)
        except GLib.Error:
            self.lost()
            return False
        return True

    def close(self):
        if self.cancel is not None:
            self.cancel.cancel()
        if self.retry:
            GLib.source_remove(self.retry)
            self.retry = 0
        if self.conn is not None:
            self.conn.close(None)
            self.conn = None


class KeyboardView(Gtk.DrawingArea):
    """The keyboard, lit as the real one is. Click keys to pick their zone; click the same zone again for all."""

    def __init__(self, on_pick):
        super().__init__(hexpand=True, content_height=210)
        self.on_pick = on_pick
        self.colors = ["303034"] * 4
        self.picked = {0, 1, 2, 3}
        self.dark = True
        self.set_draw_func(self.draw)
        click = Gtk.GestureClick()
        click.connect("pressed", self.on_click)
        self.add_controller(click)
        self.set_cursor(Gdk.Cursor.new_from_name("pointer", None))
        self.set_tooltip_text("Click keys to colour just their zone; click them again for the whole keyboard")

    def geometry(self, width, height):
        unit = min(width / UNITS, height / KEYS_HEIGHT)
        return unit, (width - unit * UNITS) / 2, (height - unit * KEYS_HEIGHT) / 2

    def draw(self, _area, cr, width, height):
        unit, ox, oy = self.geometry(width, height)
        gap = max(2.0, unit * 0.08)
        for label, x, y, w, h, zone in KEYS:
            left, top, kw, kh = ox + x * unit + gap / 2, oy + y * unit + gap / 2, w * unit - gap, h * unit - gap
            r, g, b = rgb(self.colors[zone]) if not self.dark else (0.19, 0.19, 0.2)
            rounded(cr, left, top, kw, kh, unit * 0.14)
            cr.set_source_rgb(0.08 + r * 0.3, 0.08 + g * 0.3, 0.08 + b * 0.3)  # the key's face, lit from under
            cr.fill()
            if not self.dark:  # the light around its edge
                rounded(cr, left, top, kw, kh, unit * 0.14)
                cr.set_source_rgba(r, g, b, 0.85)
                cr.set_line_width(max(1.5, unit * 0.05))
                cr.stroke()
            if zone in self.picked and len(self.picked) < 4:
                rounded(cr, left - 1, top - 1, kw + 2, kh + 2, unit * 0.16)
                cr.set_source_rgba(1, 1, 1, 0.9)
                cr.set_line_width(2)
                cr.stroke()
            if label:  # with Pango, which finds a font for the arrows and symbols
                cr.set_source_rgba(1, 1, 1, 0.92 if not self.dark else 0.35)
                layout = PangoCairo.create_layout(cr)
                font = Pango.FontDescription.from_string("Sans")
                font.set_absolute_size(max(8.0, unit * (0.26 if len(label) > 1 else 0.34)) * Pango.SCALE)
                layout.set_font_description(font)
                layout.set_text(label, -1)
                _ink, logical = layout.get_pixel_extents()
                cr.move_to(left + (kw - logical.width) / 2, top + (kh - logical.height) / 2)
                PangoCairo.show_layout(cr, layout)

    def on_click(self, _gesture, _n, px, py):
        unit, ox, oy = self.geometry(self.get_width(), self.get_height())
        for _label, x, y, w, h, zone in KEYS:
            if ox + x * unit <= px < ox + (x + w) * unit and oy + y * unit <= py < oy + (y + h) * unit:
                self.on_pick(zone)
                return

    def show(self, colors, dark):
        if colors != self.colors or dark != self.dark:
            self.colors, self.dark = list(colors), dark
            self.queue_draw()


def rounded(cr, x, y, w, h, r):
    r = min(r, w / 2, h / 2)
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -1.5708, 0)
    cr.arc(x + w - r, y + h - r, r, 0, 1.5708)
    cr.arc(x + r, y + h - r, r, 1.5708, 3.14159)
    cr.arc(x + r, y + r, r, 3.14159, 4.71239)
    cr.close_path()


def dots(colors):
    """A saved look's four colours, as dots (left to right as on the keyboard)."""
    area = Gtk.DrawingArea(content_width=4 * 18, content_height=14, valign=Gtk.Align.CENTER)

    def draw(_a, cr, _w, h):
        for i, c in enumerate([colors[2], colors[3], colors[1], colors[0]]):  # left, WASD, centre, right
            cr.set_source_rgb(*rgb(c))
            cr.arc(7 + i * 18, h / 2, 6.5, 0, 6.2832)
            cr.fill()
    area.set_draw_func(draw)
    return area


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Keyboard Lights", default_width=1060, default_height=820)
        self.state = None  # the service's last report
        self.held = {}  # control -> time until which reports leave it alone
        self.updating = False
        self.picked = {0, 1, 2, 3}

        header = Adw.HeaderBar()
        self.master = Gtk.Switch(valign=Gtk.Align.CENTER, tooltip_text="Keyboard lights on or off")
        self.master.connect("notify::active", self.on_master)
        self.add_action(Gio.PropertyAction.new("lights", self.master, "active"))  # win.lights (also over D-Bus)
        header.pack_start(self.master)
        header.pack_start(Gtk.Label(label="Lights", css_classes=["heading"]))
        self.stack = Adw.ViewStack()
        self.switcher = Adw.ViewSwitcher(stack=self.stack, policy=Adw.ViewSwitcherPolicy.WIDE)
        header.set_title_widget(self.switcher)

        self.keyboard = KeyboardView(self.on_pick)
        self.zone_chips = Gtk.Box(spacing=6, halign=Gtk.Align.CENTER, css_classes=["zone-chips"])
        self.zone_buttons = []
        for i, name in [(None, "All keys")] + list(enumerate(ZONES)):
            b = Gtk.ToggleButton(label=name, css_classes=["pill"])
            b.connect("clicked", lambda _b, i=i: self.on_pick(i, chip=True))
            self.zone_chips.append(b)
            self.zone_buttons.append((i, b))
        self.note = Gtk.Label(wrap=True, justify=Gtk.Justification.CENTER, css_classes=["dim-label"])
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, css_classes=["keyboard-card"])
        for w in (self.keyboard, self.zone_chips, self.note):
            card.append(w)

        self.stack.add_titled_with_icon(self.look_page(), "look", "Look", "applications-graphics-symbolic")
        self.stack.add_titled_with_icon(self.saved_page(), "saved", "Saved looks", "starred-symbolic")
        self.stack.add_titled_with_icon(self.apps_page(), "apps", "Per-app", "view-app-grid-symbolic")
        self.stack.add_titled_with_icon(self.reacts_page(), "reacts", "Reactions", "media-playlist-shuffle-symbolic")

        self.banner = Adw.Banner(title="Connecting to the Deskflow extras service…")
        self.banner.set_revealed(True)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, margin_start=18, margin_end=18,
                       margin_top=12, margin_bottom=18)
        body.append(card)
        body.append(self.stack)
        scroller = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER, child=body)
        self.toasts = Adw.ToastOverlay(child=scroller)
        view = Adw.ToolbarView(content=self.toasts)
        view.add_top_bar(header)
        view.add_top_bar(self.banner)
        self.set_content(view)
        self.sensitive_parts = [card, self.stack]
        self.show_picked()
        self.link = Link(self.on_message, self.on_link)
        self.connect("close-request", lambda *_: self.link.close() or False)

    # ---- pages ----
    def group(self, title, description=None):
        return Adw.PreferencesGroup(title=title, description=description)

    def look_page(self):
        """Two columns, so the colours, effects and levels all show without scrolling."""
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18, hexpand=True)
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18, hexpand=True)
        columns = Gtk.Box(spacing=24, homogeneous=True, margin_top=6)
        columns.append(left)
        columns.append(right)
        effects = self.group("Effect")
        flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=4, column_spacing=6,
                           row_spacing=6, homogeneous=True)
        self.effect_buttons = {}
        first = None
        for name, label in EFFECTS:
            b = Gtk.ToggleButton(label=label, group=first)
            first = first or b
            b.connect("toggled", lambda b, name=name: b.get_active() and self.send_set(effect=name, hold=("effect",)))
            self.effect_buttons[name] = b
            flow.append(b)
        effects.add(flow)
        self.effect_note = Gtk.Label(wrap=True, xalign=0, css_classes=["dim-label"], margin_top=6)
        effects.add(self.effect_note)
        right.append(effects)

        colours = self.group("Colour", "For the keys picked above.")
        row = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=9, min_children_per_line=9,
                          column_spacing=6, row_spacing=6)
        self.swatches = {}
        for c in COLORS:
            b = Gtk.Button(css_classes=["swatch", f"swatch-{c}"], tooltip_text="Dark" if c == "000000" else f"#{c}")
            self.swatches[c] = b
            b.connect("clicked", lambda _b, c=c: self.paint(c))
            row.append(b)
        self.picker = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog(with_alpha=False), tooltip_text="Any colour")
        self.picker.connect("notify::rgba", self.on_picker)
        row.append(self.picker)
        colours.add(row)
        self.code = Adw.EntryRow(title="Colour code, like #ff8800", show_apply_button=True)
        self.code.connect("apply", self.on_code)
        colours.add(self.code)
        left.append(colours)

        levels = self.group("Levels")
        self.brightness = Adw.SpinRow.new_with_range(5, 100, 5)
        self.brightness.set_title("Brightness")
        self.brightness.connect("notify::value", lambda r, _p: self.send_set(brightness=int(r.get_value()), hold=("brightness",)))
        self.speed = Adw.SpinRow.new_with_range(1, 10, 1)
        self.speed.set_title("Speed")
        self.speed.connect("notify::value", lambda r, _p: self.send_set(speed=int(r.get_value()), hold=("speed",)))
        levels.add(self.brightness)
        levels.add(self.speed)
        right.append(levels)
        return Adw.Clamp(maximum_size=1000, child=columns)

    def saved_page(self):
        page = Adw.PreferencesPage()
        add = self.group("Save the look you have now")
        self.save_name = Adw.EntryRow(title="Name, like Gaming or Night", show_apply_button=True)
        self.save_name.connect("apply", self.on_save)
        add.add(self.save_name)
        page.add(add)
        self.saved_group = self.group("Saved looks")
        self.saved_rows, self.saved_buttons = [], {}
        page.add(self.saved_group)
        return page

    def apps_page(self):
        page = Adw.PreferencesPage()
        top = self.group("A look for each app", "While the app is in front, the keyboard wears its look. A song, a "
                                                "timer or full memory still come first.")
        self.apps_switch = Adw.SwitchRow(title="Per-app looks")
        self.apps_switch.connect("notify::active", lambda r, _p: self.send_switch("lights_apps", r.get_active()))
        top.add(self.apps_switch)
        page.add(top)
        add = self.group("Add one", "Pick from the apps that have a window open now.")
        self.app_pick = Adw.ComboRow(title="App")
        self.look_pick = Adw.ComboRow(title="Look")
        button = Gtk.Button(label="Add", valign=Gtk.Align.CENTER, css_classes=["suggested-action"])
        button.connect("clicked", self.on_add_rule)
        self.add_rule_row = Adw.ActionRow(title="")
        self.add_rule_row.add_suffix(button)
        self.add_rule_button = button
        for w in (self.app_pick, self.look_pick, self.add_rule_row):
            add.add(w)
        page.add(add)
        self.rules_group = self.group("Apps with a look")
        self.rule_rows, self.rule_buttons = [], {}
        page.add(self.rules_group)
        self.app_choices = self.look_choices = None
        return page

    def reacts_page(self):
        page = Adw.PreferencesPage()
        group = self.group("The keyboard reacts")
        self.react_rows = {}
        for key, title, subtitle in (("lights_music", "Take the song's colour", "While music plays (needs the Island)"),
                                     ("lights_timer", "Flash when a timer ends", "A few white flashes"),
                                     ("lights_memory", "Amber when memory is nearly full", "Until there is room again")):
            row = Adw.SwitchRow(title=title, subtitle=subtitle)
            row.connect("notify::active", lambda r, _p, key=key: self.send_switch(key, r.get_active()))
            group.add(row)
            self.react_rows[key] = row
        page.add(group)
        return page

    # ---- asking the service ----
    def hold(self, *names):
        until = GLib.get_monotonic_time() / 1e6 + HOLD
        for name in names:
            self.held[name] = until

    def holding(self, name):
        return self.held.get(name, 0) > GLib.get_monotonic_time() / 1e6

    def send_set(self, hold=(), **fields):
        if self.updating:
            return
        self.hold(*hold)
        self.link.send(do="set", **fields)

    def send_switch(self, key, on):
        if self.updating:
            return
        self.hold(key)
        self.link.send(do="switch", key=key, on=on)

    def on_master(self, switch, _param):
        self.send_switch("lights", switch.get_active())

    def on_pick(self, zone, chip=False):
        if zone is None or (not chip and self.picked == {zone}):
            self.picked = {0, 1, 2, 3}
        else:
            self.picked = {zone}
        self.show_picked()

    def show_picked(self):
        self.updating = True
        for i, b in self.zone_buttons:
            b.set_active(self.picked == {0, 1, 2, 3} if i is None else self.picked == {i})
        self.updating = False
        self.keyboard.picked = self.picked
        self.keyboard.queue_draw()

    def paint(self, color):
        if not self.state:
            return
        colors = list(self.state["colors"])
        for i in self.picked:
            colors[i] = color
        fields = {"colors": colors}
        if self.state["effect"] not in OWN:
            fields["effect"] = "steady"  # rainbow, aurora and screen have colours of their own
        self.state = {**self.state, **fields}
        self.send_set(hold=("colors", "effect"), **fields)

    def on_picker(self, button, _param):
        if self.updating:
            return
        c = button.get_rgba()
        self.paint("".join(f"{round(v * 255):02x}" for v in (c.red, c.green, c.blue)))

    def on_code(self, row):
        color = hex_of(row.get_text())
        if color is None:
            self.toast("A colour is six digits or letters a–f, like #ff8800")
            return
        self.paint(color)
        row.set_text("")

    def on_save(self, row):
        name = " ".join(row.get_text().split())
        if not name:
            self.toast("Type a name first")
            return
        if self.link.send(do="save", name=name):
            row.set_text("")
            self.toast(f"Saved as {name}")

    def on_add_rule(self, _button):
        apps, looks = self.app_choices or [], self.look_choices or []
        i, j = self.app_pick.get_selected(), self.look_pick.get_selected()
        if not apps or not looks or i >= len(apps) or j >= len(looks):
            self.toast("Open the app and save a look first")
            return
        self.link.send(do="rule", app=apps[i]["app"], look=looks[j])

    def toast(self, text):
        self.toasts.add_toast(Adw.Toast(title=text, timeout=3))
        if PROBE:
            self.toasted = (getattr(self, "toasted", []) + [text])[-5:]

    # ---- what the service says ----
    def on_link(self, connected):
        self.banner.set_title("Connecting to the Deskflow extras service…" if not connected else "")
        self.banner.set_revealed(not connected)
        for w in self.sensitive_parts:
            w.set_sensitive(connected)
        self.master.set_sensitive(connected)
        if PROBE:
            self.probe()

    def on_message(self, m):
        if m.get("t") == "error":
            self.toast(str(m.get("text", ""))[:200])
            return
        if m.get("t") != "lights":
            return
        old, self.state = self.state, m
        self.updating = True
        try:
            self.show_state(m, old)
        finally:
            self.updating = False
        if PROBE:
            self.probe()

    def probe(self):
        """Tests only: where the controls are on the screen (the window's own surface coordinates)."""
        native = self.get_native()
        if native is None:
            return
        sx, sy = native.get_surface_transform()
        widgets = {}

        def put(name, w):
            if w is not None and w.get_mapped():
                ok, r = w.compute_bounds(native)
                if ok:
                    widgets[name] = [sx + r.get_x(), sy + r.get_y(), r.get_width(), r.get_height()]
        put("master", self.master)
        put("keyboard", self.keyboard)
        for i, b in self.zone_buttons:
            put(f"zone:{i}", b)
        for name, b in self.effect_buttons.items():
            put(f"effect:{name}", b)
        for c, b in self.swatches.items():
            put(f"swatch:{c}", b)
        def buttons(w):  # the switcher's buttons, in order
            out, c = [], w.get_first_child()
            while c is not None:
                out += [c] if isinstance(c, Gtk.ToggleButton) else buttons(c)
                c = c.get_next_sibling()
            return out
        for i, b in enumerate(buttons(self.switcher)):
            put(f"page:{i}", b)
        for name, w in (("brightness", self.brightness), ("speed", self.speed), ("code", self.code), ("save_name", self.save_name),
                        ("apps_switch", self.apps_switch), ("app_pick", self.app_pick), ("look_pick", self.look_pick),
                        ("add_rule", self.add_rule_button), *[(f"react:{k}", r) for k, r in self.react_rows.items()],
                        *[(f"saved:{k}", b) for k, b in self.saved_buttons.items()], *[(f"rule:{k}", b) for k, b in self.rule_buttons.items()]):
            put(name, w)
        unit, ox, oy = self.keyboard.geometry(self.keyboard.get_width(), self.keyboard.get_height())
        ok, kb = self.keyboard.compute_bounds(native)
        if ok:
            for zone in range(4):  # the middle of one key of each zone
                _l, x, y, w, h, _z = next(k for k in KEYS if k[5] == zone and k[0] not in ("", "Esc"))
                widgets[f"key:{zone}"] = [sx + kb.get_x() + ox + (x + w / 2) * unit, sy + kb.get_y() + oy + (y + h / 2) * unit, 1, 1]
        data = {"connected": self.link.connected, "picked": sorted(self.picked), "page": self.stack.get_visible_child_name(),
                "inside": [sx, sy, self.get_width(), self.get_height()],
                "banner": self.banner.get_revealed(), "widgets": widgets, "saved_rows": len(self.saved_rows),
                "rule_rows": len(self.rule_rows), "app_choices": self.app_choices, "toasts": getattr(self, "toasted", [])}
        try:
            with open(PROBE + ".tmp", "w", encoding="utf-8") as f:
                json.dump(data, f)
            os.replace(PROBE + ".tmp", PROBE)
        except OSError:
            pass

    def show_state(self, m, old):
        switches = m.get("switches", {})
        if not self.holding("lights"):
            self.master.set_active(bool(switches.get("lights")))
        on, problem, lit = m.get("on"), m.get("problem"), m.get("lit", True)
        live = m.get("live") if isinstance(m.get("live"), list) and all(valid(c) for c in m["live"]) else None
        self.keyboard.show(live or m.get("colors", self.keyboard.colors), dark=not on or bool(problem) or not lit)
        if not on:
            note, warn = "The keyboard lights are off. Switch them on at the top left.", False
        elif problem:
            note, warn = {"missing": "The keyboard lights' driver (omen-lights) isn't loaded.",
                          "denied": "The driver is there, but you aren't allowed to use it."}.get(problem, problem), True
        elif not lit:
            note, warn = "The keyboard's light is off. Press its light key (Fn+F4) to switch it on.", True
        else:
            note, warn = WHY.get(m.get("why")) or ("Click the same keys again to pick the whole keyboard"
                                                   if len(self.picked) == 1 else "Click keys to colour just their zone"), False
        self.note.set_label(note)
        self.note.set_css_classes(["note-warn"] if warn else ["dim-label"])

        effect = m.get("effect")
        if not self.holding("effect") and effect in self.effect_buttons:
            self.effect_buttons[effect].set_active(True)
        self.effect_note.set_label({"screen": "The keys take the colours at the left, middle and right of your screen.",
                                    "pulse": "The keyboard throbs with the beat of whatever is playing, in your colours "
                                             "(or the song's).",
                                    "spectrum": "Bass lights the left, mids the centre, treble the right, as the music plays.",
                                    "rainbow": "Rainbow has colours of its own; picking one goes back to Steady.",
                                    "aurora": "Aurora has colours of its own; picking one goes back to Steady."}.get(effect, ""))
        if not self.holding("brightness") and self.brightness.get_value() != m.get("brightness"):
            self.brightness.set_value(m.get("brightness", 100))
        if not self.holding("speed") and self.speed.get_value() != m.get("speed"):
            self.speed.set_value(m.get("speed", 5))
        self.speed.set_sensitive(effect not in ("steady", "screen", "pulse", "spectrum"))
        colors = m.get("colors") or []
        if colors and all(valid(c) for c in colors) and len(self.picked) == 1:
            want = Gdk.RGBA()
            want.parse(f"#{colors[next(iter(self.picked))]}")
            if not self.picker.get_rgba().equal(want):
                self.picker.set_rgba(want)
        for key, row in self.react_rows.items():
            if not self.holding(key):
                row.set_active(bool(switches.get(key)))
        if not self.holding("lights_apps"):
            self.apps_switch.set_active(bool(switches.get("lights_apps")))

        saved, apps, windows = m.get("saved", []), m.get("apps", []), m.get("windows", [])
        if old is None or old.get("saved") != saved:
            self.show_saved(saved)
        if old is None or old.get("saved") != saved or old.get("apps") != apps or old.get("windows") != windows:
            self.show_apps(saved, apps, windows)

    def show_saved(self, saved):
        for row in self.saved_rows:
            self.saved_group.remove(row)
        self.saved_rows, self.saved_buttons = [], {}
        if not saved:
            row = Adw.ActionRow(title="Nothing saved yet", subtitle="Set a look, then give it a name above.")
            self.saved_group.add(row)
            self.saved_rows.append(row)
            return
        names = dict(EFFECTS)
        for look in saved:
            name = look["name"]
            row = Adw.ActionRow(title=GLib.markup_escape_text(name),
                                subtitle=f"{names.get(look['effect'], look['effect'])}, brightness {look['brightness']}%")
            row.add_prefix(dots(look["colors"]) if look["effect"] in OWN else
                           Gtk.Image(icon_name="weather-clear-night-symbolic" if look["effect"] != "screen" else "video-display-symbolic"))
            use = Gtk.Button(label="Use", valign=Gtk.Align.CENTER)
            use.connect("clicked", lambda _b, n=name: self.link.send(do="use", name=n))
            rename = Gtk.MenuButton(icon_name="document-edit-symbolic", valign=Gtk.Align.CENTER, tooltip_text="Rename",
                                    css_classes=["flat"])
            rename.set_popover(self.rename_popover(name))
            delete = Gtk.Button(icon_name="user-trash-symbolic", valign=Gtk.Align.CENTER, tooltip_text="Delete",
                                css_classes=["flat"])
            delete.connect("clicked", lambda _b, n=name: self.link.send(do="delete", name=n))
            for kind, w in (("use", use), ("rename", rename), ("delete", delete)):
                row.add_suffix(w)
                self.saved_buttons[f"{kind}:{name}"] = w
            self.saved_group.add(row)
            self.saved_rows.append(row)

    def rename_popover(self, name):
        entry = Gtk.Entry(text=name, activates_default=True, width_chars=24)
        pop = Gtk.Popover(child=entry)

        def done(_e):
            new = " ".join(entry.get_text().split())
            if new and new != name:
                self.link.send(do="rename", name=name, to=new)
            pop.popdown()
        entry.connect("activate", done)
        return pop

    def show_apps(self, saved, apps, windows):
        known = {w["app"]: w["name"] for w in windows}
        for rule in apps:
            known.setdefault(rule["app"], rule["app"])
        self.app_choices = [{"app": a, "name": n} for a, n in sorted(known.items(), key=lambda kv: kv[1].lower())]
        self.look_choices = [look["name"] for look in saved]
        self.app_pick.set_model(Gtk.StringList.new([c["name"] for c in self.app_choices] or ["No app windows open"]))
        self.look_pick.set_model(Gtk.StringList.new(self.look_choices or ["No saved looks yet"]))
        for row in self.rule_rows:
            self.rules_group.remove(row)
        self.rule_rows, self.rule_buttons = [], {}
        if not apps:
            row = Adw.ActionRow(title="None yet")
            self.rules_group.add(row)
            self.rule_rows.append(row)
            return
        for rule in apps:
            row = Adw.ActionRow(title=GLib.markup_escape_text(known.get(rule["app"], rule["app"])),
                                subtitle=GLib.markup_escape_text(f"{rule['look']}  ·  {rule['app']}"))
            remove = Gtk.Button(icon_name="user-trash-symbolic", valign=Gtk.Align.CENTER, tooltip_text="Remove",
                                css_classes=["flat"])
            remove.connect("clicked", lambda _b, a=rule["app"]: self.link.send(do="rule", app=a, look=None))
            row.add_suffix(remove)
            self.rule_buttons[rule["app"]] = remove
            self.rules_group.add(row)
            self.rule_rows.append(row)


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.window = None

    def do_startup(self):
        Adw.Application.do_startup(self)
        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)  # as Light Studio is
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), provider,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    def do_activate(self):
        if self.window is None:
            self.window = Window(self)
        self.window.present()


if __name__ == "__main__":
    GLib.set_prgname(APP_ID)  # the window's class, so the dock shows it under its launcher
    GLib.set_application_name("Keyboard Lights")
    sys.exit(App().run(sys.argv))
