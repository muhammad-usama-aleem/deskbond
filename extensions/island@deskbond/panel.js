// The open island: a strip of tabs and the body of the one that is open. It opens while the pointer
// rests on the pill and closes when the pointer leaves, on Esc, or on a click elsewhere while typing.
import Clutter from 'gi://Clutter';
import GObject from 'gi://GObject';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import St from 'gi://St';
import * as DND from 'resource:///org/gnome/shell/ui/dnd.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {Timers, accentOf, box, button, column, icon, label} from './ui.js';
import {CalendarTab} from './tabs/calendar.js';
import {ClipboardTab} from './tabs/clipboard.js';
import {HealthTab} from './tabs/health.js';
import {LightsTab} from './tabs/lights.js';
import {LaptopsTab} from './tabs/laptops.js';
import {MusicTab} from './tabs/music.js';
import {NotesTab} from './tabs/notes.js';
import {PhoneTab} from './tabs/phone.js';
import {ShelfTab} from './tabs/shelf.js';
import {TimerTab} from './tabs/timer.js';

export const WIDTH = 720, STRIP = 60, BODY = 336;
const OPEN_AFTER = 200;  // ms the pointer rests on the pill
const CLOSE_AFTER = 350;  // ms the pointer is away
const SHIELD = 400;  // ms a closed panel still swallows clicks, so a double click doesn't hit what is behind it
const SPRING = 500;  // ms files are held over a tab before it opens
const BUTTONS = Clutter.ModifierType.BUTTON1_MASK | Clutter.ModifierType.BUTTON2_MASK | Clutter.ModifierType.BUTTON3_MASK;

export const TABS = [
    ['calendar', 'Calendar', 'x-office-calendar-symbolic', CalendarTab],
    ['music', 'Music', 'emblem-music-symbolic', MusicTab],
    ['laptops', 'Laptops', 'laptop-symbolic', LaptopsTab],
    ['shelf', 'Shelf', 'folder-symbolic', ShelfTab],
    ['timer', 'Timer', 'alarm-symbolic', TimerTab],
    ['health', 'Health', 'heart-filled-symbolic', HealthTab],
    ['clipboard', 'Clipboard', 'edit-paste-symbolic', ClipboardTab],
    ['notes', 'Notes', 'notes-app-symbolic', NotesTab],
    ['lights', 'Lights', 'keyboard-brightness-symbolic', LightsTab],
    ['phone', 'Phone', 'phone-symbolic', PhoneTab],
];

