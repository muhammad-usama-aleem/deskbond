// Desktop widgets: a clock, the calendar, the weather and the batteries over the wallpaper (Hidamari's video and
// the desktop icons are windows of the "desktop" kind: the widgets sit just above them, under every app window).
// They let clicks through to the desktop icons, except while "move them by dragging" is on. The switches come
// from Deskflow's extras.json; the weather and batteries from the deskbond service's widgets.json.
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import St from 'gi://St';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {BatteryCard, CalendarCard, ClockCard, MEDIUM, WeatherCard} from './cards.js';

const HOME = GLib.get_home_dir();
const SWITCHES = GLib.build_filenamev([HOME, '.var/app/org.deskflow.deskflow/config/Deskflow/extras.json']);
const STATE = GLib.build_filenamev([GLib.getenv('XDG_STATE_HOME') || GLib.build_filenamev([HOME, '.local/state']), 'deskbond']);
const DATA = GLib.build_filenamev([STATE, 'widgets.json']);
const PLACE = GLib.build_filenamev([STATE, 'widgets-place.json']);
export const CORNERS = ['top-left', 'top-right', 'bottom-left', 'bottom-right'];
const MARGIN = 28;

function readJson(path) {
    try {
        const [, bytes] = GLib.file_get_contents(path);
        const data = JSON.parse(new TextDecoder().decode(bytes));
        return typeof data === 'object' && data !== null && !Array.isArray(data) ? data : null;
    } catch (e) {
        return null;
    }
}

// Where the column goes: dragged there (kept on the work area), or the chosen corner.
export function placeFor(area, size, corner, dragged) {
    const [w, h] = size;
    if (dragged)
        return [Math.round(Math.max(area.x, Math.min(dragged.x, area.x + area.width - w))),
            Math.round(Math.max(area.y, Math.min(dragged.y, area.y + area.height - h)))];
    const right = corner.endsWith('right'), bottom = corner.startsWith('bottom');
    return [area.x + (right ? area.width - w - MARGIN : MARGIN), area.y + (bottom ? area.height - h - MARGIN : MARGIN)];
}

class Widgets {
    constructor() {
        this._switches = {};
        this._timers = new Map();
        this._cards = new Map();
        this._interface = new Gio.Settings({schema_id: 'org.gnome.desktop.interface'});
    }

    start() {
        this.actor = new St.BoxLayout({name: 'deskflow-widgets', vertical: true, style_class: 'dfw-column', reactive: false});
        global.window_group.add_child(this.actor);
        this._readSwitches();
        this._data = readJson(DATA) ?? {};
        this._place = readJson(PLACE);
        this._monitors = [[SWITCHES, () => this._readSwitches() && this._sync()], [DATA, () => this._readData()]].map(([path, then]) => {
            const m = Gio.File.new_for_path(path).monitor_file(Gio.FileMonitorFlags.WATCH_MOVES, null);
            m.connect('changed', () => this._later(path, 150, then));
            return m;
        });
        global.display.connectObject('restacked', () => this._restack(), this);
        Main.layoutManager.connectObject('monitors-changed', () => this._position(), 'startup-complete', () => this._position(), this);
        this.actor.connectObject('notify::width', () => this._position(), 'notify::height', () => this._position(), this);
        this._sync();
        this._tick();
    }

    _later(name, ms, callback) {
        if (this._timers.has(name))
            GLib.source_remove(this._timers.get(name));
        this._timers.set(name, GLib.timeout_add(GLib.PRIORITY_DEFAULT, ms, () => {
            this._timers.delete(name);
            callback();
            return GLib.SOURCE_REMOVE;
        }));
    }

    // The clock and calendar move on at each new minute.
    _tick() {
        const now = GLib.DateTime.new_now_local();
        this._later('tick', (60 - now.get_second()) * 1000 + 50, () => {
            this._cards.get('clock')?.update();
            this._cards.get('calendar')?.update();
            this._tick();
        });
    }

    _readSwitches() {
        const saved = readJson(SWITCHES);
        if (!saved)
            return false;  // missing or damaged: the last ones stay
        const corner = CORNERS.includes(saved.widgets_corner) ? saved.widgets_corner : 'top-left';
        if (this._corner !== undefined && corner !== this._corner && this._place) {
            this._place = null;  // a corner picked: the dragged spot is forgotten
            GLib.unlink(PLACE);
        }
        this._corner = corner;
        this._switches = saved;
        return true;
    }

    _on(part) {
        return this._switches[`widgets_${part}`] !== false;
    }

    _readData() {
        this._data = readJson(DATA) ?? this._data;
        this._fill();
    }

