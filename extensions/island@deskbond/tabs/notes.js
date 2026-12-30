// A scratch pad that saves itself through the service.
import Clutter from 'gi://Clutter';
import Pango from 'gi://Pango';
import St from 'gi://St';

import {Timers, column, label} from '../ui.js';

const MAX = 200000;  // characters, as in the service

export class NotesTab {
    constructor(panel) {
        this._panel = panel;
        this._timers = new Timers();
        this._entry = new St.Entry({style_class: 'island-notes-text', hint_text: 'Write anything. It saves itself.', can_focus: true,
            x_expand: true});
        const text = this._text = this._entry.clutter_text;
        text.set({editable: false, single_line_mode: false, activatable: false, line_wrap: true, line_wrap_mode: Pango.WrapMode.WORD_CHAR,
            ellipsize: Pango.EllipsizeMode.NONE, y_align: Clutter.ActorAlign.START, max_length: MAX});
        // An entry centres its text, so it stays as tall as its text at the top of a page that takes clicks too.
        const page = column('island-notes', [this._entry], {reactive: true, x_expand: true, y_expand: true});
        panel.typesIn(this._entry, page);
        text.connect('text-changed', () => {
            // An entry asks for one line at least; the page has to grow with the text to scroll.
            this._entry.min_height = text.get_preferred_height(text.width || 600)[1];
            if (this._loading || !this._ready)
                return;
            this._dirty = true;
            this._state.text = 'Saving…';
            this._timers.after('save', 600, () => this._save());
        });
        text.connect('cursor-changed', () => this._timers.after('scroll', 0, () => this._keepCursorInView()));
        this._scroll = new St.ScrollView({style_class: 'island-scroll', x_expand: true, y_expand: true, overlay_scrollbars: true,
            hscrollbar_policy: St.PolicyType.NEVER, child: page});
        this._state = label('island-dim', '', {x_align: Clutter.ActorAlign.END});
        this.actor = column('island-tab-body', [this._scroll, this._state]);
    }

    get idle() {
        return false;  // while typing, the panel waits for Esc or a click elsewhere
    }

    shown() {
        if (!this._panel.island.hub.connected)
            this.lost();
    }

    onMessage(message) {
        if (message.t === 'notes' && !this._dirty) {
            this._ready = true;
            if (this._text.text !== message.text) {
                this._loading = true;
                this._text.text = message.text;
                this._loading = false;
            }
            this._text.editable = true;
            this._state.text = '';
        } else if (message.t === 'notes') {
            this._save();  // typed while the service was away
        } else if (message.t === 'notes-saved') {
            this._state.text = message.ok ? 'Saved' : `Couldn’t save: ${message.why}`;
        }
    }

    lost() {
        this._state.text = this._dirty ? 'Not saved yet: the Deskbond service isn’t running' : 'The Deskbond service isn’t running';
    }

    _save() {
        this._timers.stop('save');
        if (!this._dirty)
            return;
        if (this._panel.island.hub.send({do: 'notes', text: this._text.text}))
            this._dirty = false;
        else
            this.lost();
    }

    _keepCursorInView() {
        const [found, , y, height] = this._text.position_to_coords(this._text.cursor_position);
        if (!found)
            return;
        const bar = this._scroll.vadjustment;
        if (y < bar.value)
            bar.value = y;
        else if (y + height + 16 > bar.value + bar.page_size)
            bar.value = y + height + 16 - bar.page_size;
    }

    hidden() {
        this._save();
    }

    destroy() {
        this._save();
        this._timers.clear();
        this.actor.destroy();
    }
}