export class Panel {
    // island: {pill, hub, players, tabOn(name), lastTab}
    constructor(island) {
        this.island = island;
        this.open = false;
        this.tab = null;
        this._tabs = new Map();  // made when first opened
        this._buttons = new Map();
        this._timers = new Timers();

        this.actor = new St.Widget({name: 'island-panel', width: WIDTH, height: STRIP + BODY, visible: false, reactive: true,
            layout_manager: new Clutter.FixedLayout()});
        // bms-popup-blur-target: Blur my Shell blurs behind it as behind a menu, so only while the desktop
        // colours have frosted menus (they switch its menu blur on). Set from the start: it looks only then.
        this._back = new St.Widget({style_class: 'island-panel bms-popup-blur-target', width: WIDTH, height: STRIP + BODY});
        this._back.set_pivot_point(0.5, 0);
        this._strip = new St.Widget({width: WIDTH, height: STRIP, reactive: true, layout_manager: new Clutter.BinLayout()});
        this._stripRow = box('island-strip-row', [], {x_expand: true, y_expand: true, x_align: Clutter.ActorAlign.CENTER, y_align: Clutter.ActorAlign.CENTER});
        this._strip.add_child(this._stripRow);
        this._body = new St.Widget({width: WIDTH, height: BODY, y: STRIP, reactive: true, layout_manager: new Clutter.BinLayout()});
        [this._back, this._strip, this._body].forEach(a => this.actor.add_child(a));
        Main.layoutManager.addChrome(this.actor, {affectsInputRegion: false});
        // Said outright: a child would take over its parent's "false", and every click would go
        // through to the window behind.
        Main.layoutManager.trackChrome(this._strip, {affectsInputRegion: true});
        this._tracking = false;
        this.accent = accentOf(this.actor);
        island.pill.recolor(this.accent);
        // The theme's colour can change while we run (the desktop colours add-on, or a new theme).
        St.ThemeContext.get_for_stage(global.stage).connectObject('changed', () => this._recolor(), this);

        for (const [name, title, icon_name] of TABS) {
            // All the same width and always with their name, so none moves away under a second click.
            const tab = new St.Button({style_class: 'island-tab', can_focus: true, accessible_name: title, width: 64,  // ten fit beside the bell
                child: column('island-tab-content', [icon(icon_name, 17, {x_align: Clutter.ActorAlign.CENTER}),
                    label('island-tab-title', title, {x_align: Clutter.ActorAlign.CENTER})])});
            tab.connect('clicked', () => this.show(name));
            this._buttons.set(name, tab);
            this._stripRow.add_child(tab);
        }
        // GNOME's own menu, with the notifications, is one click away: the pill itself opens the island.
        this._bell = button('', () => {
            this.close(true);
            island.pill._menuButton.menu.open();
        }, {icon_name: 'preferences-system-notifications-symbolic', style_class: 'island-bell', accessible_name: 'Notifications',
            x_expand: true, y_expand: true, x_align: Clutter.ActorAlign.END, y_align: Clutter.ActorAlign.CENTER});
        this._unread = new St.Widget({style_class: 'island-unread', width: 7, height: 7,
            x_expand: true, y_expand: true, x_align: Clutter.ActorAlign.END, y_align: Clutter.ActorAlign.START});
        this._strip.add_child(this._bell);
        this._strip.add_child(this._unread);
        island.pill._menuButton._indicator.bind_property('visible', this._unread, 'visible', GObject.BindingFlags.SYNC_CREATE);

        this.actor.connect('captured-event', (_a, event) => this._onCaptured(event));
        // Entering alone isn't enough: after a window was dragged over the bar, GNOME can believe the
        // pointer never left, and then says nothing when it comes back. Moving always counts.
        const arrive = () => {
            if (!this.open && !this._timers.has('open'))
                this._timers.after('open', OPEN_AFTER, () => this._canOpen() && this.openAt(this._first()));
            return Clutter.EVENT_PROPAGATE;
        };
        island.pill._menuButton.connectObject('enter-event', arrive, 'motion-event', arrive,
            'captured-event', (_b, event) => {
                const type = event.type();
                if (type !== Clutter.EventType.BUTTON_PRESS && type !== Clutter.EventType.TOUCH_BEGIN || !this._first())
                    return Clutter.EVENT_PROPAGATE;  // with every tab off, a click still opens GNOME's menu
                this._timers.stop('open');
                this.openAt(this._first());
                return Clutter.EVENT_STOP;
            }, this);
        island.pill._menuButton.menu.connectObject('open-state-changed', (_m, isOpen) => isOpen && this.close(), this);
        Main.overview.connectObject('showing', () => this.close(), this);
        Main.layoutManager.connectObject('monitors-changed', () => this.close(), this);
        global.display.connectObject('in-fullscreen-changed', () => this.close(),
            'notify::focus-window', () => {
                if (!this._returning && global.display.focus_window)
                    this._window = global.display.focus_window;
            },
            'accelerator-activated', (_d, action) => action === this._esc && this.close(), this);

        // Clicking a widget can leave GNOME holding the keyboard. Unless you are typing here, it
        // goes straight back to your window.
        global.stage.connectObject('notify::key-focus', () => {
            const focus = global.stage.key_focus;  // not get_key_focus(), which answers with the stage for "nobody"
            if (focus && this.actor.contains(focus))
                this._returning = true;  // from here, GNOME's pick of a window isn't the user's
            if (!this._returning)
                return;
            this._timers.after('focus', 0, () => {
                if (this._typing || this._timers.has('return'))
                    return;
                const held = global.stage.key_focus;
                if (held && !this.actor.contains(held))
                    this._returning = false;  // one of GNOME's own menus has it now
                else
                    this._giveBack(() => held && global.stage.set_key_focus(null));
            });
        }, this);

        // Files dragged over the pill open the shelf under them.
        this._dragMonitor = {dragMotion: event => {
            if (event.source === Main.xdndHandler)
                this._onFileDrag(event.x, event.y);
            return DND.DragMotionResult.CONTINUE;
        }};
        DND.addDragMonitor(this._dragMonitor);
        this._window = global.display.focus_window;
        this.syncTabs();
    }

