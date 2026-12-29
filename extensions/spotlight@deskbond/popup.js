// The search bar and its results. Typing searches as you go (each new letter cancels the search before it);
// every kind of result shows as soon as it arrives, so a slow app never holds up the others.
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Pango from 'gi://Pango';
import Shell from 'gi://Shell';
import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {AppSearchProvider} from 'resource:///org/gnome/shell/ui/appDisplay.js';
import * as RemoteSearch from 'resource:///org/gnome/shell/ui/remoteSearch.js';
import * as SystemActions from 'resource:///org/gnome/shell/misc/systemActions.js';

import {rankApps, termsOf, tidyCalculation, topHit} from './search.js';

export const WIDTH = 680;
const TOP = 0.22;  // of the monitor's height, above the bar
const WAIT = 120;  // ms after the last letter before searching
const ENTER_WAIT = 1000;  // ms Enter waits for slow results before opening the top hit
const PER_KIND = 5;
const MOST = 14;  // rows in all
const TOP_ICON = 40, ICON = 24;
// The kinds of results, in the order shown, with GNOME's search providers for each (by their app).
// Left out: Software (an online store, slow) and Passwords and Keys.
export const KINDS = [
    ['apps', 'Applications', []],
    ['calculator', 'Calculator', ['org.gnome.Calculator.desktop']],
    ['settings', 'Settings', ['org.gnome.Settings.desktop']],
    ['files', 'Files', ['org.gnome.Nautilus.desktop']],
    ['calendar', 'Calendar', ['org.gnome.Calendar.desktop']],
    ['more', null, ['org.gnome.Characters.desktop', 'org.gnome.clocks.desktop', 'org.gnome.Terminal.desktop']],
];

export class Popup {
    // kindOn(kind): is that kind of result switched on?
    constructor(kindOn) {
        this._kindOn = kindOn;
        this.isOpen = false;
        this._timers = new Map();
        this._results = new Map();  // source key -> result metas, for this search
        this._rows = [];  // [{button, source, meta}] in display order
        this._selected = -1;
        this._terms = [];

        this.actor = new St.BoxLayout({name: 'spotlight', vertical: true, reactive: true, visible: false, width: WIDTH,
            style_class: 'spotlight bms-popup-blur-target'});  // Blur my Shell frosts it as a menu, when menus are frosted
        const bar = new St.BoxLayout({style_class: 'spotlight-search'});
        bar.add_child(new St.Icon({icon_name: 'edit-find-symbolic', style_class: 'spotlight-search-icon',
            y_align: Clutter.ActorAlign.CENTER}));
        this.entry = new St.Entry({style_class: 'spotlight-entry', hint_text: 'Spotlight Search', can_focus: true,
            x_expand: true, y_align: Clutter.ActorAlign.CENTER});
        this.entry.clutter_text.connect('text-changed', () => this._later('search', WAIT, () => this._search()));
        bar.add_child(this.entry);
        this.list = new St.BoxLayout({style_class: 'spotlight-results', vertical: true, visible: false});
        this.actor.add_child(bar);
        this.actor.add_child(this.list);
        Main.layoutManager.addTopChrome(this.actor, {affectsInputRegion: true});
        this.actor.connect('captured-event', (_a, event) => this._onCaptured(event));

        Main.overview.connectObject('showing', () => this.close(), this);
        Main.layoutManager.connectObject('monitors-changed', () => this.close(), this);
        global.display.connectObject('in-fullscreen-changed', () => this.close(), this);
    }

    _later(name, ms, callback) {
        this._stop(name);
        this._timers.set(name, GLib.timeout_add(GLib.PRIORITY_DEFAULT, ms, () => {
            this._timers.delete(name);
            callback();
            return GLib.SOURCE_REMOVE;
        }));
    }

    _stop(name) {
        if (this._timers.has(name)) {
            GLib.source_remove(this._timers.get(name));
            this._timers.delete(name);
        }
    }

