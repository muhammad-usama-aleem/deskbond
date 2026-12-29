// The closed island: it lives inside GNOME's own clock button and takes the place of its label, so
// the button's menu, its keyboard shortcuts and its unread dot keep working.
import Clutter from 'gi://Clutter';
import Pango from 'gi://Pango';
import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {Meter, Timers, box, clock, deeper, icon, label, lighter, picture, size} from './ui.js';

const GROW = {duration: 260, mode: Clutter.AnimationMode.EASE_OUT_CUBIC};
const FADE = {duration: 140, mode: Clutter.AnimationMode.EASE_OUT_QUAD};
const AMBER = 'rgb(255, 184, 77)', WHITE = 'rgb(240, 240, 244)';

// Four bars that move while something plays, about ten steps a second.
export class Bars {
    constructor(height = 14, width = 3) {
        this.actor = box('island-bars', [], {y_align: Clutter.ActorAlign.CENTER});
        this._bars = [0, 1, 2, 3].map(() => {
            const bar = new St.Widget({width, height, y_align: Clutter.ActorAlign.CENTER});
            bar.set_pivot_point(0.5, 0.5);
            bar.scale_y = 0.25;
            this.actor.add_child(bar);
            return bar;
        });
        this._timers = new Timers();
        this._step = 0;
        this._on = false;
        this.actor.connect('notify::mapped', () => this._sync());
        this.actor.connect('destroy', () => this._timers.clear());
        this.setColor('rgb(235, 235, 240)');
    }

    setColor(color) {
        this._bars.forEach(b => (b.style = `background-color: ${color}; border-radius: 99px;`));
    }

    run(on) {
        this._on = on;
        this._sync();
    }

    _sync() {
        const moving = this._on && this.actor.mapped && St.Settings.get().enable_animations;
        if (moving && !this._timers.has('move')) {
            this._timers.every('move', 100, () => {
                const t = this._step++;
                this._bars.forEach((b, i) => {
                    const wave = Math.sin(t * (0.55 + i * 0.13) + i * 1.9) * 0.5 + Math.sin(t * (1.15 - i * 0.17) + i) * 0.5;
                    b.scale_y = 0.28 + 0.36 * (wave + 1);
                });
            });
        } else if (!moving) {
            this._timers.stop('move');
            this._bars.forEach((b, i) => (b.scale_y = this._on ? [0.5, 0.9, 0.65, 0.4][i] : 0.25));
        }
    }
}

export class Pill {
    constructor(accent) {
        this._timers = new Timers();
        this._menuButton = Main.panel.statusArea.dateMenu;
        this._clockDisplay = this._menuButton._clockDisplay;

        this._cover = new St.Widget({style_class: 'island-pill-cover', width: 20, height: 20, visible: false, y_align: Clutter.ActorAlign.CENTER});
        this._warnIcon = icon('dialog-warning-symbolic', 15, {visible: false, style: `color: ${AMBER};`});
        this._warnText = label('island-pill-warning', '', {visible: false});
        this._time = label('island-pill-time');
        this._title = label('island-pill-title', '', {visible: false});
        this._title.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        this._time.clutter_text.ellipsize = Pango.EllipsizeMode.NONE;  // whole while the pill is still growing
        this._left = label('island-pill-countdown', '', {visible: false});
        this._time.connect('style-changed', () => this._paintLeft());  // on the stage at last, or a new shade
        this.recolor(accent);
        this._left.clutter_text.ellipsize = Pango.EllipsizeMode.NONE;
        this._bars = new Bars();
        this._bars.actor.visible = false;
        this._live = box('island-pill-row', [this._warnIcon, this._warnText, this._cover, this._time, this._title, this._left, this._bars.actor],
            {x_align: Clutter.ActorAlign.CENTER, y_align: Clutter.ActorAlign.CENTER});

        this._flashIcon = icon('audio-volume-high-symbolic', 16);
        this._flashLevel = new Meter(130, WHITE);
        this._flashText = label('island-pill-flash-text');
        this._flash = box('island-pill-row', [this._flashIcon, this._flashLevel.actor, this._flashText],
            {x_align: Clutter.ActorAlign.CENTER, y_align: Clutter.ActorAlign.CENTER, opacity: 0});

        this.actor = new St.Widget({style_class: 'island-pill', layout_manager: new Clutter.BinLayout(),
            clip_to_allocation: true, y_align: Clutter.ActorAlign.CENTER});
        this.actor.add_child(this._live);
        this.actor.add_child(this._flash);
        this._flash.hide();

        this._menuButton.add_style_class_name('island-host');
        this._clockDisplay.get_parent().insert_child_above(this.actor, this._clockDisplay);
        this._clockDisplay.hide();
        this._clockBinding = this._clockDisplay.bind_property('text', this._time, 'text', 2 /* SYNC_CREATE */);
        this._time.connect('notify::text', () => this._fit());
        this.actor.connect('notify::mapped', () => this.actor.mapped && this._fit(false));
        this.actor.connect('style-changed', () => this._timers.after('style', 0, () => this._fit(false)));
    }

