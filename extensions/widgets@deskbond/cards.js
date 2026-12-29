// The widgets themselves: each a card that shows one thing, told what to show by extension.js.
import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';
import Shell from 'gi://Shell';
import St from 'gi://St';
import * as Calendar from 'resource:///org/gnome/shell/ui/calendar.js';

export const SMALL = 170, GAP = 14, MEDIUM = SMALL * 2 + GAP;

function label(style_class, text = '', params = {}) {
    const l = new St.Label({style_class, text, ...params});
    l.clutter_text.ellipsize = Pango.EllipsizeMode.END;
    return l;
}

function card(width, kind) {
    return new St.BoxLayout({style_class: `dfw-card dfw-${kind}`, vertical: true, width, height: SMALL});
}

// ---- the clock ----
export class ClockCard {
    constructor(interfaceSettings) {
        this._settings = interfaceSettings;
        this.actor = card(SMALL, 'clock');
        this._time = label('dfw-time', '', {x_align: Clutter.ActorAlign.START});
        this._day = label('dfw-dim', '');
        this._date = label('dfw-strong', '');
        this.actor.add_child(this._day);
        this.actor.add_child(this._date);
        this.actor.add_child(new St.Widget({y_expand: true}));
        this.actor.add_child(this._time);
        this._settings.connectObject('changed::clock-format', () => this.update(), this);
        this.update();
    }

    update() {
        const now = GLib.DateTime.new_now_local();
        const twelve = this._settings.get_string('clock-format') === '12h';
        this._time.text = now.format(twelve ? '%l:%M' : '%H:%M').trim() + (twelve ? now.format(' %p') : '');
        this._day.text = now.format('%A');
        this._date.text = now.format('%e %B').trim();
    }

    destroy() {
        this._settings.disconnectObject(this);
        this.actor.destroy();
    }
}

// ---- the calendar: the month, and what comes next (GNOME's own calendar server, as the Island uses) ----
export class CalendarCard {
    constructor() {
        this.actor = new St.BoxLayout({style_class: 'dfw-card dfw-calendar', width: MEDIUM, height: SMALL});
        this._month = new St.BoxLayout({vertical: true, style_class: 'dfw-month', width: 150});
        this._next = new St.BoxLayout({vertical: true, style_class: 'dfw-next', x_expand: true});
        this.actor.add_child(this._month);
        this.actor.add_child(this._next);
        this._source = new Calendar.DBusEventSource();
        this._source.connectObject('changed', () => this._showNext(), this);
        this.update();
    }

    update() {
        const now = new Date();
        if (this._day !== now.getDate()) {
            this._day = now.getDate();
            this._drawMonth(now);
            const begin = new Date(now.getFullYear(), now.getMonth(), now.getDate());
            this._source.requestRange(begin, new Date(begin.getTime() + 2 * 86400000));
        }
        this._showNext();
    }

    _drawMonth(now) {
        this._month.destroy_all_children();
        this._month.add_child(label('dfw-month-name', now.toLocaleDateString(undefined, {month: 'long'}).toUpperCase()));
        const start = Shell.util_get_week_start();
        const grid = new St.Widget({layout_manager: new Clutter.GridLayout({column_homogeneous: true, row_homogeneous: true}),
            style_class: 'dfw-grid'});
        const layout = grid.layout_manager;
        const names = ['S', 'M', 'T', 'W', 'T', 'F', 'S'];
        for (let i = 0; i < 7; i++)
            layout.attach(label('dfw-weekday', names[(start + i) % 7], {x_align: Clutter.ActorAlign.CENTER}), i, 0, 1, 1);
        const first = new Date(now.getFullYear(), now.getMonth(), 1);
        const offset = (first.getDay() - start + 7) % 7;
        const days = new Date(now.getFullYear(), now.getMonth() + 1, 0).getDate();
        for (let d = 1; d <= days; d++) {
            const cell = offset + d - 1;
            const today = d === now.getDate();
            layout.attach(label(today ? 'dfw-day dfw-today' : 'dfw-day', String(d), {x_align: Clutter.ActorAlign.CENTER}),
                cell % 7, 1 + Math.floor(cell / 7), 1, 1);
        }
        this._month.add_child(grid);
    }

