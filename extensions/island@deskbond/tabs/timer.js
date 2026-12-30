// A countdown and a stopwatch. The service keeps the time, so a screen lock doesn't stop them.
import Clutter from 'gi://Clutter';
import St from 'gi://St';

import {Meter, Timers, box, button, clock, column, label} from '../ui.js';
import {length} from '../when.js';

export class TimerTab {
    constructor(panel) {
        this._panel = panel;
        this._timers = new Timers();
        const center = {x_align: Clutter.ActorAlign.CENTER};
        this._time = label('island-big-time', '0:00', center);
        this._meter = new Meter(360, panel.accent);
        this._meter.actor.x_align = Clutter.ActorAlign.CENTER;
        this._about = label('island-dim', '', center);
        this._stop = button('Stop', () => this._ask({kind: null}), {icon_name: 'media-playback-stop-symbolic', ...center});
        const minutes = n => button(`${n} min`, () => this._ask({kind: 'countdown', seconds: n * 60}));
        this._entry = new St.Entry({style_class: 'island-entry', hint_text: '12 min, 1:30, 1h 20m', can_focus: true, width: 190});
        panel.typesIn(this._entry);
        this._entry.clutter_text.connect('activate', () => {
            const seconds = length(this._entry.text);
            if (seconds < 1 || seconds > 24 * 3600) {
                this._about.text = 'Try 12, 1:30 or 1h 20m (24 hours at most)';
                return;
            }
            this._entry.text = '';
            panel.endTyping();
            this._ask({kind: 'countdown', seconds});
        });
        this._choices = box('island-choices', [minutes(5), minutes(10), minutes(25), this._entry,
            button('Stopwatch', () => this._ask({kind: 'stopwatch'}), {icon_name: 'stopwatch-symbolic'})], center);
        this.actor = column('island-tab-body island-timer', [this._time, this._meter.actor, this._about, this._stop, this._choices],
            {y_align: Clutter.ActorAlign.CENTER});
    }

    get idle() {
        return !this._entry.text;
    }

    _ask(what) {
        if (!this._panel.island.hub.send({do: 'timer', ...what}))
            this.lost();
    }

    recolor(accent) {
        this._meter.color(accent);
    }

    shown() {
        this._entry.text = '';
        this._show();
    }

    hidden() {
        this._timers.clear();
    }

    onTimer() {
        if (this._panel.open && this._panel.tab === 'timer')
            this._show();
    }

    lost() {
        this._about.text = 'The Deskbond service isn’t running. Timers come back with it.';
    }

    _show() {
        const {timer, skew, hub} = this._panel.island;
        this._stop.visible = !!timer;
        this._choices.visible = !timer;
        this._meter.actor.visible = timer?.kind === 'countdown';
        this._timers.stop('tick');
        if (!timer) {
            this._time.text = '0:00';
            this._about.text = 'Pick a length, or type your own';
            if (!hub.connected)
                this.lost();
            return;
        }
        const tick = () => {
            const passed = Date.now() / 1000 - skew - timer.start;
            this._time.text = clock(timer.kind === 'countdown' ? Math.ceil(timer.total - passed) : passed);
            this._meter.set(1 - passed / timer.total);
        };
        this._about.text = timer.kind === 'countdown' ? `of ${clock(timer.total)}` : 'Stopwatch';
        tick();
        this._timers.every('tick', 500, tick);
    }

    destroy() {
        this._timers.clear();
        this.actor.destroy();
    }
}