    recolor(accent) {
        this._accent = accent;
        this._paintLeft();
    }

    // The countdown in the highlight, lighter on a dark bar and deeper on a light one (the bar's own text says which).
    _paintLeft() {
        if (!this._accent)
            return;
        let light = true;
        if (this._time.get_stage()) {
            const t = this._time.get_theme_node().get_foreground_color();
            light = 0.299 * t.red + 0.587 * t.green + 0.114 * t.blue > 128;
        }
        this._left.style = `color: ${light ? lighter(this._accent) : deeper(this._accent)};`;
    }

    // Can a popup be seen here? Not in fullscreen, where GNOME hides the top bar.
    get visible() {
        return this.actor.mapped && !Main.layoutManager.primaryMonitor?.inFullscreen;
    }

    // Glide to the width the current content needs.
    _fit(animate = true) {
        if (!this.actor.mapped)
            return;
        const row = this._flashing ? this._flash : this._live;
        const pad = this.actor.get_theme_node().get_horizontal_padding();
        const width = Math.ceil(row.get_preferred_width(-1)[1] + pad);
        if (width === this._width)
            return;
        this._width = width;
        this.actor.remove_transition('width');
        if (animate && this.actor.width > 0)
            this.actor.ease({width, ...GROW});
        else
            this.actor.width = width;
    }

    // ---- music ----
    setMusic(players) {
        const song = players?.playing ? `${players.current.trackTitle}\n${players.current.trackArtists.join(', ')}` : null;
        this._bars.actor.visible = !!song;
        this._bars.run(!!song);
        this.setCover(song ? players : null);
        if (song && song !== this._song) {
            const [title, artist] = song.split('\n');
            this._title.text = artist && artist !== 'Unknown artist' ? `${title} · ${artist}` : title;
            this._title.visible = !!title;
            this._timers.after('title', 4000, () => {
                this._title.hide();
                this._fit();
            });
        } else if (!song) {
            this._timers.stop('title');
            this._title.hide();
        }
        this._song = song;
        this._fit();
    }

    setCover(players) {
        const show = !!players?.cover && players.playing;
        this._cover.content = show ? picture(players.cover) : null;
        this._cover.visible = show;
        if (players)
            this._bars.setColor(players.color);
        this._fit();
    }

    // ---- the timer's time left (or the stopwatch) ----
    setTimer(timer, skew = 0) {
        this._timers.stop('count');
        this._left.visible = !!timer;
        if (timer) {
            const show = () => {
                const passed = Date.now() / 1000 - skew - timer.start;
                this._left.text = clock(timer.kind === 'countdown' ? Math.ceil(timer.total - passed) : passed);
                if (this._left.text.length !== this._leftLength) {
                    this._leftLength = this._left.text.length;
                    this._fit();
                }
            };
            this._leftLength = 0;
            show();
            this._timers.every('count', 1000, show);
        }
        this._fit();
    }

    // ---- memory is nearly full ----
    setWarning(full, app, bytes) {
        this._warnIcon.visible = full;
        this._warnText.visible = full;
        this._timers.stop('warning');
        if (full) {
            this._warnText.text = app ? `Memory is nearly full · ${app} uses ${size(bytes)}` : 'Memory is nearly full';
            this._timers.after('warning', 10000, () => {
                this._warnText.hide();  // the amber sign stays until there is room again
                this._fit();
            });
        }
        this._fit();
    }

    // ---- a popup: volume, brightness, charger ----
    flash({gicon, level = null, max = 1, text = null, ms = 1500}) {
        this._flashIcon.gicon = gicon;
        this._flashLevel.actor.visible = level !== null;
        if (level !== null) {
            this._flashLevel.color(level > 1 ? AMBER : WHITE);  // louder than 100%
            this._flashLevel.set(level / Math.max(1, max || 1), !!this._flashing);
        }
        this._flashText.text = text ?? `${Math.round(level * 100)}%`;
        if (!this._flashing) {
            this._flashing = true;
            this._live.ease({opacity: 0, ...FADE});
            this._flash.show();
            this._flash.ease({opacity: 255, ...FADE});
        }
        this._fit();
        this._timers.after('flash', ms, () => {
            this._flashing = false;
            this._flash.ease({opacity: 0, ...FADE, onComplete: () => this._flash.hide()});
            this._live.ease({opacity: 255, ...FADE});
            this._fit();
        });
    }

    setOpen(open) {
        if (open)
            this.actor.add_style_pseudo_class('checked');
        else
            this.actor.remove_style_pseudo_class('checked');
    }

    destroy() {
        this._timers.clear();
        this._clockBinding?.unbind();
        this.actor.destroy();
        this._menuButton.remove_style_class_name('island-host');
        this._clockDisplay.show();
    }
}