    _recolor() {
        const accent = accentOf(this.actor);
        this.island.pill.recolor(accent);  // the bar's shade may change while the highlight stays
        if (accent === this.accent)
            return;
        this.accent = accent;
        this._tabs.forEach(tab => tab.recolor?.(accent));
    }

    // ---- which tabs there are ----
    syncTabs() {
        for (const [name] of TABS) {
            const on = this.island.tabOn(name);
            this._buttons.get(name).visible = on;
            if (!on) {
                this._tabs.get(name)?.destroy();
                this._tabs.delete(name);
            }
        }
        if (this.open && !this.island.tabOn(this.tab)) {
            this.tab = null;
            if (this._first())
                this.show(this._first());
            else
                this.close();
        }
    }

    _first() {
        return this.island.tabOn(this.island.lastTab) ? this.island.lastTab : TABS.map(t => t[0]).find(n => this.island.tabOn(n)) ?? null;
    }

    // ---- opening and closing ----
    _canOpen() {
        const [x, y, mods] = global.get_pointer();
        return !this.open && this._overPill(x, y) && this.island.pill.visible && Main.modalCount === 0 && !(mods & BUTTONS) &&
            !this.island.pill._menuButton.menu.isOpen && !Main.overview.visible;
    }

    _onFileDrag(x, y) {
        if (this.open) {
            this._springTab(x, y);
            return;
        }
        if (!this.island.tabOn('shelf') || !this.island.pill.visible)
            return;
        if (this._overPill(x, y))
            this.openAt('shelf');
    }

    // Files held over a tab for a moment open it (as on a Mac), so they can be dropped on the Phone tab too.
    _springTab(x, y) {
        const over = [...this._buttons].find(([name, b]) => {
            if (!b.visible || name === this.tab)
                return false;
            const [bx, by] = b.get_transformed_position();
            const [bw, bh] = b.get_transformed_size();
            return x >= bx && x < bx + bw && y >= by && y < by + bh;
        })?.[0] ?? null;
        if (over === this._springing)
            return;
        this._springing = over;
        this._timers.stop('spring');
        if (over)
            this._timers.after('spring', SPRING, () => {
                if (this._springing === over && this.open)
                    this.show(over);
                this._springing = null;
            });
    }

    // By position, because GNOME reports no hovering while files are dragged.
    _overPill(x, y) {
        const [px, py] = this.island.pill.actor.get_transformed_position();
        const [pw] = this.island.pill.actor.get_transformed_size();
        return x >= px - 10 && x <= px + pw + 10 && y <= py + Main.panel.height;
    }