    // ---- which widgets, and their contents ----
    _sync() {
        const want = [['clock', ClockCard], ['weather', WeatherCard], ['calendar', CalendarCard], ['battery', BatteryCard]]
            .filter(([kind]) => this._on(kind));
        for (const [kind, card] of this._cards) {
            if (!want.some(([k]) => k === kind)) {
                card.destroy();
                this._cards.delete(kind);
            }
        }
        for (const [kind, Card] of want) {
            if (!this._cards.has(kind))
                this._cards.set(kind, kind === 'clock' ? new Card(this._interface) : new Card());
        }
        // Small ones two to a row, the calendar a row of its own (as a Mac lays them out). The old rows are
        // emptied and destroyed outright (left to the garbage collector, they'd take their cards with them).
        const oldRows = this.actor.get_children();
        this._cards.forEach(card => card.actor.get_parent()?.remove_child(card.actor));
        oldRows.forEach(row => row.destroy());
        const smalls = want.filter(([k]) => k !== 'calendar').map(([k]) => this._cards.get(k).actor);
        const rows = [];
        for (let i = 0; i < smalls.length; i += 2)
            rows.push(smalls.slice(i, i + 2));
        if (this._cards.has('calendar'))
            rows.splice(Math.min(1, rows.length), 0, [this._cards.get('calendar').actor]);
        for (const row of rows) {
            const box = new St.BoxLayout({style_class: 'dfw-row', width: MEDIUM});
            row.forEach(a => box.add_child(a));
            this.actor.add_child(box);
        }
        this.actor.visible = rows.length > 0;
        this._moving(this._switches.widgets_move === true);
        this._fill();
        this._restack();
        this._position();
    }

    _fill() {
        this._cards.get('weather')?.show(this._data.weather);
        this._cards.get('battery')?.show(this._data.battery, this._data.phone, this._data.here);
    }

    // ---- where: just above the desktop-kind windows (wallpaper video, desktop icons), under the rest ----
    _restack() {
        if (this._restacking)
            return;
        this._restacking = true;
        const desktops = global.get_window_actors().filter(a => a.meta_window.get_window_type() === Meta.WindowType.DESKTOP);
        const below = desktops.at(-1) ?? Main.layoutManager._backgroundGroup;
        if (below.get_parent() === global.window_group && this.actor.get_parent() === global.window_group) {
            const children = global.window_group.get_children();
            if (children.indexOf(this.actor) !== children.indexOf(below) + 1)
                global.window_group.set_child_above_sibling(this.actor, below);
        }
        this._restacking = false;
    }

    _position() {
        if (!this.actor || this._dragging)
            return;
        const monitor = Main.layoutManager.primaryIndex;
        if (monitor < 0)
            return;
        const area = Main.layoutManager.getWorkAreaForMonitor(monitor);
        const [x, y] = placeFor(area, [this.actor.width, this.actor.height], this._corner ?? 'top-left', this._place);
        this.actor.set_position(x, y);
    }

    // ---- moving them: grab the column and drag it anywhere ----
    _moving(on) {
        if (on === !!this._move)
            return;
        if (on) {
            this.actor.reactive = true;
            this.actor.add_style_class_name('dfw-moving');
            Main.layoutManager.trackChrome(this.actor, {affectsInputRegion: true});
            this._move = this.actor.connect('button-press-event', (_a, event) => this._startDrag(event));
        } else {
            this._endDrag();
            this.actor.disconnect(this._move);
            this._move = 0;
            Main.layoutManager.untrackChrome(this.actor);
            this.actor.reactive = false;
            this.actor.remove_style_class_name('dfw-moving');
        }
    }

    _startDrag(event) {
        if (event.get_button() !== 1)
            return Clutter.EVENT_PROPAGATE;
        this._endDrag();  // (a drag whose release went astray)
        const [px, py] = event.get_coords();
        this._offset = [px - this.actor.x, py - this.actor.y];
        this._dragging = global.stage.grab(this.actor);
        // While the column holds the pointer, its events come to it (not through the stage).
        this._dragEvents = this.actor.connect('captured-event', (_a, e) => {
            const type = e.type();
            if (type === Clutter.EventType.MOTION) {
                const [x, y] = e.get_coords();
                this.actor.set_position(Math.round(x - this._offset[0]), Math.round(y - this._offset[1]));
                return Clutter.EVENT_STOP;
            }
            if (type === Clutter.EventType.BUTTON_RELEASE) {
                this._endDrag(true);
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });
        return Clutter.EVENT_STOP;
    }

    _endDrag(keep = false) {
        if (!this._dragging)
            return;
        this.actor.disconnect(this._dragEvents);
        this._dragging.dismiss();
        this._dragging = null;
        if (keep) {
            this._place = {x: this.actor.x, y: this.actor.y, corner: this._corner};
            try {
                GLib.mkdir_with_parents(STATE, 0o700);
                GLib.file_set_contents(PLACE, JSON.stringify(this._place));
            } catch (e) {
                console.warn(`widgets: couldn't keep where they are: ${e.message}`);
            }
        }
        this._position();  // held on the work area
    }

    destroy() {
        this._timers.forEach(id => GLib.source_remove(id));
        this._timers.clear();
        this._monitors?.forEach(m => m.cancel());
        global.display.disconnectObject(this);
        Main.layoutManager.disconnectObject(this);
        this._interface.disconnectObject?.(this);
        if (this._move)
            this._moving(false);
        this._cards.forEach(card => card.destroy());
        this._cards.clear();
        this.actor?.destroy();
        this.actor = null;
    }
}

export default class WidgetsExtension extends Extension {
    enable() {
        this._widgets = new Widgets();
        try {
            this._widgets.start();
        } catch (e) {
            this.disable();
            throw e;
        }
    }

    disable() {
        this._widgets?.destroy();
        this._widgets = null;
    }
}
