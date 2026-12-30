// Is the other laptop there, what is being copied, and one-click buttons for it.
import Clutter from 'gi://Clutter';
import Pango from 'gi://Pango';
import St from 'gi://St';

import {Meter, box, button, column, icon, label, size} from '../ui.js';

const GOOD = 'rgb(94, 214, 138)', BAD = 'rgb(255, 120, 110)';

const MACHINES = ['here', 'peer'];

export class LaptopsTab {
    constructor(panel) {
        this._panel = panel;
        const hub = panel.island.hub;
        this._lights = ['Keyboard and mouse', 'Copy and paste', 'Captions link'].map((name, i) => {
            const dot = new St.Widget({style_class: 'island-dot', width: 10, height: 10, y_align: Clutter.ActorAlign.CENTER});
            const state = label('island-dim', '');
            const card = box('island-card', [icon(['input-keyboard-symbolic', 'edit-copy-symbolic', 'media-view-subtitles-symbolic'][i], 18),
                column('', [label('', name), box('island-light', [dot, state])], {x_expand: true, y_align: Clutter.ActorAlign.CENTER})], {width: 214});
            return {dot, state, card};
        });
        this._copyName = label('', '', {x_expand: true});
        this._copyName.clutter_text.ellipsize = Pango.EllipsizeMode.MIDDLE;
        this._copyState = label('island-dim');
        this._meter = new Meter(640, panel.accent);
        this._copy = column('island-card island-copy', [box('', [this._copyName, this._copyState]), this._meter.actor]);
        this._screen = button('Screen', () => {
            hub.send({do: 'peer-screen'});
            panel.close(true);
        }, {icon_name: 'video-display-symbolic', width: 328});
        this._captions = MACHINES.map(machine => button('Captions',
            () => hub.send({do: 'captions', machine}), {icon_name: 'media-view-subtitles-symbolic', width: 328}));
        this._unstick = button('Unstick keys', () => hub.send({do: 'unstick'}), {icon_name: 'input-keyboard-symbolic', width: 328});
        this._note = label('island-dim', '', {x_align: Clutter.ActorAlign.CENTER});
        this._note.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        this.actor = column('island-tab-body island-laptops', [box('island-row', this._lights.map(l => l.card)), this._copy,
            box('island-row', [this._screen, this._unstick]), box('island-row', this._captions), this._note]);
    }

    shown() {
        this._copy.hide();
        if (!this._panel.island.hub.connected)
            this.lost();
    }

    hidden() {
    }

    lost() {
        this._lights.forEach((_l, i) => this._light(i, null, 'Unknown'));
        this._copy.hide();
        this._note.text = 'The Deskbond service isn’t running';
    }

    _light(i, good, text) {
        this._lights[i].dot.style = `background-color: ${good === null ? 'rgb(130, 130, 140)' : good ? GOOD : BAD}; border-radius: 99px;`;
        this._lights[i].state.text = text;
    }

    onMessage(m) {
        if (m.t !== 'laptops')
            return;
        this._light(0, m.deskflow, m.deskflow ? 'Connected' : 'Not connected');
        this._light(1, m.sync === 'on', {on: 'Connected', off: 'Not connected', stopped: 'Not running'}[m.sync]);
        this._light(2, m.link, m.link ? 'Connected' : 'Not connected');
        this._screen.child.last_child.text = this._screen.accessible_name = `${m.names.peer} Screen`;
        this._captions.forEach((b, i) => {
            b.child.last_child.text = `Captions: ${m.names[MACHINES[i]]}`;
            const on = m.captions[MACHINES[i]];
            if (on)
                b.add_style_pseudo_class('checked');
            else
                b.remove_style_pseudo_class('checked');
            b.accessible_name = `Captions on ${m.names[MACHINES[i]]}: ${on ? 'on' : 'off'}`;
        });
        this._screen.reactive = m.screen;
        this._screen.opacity = m.screen ? 255 : 90;
        this._copy.visible = !!m.copy;
        if (m.copy) {
            const c = m.copy, more = c.count - 1;
            const to = `to ${c.sender === 'peer' ? m.names.peer : m.names.here}`;
            this._copyName.text = `${c.names?.[0] ?? 'Files'}${more > 0 ? ` and ${more} more` : ''} ${to}`;
            const share = c.total ? c.done / c.total : 0;
            this._copyState.text = {
                running: c.total ? `${Math.round(share * 100)}% · ${size(c.rate)}/s` : size(c.done),
                done: 'Done', cancelled: 'Cancelled', failed: `Failed: ${c.error ?? 'unknown reason'}`}[c.state] ?? '';
            this._meter.color(c.state === 'failed' ? BAD : c.state === 'done' ? GOOD : this._panel.accent);
            this._meter.set(c.state === 'done' ? 1 : share);
        }
        const notes = MACHINES.filter(key => m.captions[key] && m.captions_text[key] !== 'On')
            .map(key => `Captions on ${m.names[key]}: ${m.captions_text[key]}`);
        this._note.text = notes[0] ?? (m.unstick ? `Unstick keys: ${m.unstick.text}` : '');
    }

    destroy() {
        this.actor.destroy();
    }
}