    // ---- where results come from ----
    _sources() {
        if (!this._all) {
            this._appSearch = new AppSearchProvider();
            // GNOME's own list: it honours what is switched off in Settings → Search.
            const remote = RemoteSearch.loadRemoteSearchProviders(new Gio.Settings({schema_id: 'org.gnome.desktop.search-providers'}));
            this._all = [];
            for (const [kind, title, ids] of KINDS) {
                if (kind === 'apps') {
                    this._all.push({key: 'apps', kind, title, provider: this._appSearch});
                    continue;
                }
                for (const id of ids) {
                    const provider = remote.find(p => p.id === id);
                    if (provider)
                        this._all.push({key: id, kind, title: title ?? provider.appInfo.get_name(), provider});
                }
            }
        }
        return this._all.filter(s => this._kindOn(s.kind));
    }

    // ---- opening and closing ----
    toggle() {
        if (this.isOpen)
            this.close();
        else
            this.open();
    }

    open() {
        if (this.isOpen || !this._sources().length)
            return;
        if (Main.overview.visible) {
            Main.overview.connectObject('hidden', () => {
                Main.overview.disconnectObject(this._overviewWait);
                this._overviewWait = null;
                this._later('reopen', 0, () => this.open());  // the overview lets go of the keyboard just after
            }, this._overviewWait = {});
            Main.overview.hide();
            return;
        }
        if (Main.modalCount > 0)
            return;  // a menu or dialog has the keyboard
        const monitor = Main.layoutManager.monitors[global.display.get_current_monitor()] ?? Main.layoutManager.primaryMonitor;
        this.actor.set_position(Math.round(monitor.x + (monitor.width - WIDTH) / 2), Math.round(monitor.y + monitor.height * TOP));
        this._window = global.display.focus_window;
        this.actor.remove_all_transitions();
        this.actor.opacity = 0;
        this.actor.set_pivot_point(0.5, 0.5);
        this.actor.set_scale(0.97, 0.97);
        this.actor.show();
        const grab = Main.pushModal(this.actor, {actionMode: Shell.ActionMode.POPUP});
        if ((grab.get_seat_state() & Clutter.GrabState.KEYBOARD) === 0) {
            Main.popModal(grab);
            this.actor.hide();
            return;
        }
        this._grab = grab;
        this.isOpen = true;
        if (global.stage.key_focus)
            global.stage.set_key_focus(null);
        this.entry.grab_key_focus();
        this.actor.ease({opacity: 255, scale_x: 1, scale_y: 1, duration: 140, mode: Clutter.AnimationMode.EASE_OUT_QUAD});
    }

    // giveBack: the window that had the keyboard gets it back (not after opening something)
    close(giveBack = true) {
        if (this._overviewWait) {
            Main.overview.disconnectObject(this._overviewWait);
            this._overviewWait = null;
        }
        if (!this.isOpen)
            return;
        this.isOpen = false;
        this._stop('search');
        this._stop('enter');
        this._enterWaiting = false;
        this._cancellable?.cancel();
        this._cancellable = null;
        const grab = this._grab, window = this._window;
        this._grab = this._window = null;
        Main.popModal(grab);
        if (giveBack)
            this._later('return', 40, () => {
                if (window?.get_compositor_private() && !window.minimized && global.stage.key_focus === null &&
                    Main.modalCount === 0 && global.display.focus_window !== window)
                    window.focus(global.display.get_current_time_roundtrip());
            });
        this.actor.ease({opacity: 0, duration: 100, mode: Clutter.AnimationMode.EASE_OUT_QUAD,
            onStopped: () => {
                if (this.isOpen)
                    return;
                this.actor.hide();
                this.entry.set_text('');
                this._results.clear();
                this._render();
            }});
    }

    // ---- searching ----
    _search() {
        this._cancellable?.cancel();
        this._cancellable = null;
        this._waiting = 0;
        this._results.clear();
        this._terms = termsOf(this.entry.get_text());
        if (!this._terms.length) {
            this._render();
            return;
        }
        const cancellable = this._cancellable = new Gio.Cancellable();
        const sources = this._sources();
        this._waiting = sources.length;
        for (const source of sources)
            this._ask(source, this._terms, cancellable);
        this._render();
    }

