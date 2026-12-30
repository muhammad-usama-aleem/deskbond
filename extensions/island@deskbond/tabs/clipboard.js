// The last copies. A click pastes one into the window you were in.
import Clutter from 'gi://Clutter';
import GdkPixbuf from 'gi://GdkPixbuf';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';
import St from 'gi://St';

import {box, button, column, icon, label, picture} from '../ui.js';

function ago(when) {
    const s = Date.now() / 1000 - when;
    if (s < 60)
        return 'just now';
    if (s < 3600)
        return `${Math.floor(s / 60)} min ago`;
    return s < 86400 ? `${Math.floor(s / 3600)} h ago` : `${Math.floor(s / 86400)} d ago`;
}

export class ClipboardTab {
    constructor(panel) {
        this._panel = panel;
        this._list = column('island-clips', [], {x_expand: true});
        this._scroll = new St.ScrollView({style_class: 'island-scroll', x_expand: true, y_expand: true, overlay_scrollbars: true,
            hscrollbar_policy: St.PolicyType.NEVER, child: this._list});
        this._message = label('', '', {x_align: Clutter.ActorAlign.CENTER});
        this._switch = button('Switch on', () => panel.island.hub.send({do: 'clip-on'}), {x_align: Clutter.ActorAlign.CENTER});
        this._empty = column('island-empty', [icon('edit-paste-symbolic', 48, {x_align: Clutter.ActorAlign.CENTER}), this._message, this._switch],
            {x_expand: true, y_expand: true, x_align: Clutter.ActorAlign.CENTER, y_align: Clutter.ActorAlign.CENTER});
        this.actor = column('island-tab-body', [this._scroll, this._empty]);
        this._say('', false);
    }

    _say(text, canSwitch) {
        this._message.text = text;
        this._switch.visible = canSwitch;
        this._empty.visible = !!text;
        this._scroll.visible = !text;
    }

    shown() {
        if (!this._panel.island.hub.connected)
            this.lost();
    }

    hidden() {
        this._list.destroy_all_children();  // what was copied isn't kept in here
    }

    lost() {
        this._list.destroy_all_children();
        this._say('The Deskbond service isn’t running', false);
    }

    onMessage(m) {
        if (m.t !== 'clipboard' || !this._panel.open || this._panel.tab !== 'clipboard')
            return;
        this._list.destroy_all_children();
        if (!m.on) {
            this._say('Clipboard history is off. It keeps your last copies in memory, never on disk.', true);
            return;
        }
        this._say(m.items.length ? '' : 'Nothing copied yet', false);
        m.items.forEach(item => this._list.add_child(this._row(item)));
    }

    _row(item) {
        const hub = this._panel.island.hub;
        let what;
        if (item.kind === 'text') {
            what = label('', item.text, {x_expand: true});
            what.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        } else {
            what = box('island-clip-picture', [], {x_expand: true});
            try {
                const loader = GdkPixbuf.PixbufLoader.new_with_type('png');
                loader.write(GLib.base64_decode(item.png));
                loader.close();
                what.add_child(new St.Widget({width: item.w, height: item.h, content: picture(loader.get_pixbuf())}));
            } catch (e) {
                what.add_child(icon('image-x-generic-symbolic', 24));
            }
            what.add_child(label('island-dim', item.size ? `Picture, ${item.size[0]} × ${item.size[1]}` : 'Picture'));
        }
        const row = new St.Button({style_class: 'island-clip', can_focus: true, x_expand: true,
            accessible_name: item.kind === 'text' ? `Paste ${item.text.slice(0, 80)}` : 'Paste the picture',
            child: box('', [what, label('island-dim', ago(item.when))], {x_expand: true})});
        row.connect('clicked', () => {
            hub.send({do: 'clip', id: item.id});
            this._panel.close(true);
        });
        const remove = new St.Button({style_class: 'island-mini', can_focus: true, accessible_name: 'Forget this copy',
            child: icon('window-close-symbolic', 13), y_align: Clutter.ActorAlign.CENTER});
        remove.connect('clicked', () => hub.send({do: 'clip-remove', id: item.id}));
        return box('island-clip-row', [row, remove], {x_expand: true});
    }

    destroy() {
        this.actor.destroy();
    }
}
