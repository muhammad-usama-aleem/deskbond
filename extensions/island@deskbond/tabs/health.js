// How the laptop is doing, read every two seconds while this is open.
import Clutter from 'gi://Clutter';
import Pango from 'gi://Pango';

import {Meter, box, column, label, size} from '../ui.js';

const BAD = 'rgb(255, 120, 110)', WARM = 'rgb(255, 184, 77)';

export class HealthTab {
    constructor(panel) {
        this._panel = panel;
        const card = (name, width = 300) => {
            const value = label('island-value', '…', {x_align: Clutter.ActorAlign.END, x_expand: true});
            const detail = label('island-dim', '', {x_align: Clutter.ActorAlign.START});
            const meter = new Meter(width, panel.accent);
            return {value, detail, meter, actor: column('island-card', [box('', [label('', name), value]), meter.actor, detail])};
        };
        this._memory = card('Memory');
        this._processor = card('Processor');
        this._graphics = card('Graphics card');
        this._battery = card('Battery');
        this._apps = column('island-apps', [label('island-heading', 'Using the most memory')], {x_expand: true});
        this._rows = [0, 1, 2, 3, 4].map(() => {
            const name = label('', '', {x_expand: true});
            name.clutter_text.ellipsize = Pango.EllipsizeMode.END;
            const value = label('island-dim');
            const meter = new Meter(300, panel.accent, 4);
            const actor = column('island-app', [box('', [name, value]), meter.actor]);
            this._apps.add_child(actor);
            return {name, value, meter, actor};
        });
        this.actor = box('island-tab-body island-health', [
            column('island-cards', [this._memory, this._processor, this._graphics, this._battery].map(c => c.actor)), this._apps]);
    }

    recolor(accent) {
        this._rows.forEach(row => row.meter.color(accent));  // the cards take it with the next reading
    }

    shown() {
        if (!this._panel.island.hub.connected)
            this.lost();
    }

    hidden() {
    }

    lost() {
        this._fill(this._memory, 0, '', 'The Deskbond service isn’t running');
        [this._processor, this._graphics, this._battery].forEach(c => this._fill(c, 0, '–', ''));
        this._rows.forEach(r => r.actor.hide());
    }

    _fill(c, share, value, detail, color = this._panel.accent) {
        c.value.text = value;
        c.detail.text = detail;
        c.detail.visible = !!detail;
        c.meter.color(color);
        c.meter.set(share);
    }

    onMessage(m) {
        if (m.t !== 'health')
            return;
        const heat = t => t >= 90 ? BAD : t >= 80 ? WARM : undefined;
        const used = m.total - m.free, share = m.total ? used / m.total : 0;
        this._fill(this._memory, share, `${size(used)} of ${size(m.total)}`,
            `${size(m.free)} free${m.swap > 100 * 1024 * 1024 ? ` · ${size(m.swap)} swapped out` : ''}`, share > 0.92 ? BAD : share > 0.82 ? WARM : undefined);
        const fans = m.fans.filter(f => f > 0);
        this._fill(this._processor, (m.cpu ?? 0) / 100, m.cpu === null ? '…' : `${Math.round(m.cpu)}%`,
            [m.temp !== null ? `${Math.round(m.temp)} °C` : '', m.fans.length ? fans.length ? `fans ${fans.join(' and ')} rpm` : 'fans off' : '']
                .filter(Boolean).join(' · '), heat(m.temp));
        const g = m.gpu;
        if (!g)
            this._fill(this._graphics, 0, '–', 'No reading');
        else if (g.asleep)
            this._fill(this._graphics, 0, 'Asleep', 'Saving power');
        else
            this._fill(this._graphics, g.use / 100, `${Math.round(g.use)}%`, `${Math.round(g.temp)} °C · ${size(g.used)} of ${size(g.total)}`, heat(g.temp));
        const b = m.battery;
        if (b) {
            const state = {Charging: 'Charging', Discharging: 'On battery', Full: 'Charged', 'Not charging': 'Plugged in'}[b.state] ?? b.state;
            this._fill(this._battery, b.percent / 100, `${b.percent}%`, b.watts && b.state !== 'Full' ? `${state} · ${b.watts} W` : state,
                b.percent <= 15 && b.state === 'Discharging' ? BAD : undefined);
        } else {
            this._fill(this._battery, 0, '–', 'No battery found');
        }
        const most = m.apps[0]?.[1] ?? 1;
        this._rows.forEach((row, i) => {
            const app = m.apps[i];
            row.actor.visible = !!app;
            if (app) {
                row.name.text = app[0];
                row.value.text = size(app[1]);
                row.meter.set(app[1] / most);
            }
        });
    }

    destroy() {
        this.actor.destroy();
    }
}
