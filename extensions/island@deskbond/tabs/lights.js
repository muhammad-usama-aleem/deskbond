// The keyboard lights: a small keyboard that shows what the real one shows, colours, effects and levels.
import Clutter from 'gi://Clutter';
import St from 'gi://St';
import {Slider} from 'resource:///org/gnome/shell/ui/slider.js';

import {Timers, box, button, column, icon, label} from '../ui.js';

// In the firmware's order, with where each sits on the drawn keyboard: [name, x, y, width, height].
const ZONES = [['Right', 452, 0, 216, 92], ['Centre', 226, 0, 220, 92], ['Left', 0, 0, 220, 92], ['WASD', 62, 24, 92, 44]];
const COLORS = ['ff0000', 'ff4000', 'ff8020', 'ffc000', 'c0ff00', '20ff20', '00ff90', '00ffe0', '00b0ff', '2060ff', '6030ff', 'b030ff',
    'ff30e0', 'ff3080', 'ffffff', '000000'];
const EFFECTS = [['steady', 'Steady'], ['breathing', 'Breathing'], ['wave', 'Wave'], ['rainbow', 'Rainbow'], ['candle', 'Candle'],
    ['aurora', 'Aurora'], ['screen', 'Screen']];
const OWN = ['steady', 'breathing', 'wave', 'candle', 'pulse', 'spectrum'];  // effects that use the user's colours (screen: the screen's)
const MUSIC = {pulse: 'Pulse', spectrum: 'Spectrum'};  // picked in the Keyboard Lights window (no room for their chips here)