    // One kind of result is in (or failed): Enter pressed before every kind was in opens the top hit now.
    _answered(cancellable) {
        if (cancellable !== this._cancellable)
            return;
        this._waiting--;
        if (this._enterWaiting && this._waiting <= 0)
            this._enterNow();
    }

    _enterNow() {
        this._enterWaiting = false;
        this._stop('enter');
        this._activate(this._selected);
    }

    async _ask(source, terms, cancellable) {
        try {
            let ids = await source.provider.getInitialResultSet(terms, cancellable);
            if (cancellable.is_cancelled())
                return;
            const apps = source.kind === 'apps';
            ids = source.provider.filterResults(ids ?? [], apps ? PER_KIND * 3 : PER_KIND);
            const metas = ids.length ? await source.provider.getResultMetas(ids, cancellable) : [];
            if (cancellable.is_cancelled())
                return;
            let rows = (metas ?? []).filter(m => m?.id && m.name).flatMap(m => this._tidy(source, m));
            if (apps)  // as on a Mac: "settings" finds Settings first, then apps whose name starts so, then the rest
                rows = rankApps(rows, terms).slice(0, PER_KIND);
            this._results.set(source.key, rows);
            this._render();
        } catch (e) {
            if (!cancellable.is_cancelled())
                console.warn(`spotlight: ${source.key}: ${e}`);
        }
        if (!cancellable.is_cancelled())
            this._answered(cancellable);
    }

        _tidy(source, meta) {
        return source.kind === 'calculator' ? tidyCalculation(meta) : [meta];
    }

    // ---- the list ----
    _groups() {
        return this._sources().map(s => ({key: s.key, kind: s.kind, title: s.title, source: s,
            rows: this._results.get(s.key) ?? []}));
    }

    _render() {
        const was = this._rows[this._selected];
        const wasId = was ? `${was.source.key}\n${was.meta.id}` : null;
        this.list.destroy_all_children();
        this._rows = [];
        const groups = this._groups();
        const top = topHit(groups);
        if (top) {
            this._header('Top Hit');
            this._row(top.group.source, top.row, true);
        }
        for (const group of groups) {
            const rows = group.rows.filter(r => !(top && group === top.group && r === top.row));
            if (!rows.length || this._rows.length >= MOST)
                continue;
            this._header(group.title);
            for (const meta of rows.slice(0, MOST - this._rows.length))
                this._row(group.source, meta, false);
        }
        this.list.visible = this._rows.length > 0;
        const keep = this._rows.findIndex(r => `${r.source.key}\n${r.meta.id}` === wasId);
        this._select(keep >= 0 ? keep : this._rows.length ? 0 : -1);
    }

    _header(text) {
        this.list.add_child(new St.Label({style_class: 'spotlight-group', text}));
    }

    _row(source, meta, big) {
        const size = big ? TOP_ICON : ICON;
        let icon = null;
        try {
            icon = meta.createIcon?.(size);
        } catch (e) {
            icon = null;
        }
        const appIcon = source.provider.appInfo?.get_icon();  // (given both, St would show the name, not the app's)
        icon ??= new St.Icon(appIcon ? {gicon: appIcon, icon_size: size} : {icon_name: 'system-search-symbolic', icon_size: size});
        icon.set({width: size, height: size, y_align: Clutter.ActorAlign.CENTER});
        const texts = new St.BoxLayout({vertical: true, x_expand: true, y_align: Clutter.ActorAlign.CENTER});
        const name = new St.Label({style_class: 'spotlight-name', text: meta.name});
        name.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        texts.add_child(name);
        const description = (meta.description ?? '').split('\n')[0];
        if (description) {
            const label = new St.Label({style_class: 'spotlight-desc', text: description});
            label.clutter_text.ellipsize = Pango.EllipsizeMode.END;
            texts.add_child(label);
        }
        const content = new St.BoxLayout({style_class: 'spotlight-row-box', x_expand: true, x_align: Clutter.ActorAlign.FILL});
        content.add_child(icon);
        content.add_child(texts);
        const button = new St.Button({style_class: big ? 'spotlight-row spotlight-top' : 'spotlight-row', child: content,
            x_expand: true, reactive: true, can_focus: false, track_hover: true});
        const index = this._rows.length;
        button.connect('notify::hover', () => button.hover && this._select(index));
        button.connect('clicked', () => this._activate(index));
        this._rows.push({button, source, meta});
        this.list.add_child(button);
    }