    openAt(name) {
        if (!name || this.open)
            return;
        const pill = this.island.pill.actor;
        const [px] = pill.get_transformed_position();
        const [pw] = pill.get_transformed_size();
        const monitor = Main.layoutManager.primaryMonitor;
        const [, top] = Main.layoutManager.panelBox.get_transformed_position();
        const x = Math.round(Math.max(monitor.x + 8, Math.min(px + pw / 2 - WIDTH / 2, monitor.x + monitor.width - WIDTH - 8)));
        this.actor.set_position(x, Math.round(top + Main.panel.height));
        this.open = true;
        this._opened = Date.now();
        this._awaySince = 0;
        this.island.pill.setOpen(true);
        this._banners = Main.messageTray.bannerAlignment;
        Main.messageTray.bannerAlignment = Clutter.ActorAlign.END;  // GNOME's banners would cover it

        this._timers.stop('hide');
        this.actor.remove_all_transitions();
        this.actor.opacity = 255;
        this.actor.show();
        this._back.remove_all_transitions();
        this._back.set_scale(pw / WIDTH, 0.02);
        this._back.ease({scale_x: 1, scale_y: 1, duration: 240, mode: Clutter.AnimationMode.EASE_OUT_EXPO});
        for (const part of [this._strip, this._body]) {
            part.remove_all_transitions();
            part.opacity = 0;
            part.ease({opacity: 255, delay: 70, duration: 160, mode: Clutter.AnimationMode.EASE_OUT_QUAD});
        }
        this._esc = global.display.grab_accelerator('Escape', Meta.KeyBindingFlags.NONE);
        if (this._esc !== Meta.KeyBindingAction.NONE)
            Main.wm.allowKeybinding(Meta.external_binding_name_for_action(this._esc), Shell.ActionMode.ALL);
        this._timers.every('watch', 100, () => this._watch());
        this.show(name);
    }

    // shield: a click closed it, so its place stays taken for a moment
    close(shield = false) {
        this._timers.stop('open');
        if (!this.open)
            return;
        this.open = false;
        this._timers.stop('watch');
        this.endTyping();
        if (this._esc !== Meta.KeyBindingAction.NONE) {
            const name = Meta.external_binding_name_for_action(this._esc);
            global.display.ungrab_accelerator(this._esc);
            Main.wm.allowKeybinding(name, Shell.ActionMode.NONE);
        }
        this._esc = Meta.KeyBindingAction.NONE;
        Main.messageTray.bannerAlignment = this._banners;
        this.island.pill.setOpen(false);
        this._tabs.get(this.tab)?.hidden();
        this.island.hub.send({do: 'tab', tab: null});
        this._shown = false;
        this._track(true);
        this.actor.ease({opacity: 0, duration: 120, mode: Clutter.AnimationMode.EASE_OUT_QUAD});
        this._timers.after('hide', shield ? SHIELD : 130, () => {
            this._track(false);
            this.actor.hide();
        });
    }

    // Is the pointer on the pill or the panel? Asked directly, because the shelf is a window of its
    // own, so leaving the panel for it looks like leaving altogether.
    _watch() {
        const [x, y] = global.get_pointer();
        const inside = this._overPill(x, y) || this._contains(x, y, 10);
        if (inside || this._typing && !this._tabs.get(this.tab)?.idle) {
            this._awaySince = 0;
        } else if (!this._awaySince) {
            this._awaySince = Date.now();
        } else if (Date.now() - this._awaySince >= CLOSE_AFTER) {
            this.close();
        }
    }

    _contains(x, y, margin = 0) {
        const [px, py] = this.actor.get_position();
        return x >= px - margin && x < px + WIDTH + margin && y >= py - margin && y < py + this.actor.height + margin;
    }

    // ---- tabs ----
    show(name) {
        if (!this.open || !this.island.tabOn(name) || name === this.tab && this._shown)
            return;
        this.endTyping();
        if (this._shown)
            this._tabs.get(this.tab)?.hidden();
        for (const [other, tab] of this._buttons) {
            if (other === name)
                tab.add_style_pseudo_class('checked');
            else
                tab.remove_style_pseudo_class('checked');
        }
        if (!this._tabs.has(name)) {
            const tab = new (TABS.find(t => t[0] === name)[3])(this);
            tab.actor.x_expand = tab.actor.y_expand = true;
            this._tabs.set(name, tab);
            this._body.add_child(tab.actor);
        }
        for (const [other, tab] of this._tabs)
            tab.actor.visible = other === name;
        this.tab = this.island.lastTab = name;
        this._shown = true;
        this._track(!['shelf', 'phone'].includes(name) || !this.island.hub.connected);  // their drop windows take what they cover
        const fields = {do: 'tab', tab: name};
        if (name === 'shelf') {
            const [x, y] = this.actor.get_position();
            fields.rect = [x, y + STRIP, WIDTH, BODY];  // all of it, so no click slips past its edges
        }
        this.island.hub.send(fields);
        this._tabs.get(name).shown();
    }

