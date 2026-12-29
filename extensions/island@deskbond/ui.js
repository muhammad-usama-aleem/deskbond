// Small helpers shared by the pill, the panel and the tabs.
import Clutter from 'gi://Clutter';
import Cogl from 'gi://Cogl';
import GLib from 'gi://GLib';
import St from 'gi://St';

// Timers by name: setting one again replaces it, and clear() stops them all.
export class Timers {
    constructor() {
        this._ids = new Map();
    }

    after(name, ms, callback) {
        this._add(name, ms, () => {
            this._ids.delete(name);
            callback();
            return GLib.SOURCE_REMOVE;
        });
    }

    every(name, ms, callback) {
        this._add(name, ms, () => {
            callback();
            return GLib.SOURCE_CONTINUE;
        });
    }

    _add(name, ms, callback) {
        this.stop(name);
        this._ids.set(name, GLib.timeout_add(GLib.PRIORITY_DEFAULT, ms, callback));
    }

    has(name) {
        return this._ids.has(name);
    }

    stop(name) {
        if (this._ids.has(name)) {
            GLib.source_remove(this._ids.get(name));
            this._ids.delete(name);
        }
    }

    clear() {
        for (const name of [...this._ids.keys()])
            this.stop(name);
    }
}

export function box(style_class, children = [], params = {}) {
    const actor = new St.BoxLayout({style_class, ...params});
    children.forEach(c => actor.add_child(c));
    return actor;
}

export function column(style_class, children = [], params = {}) {
    return box(style_class, children, {vertical: true, ...params});
}

export function label(style_class, text = '', params = {}) {
    return new St.Label({style_class, text, y_align: Clutter.ActorAlign.CENTER, ...params});
}

export function icon(icon_name, icon_size = 16, params = {}) {
    return new St.Icon({icon_name, icon_size, y_align: Clutter.ActorAlign.CENTER, ...params});
}

export function button(text, onClick, {icon_name = null, style_class = 'island-button', ...params} = {}) {
    const content = box('island-button-content', [], {x_align: Clutter.ActorAlign.CENTER});
    if (icon_name)
        content.add_child(icon(icon_name));
    if (text)
        content.add_child(label('', text));
    const b = new St.Button({style_class, child: content, can_focus: true, accessible_name: text || '', ...params});
    let last = 0;
    b.connect('clicked', () => {
        const before = last;
        last = Date.now();
        if (last - before > 400)  // a double click is one click, not on and off again
            onClick(b);
    });
    return b;
}

// A thin level bar that only changes its width.
export class Meter {
    constructor(width, color, height = 6) {
        this._width = width;
        this._fill = new St.Widget({style: `background-color: ${color}; border-radius: 99px;`, height, width: 0});
        this.actor = new St.Widget({style_class: 'island-meter', width, height, y_align: Clutter.ActorAlign.CENTER});
        this.actor.add_child(this._fill);
    }

    set(share, animate = true) {
        const width = Math.round(Math.max(0, Math.min(1, share || 0)) * this._width);
        if (animate && this.actor.mapped)
            this._fill.ease({width, duration: 250, mode: Clutter.AnimationMode.EASE_OUT_QUAD});
        else
            this._fill.width = width;
    }

    color(color) {
        this._fill.style = `background-color: ${color}; border-radius: 99px;`;
    }
}

// The accent colour of the user's GNOME theme, as CSS. The actor must be on the stage.
export function accentOf(actor) {
    const probe = new St.Widget({style_class: 'slider', visible: false});
    actor.add_child(probe);
    const [found, c] = probe.get_theme_node().lookup_color('-barlevel-active-background-color', true);
    probe.destroy();
    return found ? `rgb(${c.red}, ${c.green}, ${c.blue})` : 'rgb(80, 190, 210)';
}

// A CSS colour moved halfway to white, for small text on the dark pill.
export function lighter(color) {
    return `rgb(${color.match(/\d+/g).map(v => Math.round((Number(v) + 255) / 2)).join(', ')})`;
}

// The same moved halfway to black, for small text on a light pill.
export function deeper(color) {
    return `rgb(${color.match(/\d+/g).map(v => Math.round(Number(v) / 2)).join(', ')})`;
}

// An image of a GdkPixbuf that frees its memory with the actor (the theme's cache never would).
export function picture(pixbuf) {
    const content = St.ImageContent.new_with_preferred_size(pixbuf.get_width(), pixbuf.get_height());
    content.set_bytes(pixbuf.read_pixel_bytes(), pixbuf.get_has_alpha() ? Cogl.PixelFormat.RGBA_8888 : Cogl.PixelFormat.RGB_888,
        pixbuf.get_width(), pixbuf.get_height(), pixbuf.get_rowstride());
    return content;
}

export function size(bytes) {
    if (bytes >= 1024 ** 3)
        return `${(bytes / 1024 ** 3).toFixed(1)} GB`;
    if (bytes >= 1024 ** 2)
        return `${Math.round(bytes / 1024 ** 2)} MB`;
    return `${Math.max(0, Math.round(bytes / 1024))} KB`;
}

export function clock(seconds) {
    const s = Math.max(0, Math.floor(seconds));
    const pad = n => String(n).padStart(2, '0');
    const h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60;
    return h ? `${h}:${pad(m)}:${pad(s % 60)}` : `${m}:${pad(s % 60)}`;
}