    _select(index) {
        this._rows[this._selected]?.button.remove_style_pseudo_class('checked');
        this._selected = index;
        this._rows[index]?.button.add_style_pseudo_class('checked');
    }

    _activate(index) {
        const row = this._rows[index];
        if (!row)
            return;
        const {source, meta} = row;
        const terms = this._terms;
        this.close(false);
        try {
            if (meta.answer)
                St.Clipboard.get_default().set_text(St.ClipboardType.CLIPBOARD, meta.answer);
            else if (source.kind !== 'apps')
                source.provider.activateResult(meta.id, terms);
            else if (meta.id.endsWith('.desktop'))
                Shell.AppSystem.get_default().lookup_app(meta.id)?.activate();
            else
                SystemActions.getDefault().activateAction(meta.id);
            if (meta.clipboardText)  // as GNOME's search does: a calculation's answer is copied too
                St.Clipboard.get_default().set_text(St.ClipboardType.CLIPBOARD, meta.clipboardText);
        } catch (e) {
            console.warn(`spotlight: couldn't open ${meta.id}: ${e}`);
        }
    }

    _onCaptured(event) {
        if (!this.isOpen)
            return Clutter.EVENT_PROPAGATE;
        const type = event.type();
        if (type === Clutter.EventType.BUTTON_PRESS || type === Clutter.EventType.TOUCH_BEGIN) {
            const [x, y] = event.get_coords();
            const [ax, ay] = this.actor.get_transformed_position();
            const [aw, ah] = this.actor.get_transformed_size();
            if (x < ax || x >= ax + aw || y < ay || y >= ay + ah) {
                this.close();
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        }
        if (type !== Clutter.EventType.KEY_PRESS)
            return Clutter.EVENT_PROPAGATE;
        switch (event.get_key_symbol()) {
        case Clutter.KEY_Escape:  // as on a Mac: the first clears what you typed
            if (this.entry.get_text())
                this.entry.set_text('');
            else
                this.close();
            return Clutter.EVENT_STOP;
        case Clutter.KEY_Down:
        case Clutter.KEY_Tab:
            if (this._rows.length)
                this._select((this._selected + 1) % this._rows.length);
            return Clutter.EVENT_STOP;
        case Clutter.KEY_Up:
        case Clutter.KEY_ISO_Left_Tab:
            if (this._rows.length)
                this._select((this._selected - 1 + this._rows.length) % this._rows.length);
            return Clutter.EVENT_STOP;
        case Clutter.KEY_Return:
        case Clutter.KEY_KP_Enter:
        case Clutter.KEY_ISO_Enter:
            if (this._timers.has('search')) {  // Enter right after typing: search now
                this._stop('search');
                this._search();
            }
            if (this._terms.length && this._waiting > 0) {  // and open the top hit once all is in (a slow app: 1 s)
                this._enterWaiting = true;
                this._later('enter', ENTER_WAIT, () => this._enterNow());
            } else {
                this._activate(this._selected);
            }
            return Clutter.EVENT_STOP;
        }
        return Clutter.EVENT_PROPAGATE;
    }

    destroy() {
        this.close(false);
        this._timers.forEach(id => GLib.source_remove(id));
        this._timers.clear();
        Main.overview.disconnectObject(this);
        Main.layoutManager.disconnectObject(this);
        global.display.disconnectObject(this);
        Main.layoutManager.removeChrome(this.actor);
        this.actor.destroy();
    }
}