    // The service came (back): tell it what is open.
    again() {
        if (this.open) {
            this._shown = false;
            this.show(this.tab);
        }
    }

    each(callback) {
        this._tabs.forEach(callback);
    }

    // Clicks on the body go to the panel, except on the shelf, whose window takes them.
    _track(on) {
        if (on === this._tracking)
            return;
        this._tracking = on;
        if (on)
            Main.layoutManager.trackChrome(this._body, {affectsInputRegion: true});
        else
            Main.layoutManager.untrackChrome(this._body);
    }

    // ---- typing: the keyboard comes here until Esc or a click elsewhere ----
    // A click in a text box starts it. The box's text handles its own clicks, so both are watched.
    typesIn(entry, around = entry) {
        for (const actor of new Set([entry.clutter_text, around])) {
            actor.connect('button-press-event', () => {
                this.startTyping(entry.clutter_text);
                return Clutter.EVENT_PROPAGATE;
            });
        }
    }

    startTyping(entry) {
        if (!this._typing) {
            // Afterwards GNOME returns the keyboard to whatever had it now. That may be a notification the
            // pointer brushed, long gone by then, so it lets go first.
            this._returning = true;
            if (global.stage.key_focus)
                global.stage.set_key_focus(null);
            const grab = Main.pushModal(this.actor, {actionMode: Shell.ActionMode.POPUP});
            if ((grab.get_seat_state() & Clutter.GrabState.KEYBOARD) === 0) {
                this._giveBack(() => Main.popModal(grab));
                return false;
            }
            this._typing = grab;
        }
        entry.grab_key_focus();
        return true;
    }

    endTyping() {
        if (this._typing) {
            const grab = this._typing;
            this._typing = null;
            this._giveBack(() => Main.popModal(grab));
        }
    }

    // Lets go of the keyboard. GNOME then picks a window itself, and that can be the desktop icons,
    // so the window that had it before gets it back.
    _giveBack(letGo) {
        const window = this._window;
        this._returning = true;
        letGo();
        this._timers.after('return', 40, () => {
            if (this._typing)
                return;  // typing began again meanwhile
            this._returning = false;
            if (window?.get_compositor_private() && !window.minimized && global.stage.key_focus === null &&
                Main.modalCount === 0 && global.display.focus_window !== window)
                window.focus(global.display.get_current_time_roundtrip());
        });
    }

    _onCaptured(event) {
        if (!this._typing)
            return Clutter.EVENT_PROPAGATE;
        if (event.type() === Clutter.EventType.BUTTON_PRESS && !this._contains(...event.get_coords())) {
            this.close();
            return Clutter.EVENT_STOP;
        }
        if (event.type() === Clutter.EventType.KEY_PRESS && event.get_key_symbol() === Clutter.KEY_Escape) {
            this.close();
            return Clutter.EVENT_STOP;
        }
        return Clutter.EVENT_PROPAGATE;
    }

    destroy() {
        this.close();
        this._timers.clear();
        this._track(false);
        DND.removeDragMonitor(this._dragMonitor);
        this.island.pill._menuButton.disconnectObject(this);
        this.island.pill._menuButton.menu.disconnectObject(this);
        Main.overview.disconnectObject(this);
        Main.layoutManager.disconnectObject(this);
        global.display.disconnectObject(this);
        global.stage.disconnectObject(this);
        St.ThemeContext.get_for_stage(global.stage).disconnectObject(this);
        this._tabs.forEach(tab => tab.destroy());
        this._tabs.clear();
        Main.layoutManager.untrackChrome(this._strip);
        Main.layoutManager.removeChrome(this.actor);
        this.actor.destroy();
    }
}
