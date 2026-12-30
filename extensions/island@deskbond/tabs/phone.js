// The phone (paired in GSConnect): its battery, ring it, send it the clipboard or files, mirror its screen.
// Files are dropped on the area below the buttons: a window of the service's lies over it, since GNOME Shell
// never takes a drop itself.
import Clutter from 'gi://Clutter';
import Pango from 'gi://Pango';
import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {Timers, box, button, column, icon, label} from '../ui.js';

const GOOD = 'rgb(94, 214, 138)', AWAY = 'rgb(130, 130, 140)';
const WHY = {
    'no-gsconnect': 'GSConnect isn’t running. Switch it on in GNOME’s Extensions, then pair the phone there.',
    'no-phone': 'No phone is paired in GSConnect yet.',
    'away': 'is out of reach: is it on the same Wi-Fi, with KDE Connect open?',
};

export class PhoneTab {
    constructor(panel) {
        this._panel = panel;
        this._timers = new Timers();
        const hub = panel.island.hub;
        this._dot = new St.Widget({style_class: 'island-dot', width: 10, height: 10, y_align: Clutter.ActorAlign.CENTER});
        this._name = label('island-phone-name', 'Phone');
        this._battery = label('island-dim', '', {y_align: Clutter.ActorAlign.CENTER});
        this._batteryIcon = icon('battery-symbolic', 16, {y_align: Clutter.ActorAlign.CENTER});
        const head = box('island-row island-phone-head', [icon('phone-symbolic', 28), column('', [this._name,
            box('island-light', [this._dot, this._state = label('island-dim', '')])], {x_expand: true, y_align: Clutter.ActorAlign.CENTER}),
            this._batteryIcon, this._battery]);
        const send = (action, close = false) => () => {
            hub.send({do: 'phone', action});
            if (close)
                panel.close(true);
        };
        this._buttons = [
            button('Ring it', send('ring'), {icon_name: 'audio-volume-high-symbolic', width: 212}),
            button('Send clipboard', send('clipboard'), {icon_name: 'edit-paste-symbolic', width: 212}),
            button('Mirror screen', send('mirror', true), {icon_name: 'video-display-symbolic', width: 212}),
        ];
        // The drop window (the service's) covers this exactly; what it says is its own.
        this._drop = new St.Widget({style_class: 'island-phone-drop', x_expand: true, height: 120});
        this._note = label('island-dim', '', {x_align: Clutter.ActorAlign.CENTER});
        this._note.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        // The island's body lets the pointer through on this tab (so files reach the drop window): these take it.
        this._live = [head, box('island-row', this._buttons), this._note];
        this.actor = column('island-tab-body island-phone', [this._live[0], this._live[1], this._drop, this._note]);
        this._tracked = false;
    }

    _trackLive(on) {
        if (on === this._tracked)
            return;
        this._tracked = on;
        for (const a of this._live) {
            if (on)
                Main.layoutManager.trackChrome(a, {affectsInputRegion: true});
            else
                Main.layoutManager.untrackChrome(a);
        }
    }

    // Where the drop window goes, once this is laid out.
    shown() {
        this._trackLive(true);
        if (!this._panel.island.hub.connected)
            this.lost();
        this._timers.after('rect', 120, () => {
            const [x, y] = this._drop.get_transformed_position();
            const [w, h] = this._drop.get_transformed_size();
            if (w > 50 && h > 50)
                this._panel.island.hub.send({do: 'tab', tab: 'phone', rect: [x, y, w, h].map(Math.round)});
        });
    }

    hidden() {
        this._timers.stop('rect');
        this._trackLive(false);
    }

    lost() {
        this._show({name: '', connected: false, battery: null, charging: false, problem: 'no-service'});
    }

    _show(m) {
        this._name.text = m.name || 'Phone';
        this._dot.style = `background-color: ${m.connected ? GOOD : AWAY}; border-radius: 99px;`;
        this._state.text = m.connected ? 'Connected' : m.problem === 'no-service' ? 'The Deskbond service isn’t running' : 'Not connected';
        const level = m.battery;
        this._battery.text = level === null || level === undefined ? '' : `${level}%${m.charging ? ' · charging' : ''}`;
        this._batteryIcon.visible = this._battery.text !== '';
        this._batteryIcon.icon_name = level === null || level === undefined ? 'battery-missing-symbolic'
            : `battery-level-${Math.min(100, Math.round(level / 10) * 10)}${m.charging ? '-charging' : ''}-symbolic`;
        for (const b of this._buttons) {
            b.reactive = m.connected;
            b.opacity = m.connected ? 255 : 90;
        }
        if (!this._timers.has('said'))
            this._note.text = m.connected ? '' : m.problem === 'away' ? `${m.name} ${WHY.away}` : WHY[m.problem] ?? '';
    }

    onMessage(m) {
        if (m.t === 'phone') {
            this._last = m;
            this._show(m);
        } else if (m.t === 'phone-said') {
            this._note.text = m.text;
            this._timers.after('said', 4000, () => this._last && this._show(this._last));  // then what is true now
        }
    }

    destroy() {
        this._timers.clear();
        this._trackLive(false);
        this.actor.destroy();
    }
}