    _showNext() {
        this._next.destroy_all_children();
        const now = new Date();
        const begin = new Date(now.getFullYear(), now.getMonth(), now.getDate());
        const events = this._source.getEvents(begin, new Date(begin.getTime() + 2 * 86400000))
            .filter(e => e.end > now).slice(0, 2);
        this._next.add_child(label('dfw-dim dfw-small', 'UP NEXT'));
        if (!events.length) {
            this._next.add_child(label('dfw-strong', 'Nothing more today'));
            return;
        }
        for (const e of events) {
            const tomorrow = e.date.getDate() !== now.getDate() && e.date > now;
            const time = e.date.toLocaleTimeString(undefined, {hour: '2-digit', minute: '2-digit'});
            this._next.add_child(label('dfw-event', e.summary || '(no title)'));
            this._next.add_child(label('dfw-dim dfw-small', `${tomorrow ? 'Tomorrow ' : ''}${time}`));
        }
    }

    destroy() {
        this._source.disconnectObject(this);
        this._source.destroy?.();
        this.actor.destroy();
    }
}

// ---- the weather (the hub reads it from Open-Meteo, for your city) ----
export class WeatherCard {
    constructor() {
        this.actor = card(SMALL, 'weather');
        this._place = label('dfw-strong', 'Weather', {x_expand: true});
        this._icon = new St.Icon({icon_name: 'weather-clear-symbolic', icon_size: 26, style_class: 'dfw-weather-icon'});
        const top = new St.BoxLayout();
        top.add_child(this._place);
        top.add_child(this._icon);
        this._temp = label('dfw-temp', '–');
        this._words = label('dfw-small', '');
        this._range = label('dfw-small', '');
        this._sun = label('dfw-dim dfw-small', '');
        [top, this._temp, new St.Widget({y_expand: true}), this._words, this._range, this._sun].forEach(a => this.actor.add_child(a));
    }

    show(w) {
        if (!w) {
            this._temp.text = '–';
            this._words.text = 'No forecast yet';
            this._range.text = this._sun.text = '';
            return;
        }
        this._place.text = w.place;
        this._temp.text = `${w.temp}°`;
        this._icon.icon_name = w.icon;
        const when = GLib.DateTime.new_from_unix_local(Math.floor(w.updated)).format('%H:%M');
        this._words.text = w.stale ? `${w.words} · as of ${when}` : w.words;
        this._range.text = `H:${w.high}°  L:${w.low}°`;
        const now = GLib.DateTime.new_now_local().format('%H:%M');  // the next one, as a Mac shows it
        this._sun.text = now >= w.sunrise && now < w.sunset ? `Sunset ${w.sunset}` : `Sunrise ${w.sunrise}`;
    }

    destroy() {
        this.actor.destroy();
    }
}

// ---- the batteries: this laptop's and the phone's ----
export class BatteryCard {
    constructor() {
        this.actor = card(SMALL, 'battery');
        this.actor.add_child(label('dfw-dim dfw-small', 'BATTERIES'));
        this._rows = new St.BoxLayout({vertical: true, style_class: 'dfw-batteries', y_expand: true, y_align: Clutter.ActorAlign.END});
        this.actor.add_child(this._rows);
    }

    _row(iconName, name, percent, charging) {
        const level = Math.max(0, Math.min(100, percent));
        const bar = new St.Widget({style_class: 'dfw-bar', x_expand: true, layout_manager: new Clutter.BinLayout()});
        const fill = new St.Widget({style_class: level <= 15 && !charging ? 'dfw-fill dfw-low' : 'dfw-fill',
            x_align: Clutter.ActorAlign.START, y_expand: true});
        bar.add_child(fill);
        bar.connect('notify::width', () => fill.set_width(Math.round(bar.width * level / 100)));
        const head = new St.BoxLayout({style_class: 'dfw-battery-head'});
        head.add_child(new St.Icon({icon_name: iconName, icon_size: 16}));
        head.add_child(label('dfw-small', name, {x_expand: true}));
        head.add_child(label('dfw-strong', `${level}%${charging === 'full' ? '' : charging ? ' ⚡' : ''}`));
        const row = new St.BoxLayout({vertical: true, style_class: 'dfw-battery'});
        row.add_child(head);
        row.add_child(bar);
        return row;
    }

    show(battery, phone, here) {
        this._rows.destroy_all_children();
        if (battery)
            this._rows.add_child(this._row('computer-symbolic', here || 'Laptop', battery.percent,
                battery.state === 'Full' ? 'full' : battery.state === 'Charging'));
        if (phone)
            this._rows.add_child(this._row('phone-symbolic', phone.name || 'Phone', phone.percent, phone.charging));
        if (!battery && !phone)
            this._rows.add_child(label('dfw-dim dfw-small', 'No battery found'));
    }

    destroy() {
        this.actor.destroy();
    }
}