export class LightsTab {
    constructor(panel) {
        this._panel = panel;
        this._timers = new Timers();
        this._picked = new Set([0, 1, 2, 3]);
        this._colors = ['000000', '000000', '000000', '000000'];

        const board = new St.Widget({width: 668, height: 92, layout_manager: new Clutter.FixedLayout()});
        this._zones = ZONES.map(([name, x, y, width, height], i) => {
            const zone = new St.Button({style_class: 'island-zone', can_focus: true, accessible_name: `${name} keys`, x, y, width, height,
                child: label('island-zone-name', name)});
            zone.connect('clicked', () => this._pick(i));
            return zone;
        });
        this._zones.forEach(z => board.add_child(z));  // WASD last, so it lies on the left zone

        this._swatches = box('island-swatches', COLORS.map(color => {
            const b = new St.Button({style_class: 'island-swatch', can_focus: true, accessible_name: color === '000000' ? 'Dark' : `Colour ${color}`,
                style: `background-color: #${color};`, width: 32, height: 32});
            b.connect('clicked', () => this._paint(color));
            return b;
        }));
        this._code = new St.Entry({style_class: 'island-entry island-code', hint_text: '#ff8800', can_focus: true, width: 82});
        this._code.clutter_text.connect('activate', () => {
            const m = this._code.text.trim().match(/^#?([0-9a-f]{6})$/i);
            if (m) {
                this._paint(m[1].toLowerCase());
                this._code.text = '';
            } else {
                this._say('A colour is six digits or letters a–f, like #ff8800');
            }
        });
        panel.typesIn(this._code);
        this._swatches.add_child(this._code);

        this._effects = new Map(EFFECTS.map(([name, text]) => [name, button(text, () => this._send({effect: name}), {style_class: 'island-chip'})]));
        const slider = (name, low, high) => {
            const s = new Slider(0);
            s.accessible_name = name;
            s.connect('notify::value', () => {
                if (!this._setting)
                    this._timers.after(name, 60, () => this._send({[name.toLowerCase()]: Math.round(low + s.value * (high - low))}));
            });
            s.show_ = value => {
                this._setting = true;
                s.value = (value - low) / (high - low);
                this._setting = false;
            };
            return s;
        };
        this._brightness = slider('Brightness', 5, 100);
        this._speed = slider('Speed', 1, 10);
        this._note = label('island-dim', '', {x_align: Clutter.ActorAlign.CENTER});
        // Saved looks, per-app looks and screen sync are in the Keyboard Lights window.
        const more = this._more = button('', () => {
            panel.island.hub.send({do: 'open-lights'});
            panel.close();
        }, {icon_name: 'view-more-horizontal-symbolic', style_class: 'island-mini', accessible_name: 'Open the Keyboard Lights window'});
        this._controls = column('island-lights', [board, this._swatches, box('island-chips', [...this._effects.values()]),
            box('island-row', [label('', 'Brightness'), this._brightness, label('', 'Speed'), this._speed, more]), this._note]);

        this._message = label('', '', {x_align: Clutter.ActorAlign.CENTER});
        this._switch = button('Switch on', () => panel.island.hub.send({do: 'lights', on: true}), {x_align: Clutter.ActorAlign.CENTER});
        this._empty = column('island-empty', [icon('keyboard-brightness-symbolic', 48, {x_align: Clutter.ActorAlign.CENTER}), this._message, this._switch],
            {x_expand: true, y_expand: true, x_align: Clutter.ActorAlign.CENTER, y_align: Clutter.ActorAlign.CENTER});
        this.actor = column('island-tab-body', [this._controls, this._empty]);
        this._stop('', false);
        this._showPicked();
    }

    get idle() {
        return !this._code.text;
    }

    // One zone; clicking it again goes back to all four.
    _pick(i) {
        const alone = this._picked.size === 1 && this._picked.has(i);
        this._picked = new Set(alone ? [0, 1, 2, 3] : [i]);
        this._showPicked();
    }

    _showPicked() {
        this._zones.forEach((zone, i) => {
            if (this._picked.size === 1 && this._picked.has(i))
                zone.add_style_pseudo_class('checked');
            else
                zone.remove_style_pseudo_class('checked');
        });
    }

    _paint(color) {
        const next = {colors: this._colors.map((old, i) => this._picked.has(i) ? color : old)};
        if (!OWN.includes(this._effect))
            next.effect = 'steady';  // rainbow and aurora have colours of their own
        this._send(next);
    }

    _send(change) {
        if (!this._panel.island.hub.send({do: 'lights', ...change}))
            this.lost();
    }

    _say(text) {
        this._note.text = text;
        this._timers.after('said', 4000, () => {});
    }

    _stop(text, canSwitch) {
        this._message.text = text;
        this._switch.visible = canSwitch;
        this._empty.visible = !!text;
        this._controls.visible = !text;
    }

    shown() {
        if (!this._panel.island.hub.connected)
            this.lost();
    }

    hidden() {
        this._code.text = '';
        this._timers.stop('said');
    }

    lost() {
        this._stop('The Deskbond service isn’t running', false);
    }

    onMessage(m) {
        if (m.t !== 'lights')
            return;
        if (!m.on) {
            this._stop('The keyboard lights are off', true);
            return;
        }
        if (m.problem) {
            this._stop({missing: 'The driver for the keyboard lights isn’t loaded',
                denied: 'The driver is there, but you aren’t allowed to use it'}[m.problem] ?? m.problem, false);
            return;
        }
        this._stop('', false);
        this._colors = m.colors;
        this._effect = m.effect;
        for (const [name, chip] of this._effects) {
            if (name === m.effect)
                chip.add_style_pseudo_class('checked');
            else
                chip.remove_style_pseudo_class('checked');
        }
        if (m.live) {
            m.live.forEach((color, i) => {
                if (this._zones[i]._color === color)
                    return;
                this._zones[i]._color = color;
                const bright = parseInt(color.slice(0, 2), 16) * 0.3 + parseInt(color.slice(2, 4), 16) * 0.59 + parseInt(color.slice(4), 16) * 0.11;
                this._zones[i].style = `background-color: #${color}; color: ${bright > 140 ? '#131316' : '#f4f4f7'};`;
            });
        }
        if (!this._timers.has('Brightness') && !this._brightness._dragging)
            this._brightness.show_(m.brightness);
        if (!this._timers.has('Speed') && !this._speed._dragging)
            this._speed.show_(m.speed);
        const paced = !['steady', 'screen', 'pulse', 'spectrum'].includes(m.effect);
        this._speed.reactive = paced;
        this._speed.opacity = paced ? 255 : 90;
        this._note.style = m.lit ? '' : 'color: rgb(255, 184, 77);';
        if (!this._timers.has('said')) {
            this._note.text = !m.lit ? 'The keyboard’s light is off. Press its light key (Fn+F4) to switch it on.' : {song: 'Showing the song’s colour now. Yours come back when it stops.', memory: 'Amber, because memory is nearly full.',
                timer: 'A timer just ended.', app: 'Showing the look saved for the app in front.'}[m.why] ??
                (MUSIC[m.effect] ? `${MUSIC[m.effect]}: dancing to the music (picked in Keyboard Lights).` : null) ?? (this._picked.size === 1 ? 'Click the same keys again to colour the whole keyboard'
                : 'Pick a colour for the whole keyboard, or click some keys first');
        }
    }

    destroy() {
        this._timers.clear();
        this.actor.destroy();
    }
}
