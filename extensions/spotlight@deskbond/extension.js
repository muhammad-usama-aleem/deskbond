// Spotlight: Super+Space opens a search bar in the middle of the screen, like the Mac's. The results are
// GNOME's own (its app search and the apps' search providers, as in the overview). The deskbond
// service switches this add-on on and off and frees Super+Space (GNOME's key for the next keyboard layout);
// the kinds of results are switches in extras.json, read here.
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {Popup} from './popup.js';

export const SHORTCUT = '<Super>space';
// The switches from Deskbond's Extras window. A missing one means on (the service's defaults).
const SWITCHES = GLib.build_filenamev([GLib.get_home_dir(), '.var/app/org.deskflow.deskflow/config/Deskflow/extras.json']);
const RETRY = 3000;  // ms between tries while something else holds the shortcut

class Spotlight {
    constructor() {
        this._switches = {};
        this._action = Meta.KeyBindingAction.NONE;
        this.taken = false;  // something else holds Super+Space
    }

    start() {
        this._readSwitches();
        this._monitor = Gio.File.new_for_path(SWITCHES).monitor_file(Gio.FileMonitorFlags.WATCH_MOVES, null);
        this._monitor.connect('changed', () => {
            this._later('switches', 150, () => this._readSwitches());
        });
        this.popup = new Popup(kind => this._switches[`spotlight_${kind}`] !== false);
        global.display.connectObject('accelerator-activated', (_d, action) => {
            if (action === this._action)
                this.popup.toggle();
        }, this);
        // The service takes Super+Space away from the keyboard layouts just before switching us on; GNOME may
        // let go of it a moment after we start.
        this._keys = new Gio.Settings({schema_id: 'org.gnome.desktop.wm.keybindings'});
        this._keys.connectObject('changed::switch-input-source', () => this._later('grab', 100, () => this._grab()), this);
        this._grab();
    }

    _later(name, ms, callback) {
        this._timers ??= new Map();
        if (this._timers.has(name))
            GLib.source_remove(this._timers.get(name));
        this._timers.set(name, GLib.timeout_add(GLib.PRIORITY_DEFAULT, ms, () => {
            this._timers.delete(name);
            callback();
            return GLib.SOURCE_REMOVE;
        }));
    }

    _grab() {
        if (this._action !== Meta.KeyBindingAction.NONE)
            return;
        const action = global.display.grab_accelerator(SHORTCUT, Meta.KeyBindingFlags.NONE);
        this.taken = action === Meta.KeyBindingAction.NONE;
        if (this.taken) {
            console.log(`spotlight: ${SHORTCUT} is taken; trying again in ${RETRY / 1000} s`);
            this._later('grab', RETRY, () => this._grab());
            return;
        }
        this._action = action;
        Main.wm.allowKeybinding(Meta.external_binding_name_for_action(action),
            Shell.ActionMode.NORMAL | Shell.ActionMode.OVERVIEW | Shell.ActionMode.POPUP);
    }

    _ungrab() {
        if (this._action === Meta.KeyBindingAction.NONE)
            return;
        const name = Meta.external_binding_name_for_action(this._action);
        global.display.ungrab_accelerator(this._action);
        Main.wm.allowKeybinding(name, Shell.ActionMode.NONE);
        this._action = Meta.KeyBindingAction.NONE;
    }

    _readSwitches() {
        try {
            const [, bytes] = GLib.file_get_contents(SWITCHES);
            const saved = JSON.parse(new TextDecoder().decode(bytes));
            if (typeof saved === 'object' && saved !== null && !Array.isArray(saved))
                this._switches = saved;
        } catch (e) {
            // missing or damaged: the last ones stay
        }
    }

    destroy() {
        this._timers?.forEach(id => GLib.source_remove(id));
        this._timers?.clear();
        this._monitor?.cancel();
        this._keys?.disconnectObject(this);
        global.display.disconnectObject(this);
        this._ungrab();
        this.popup?.destroy();
        this.popup = null;
    }
}

export default class SpotlightExtension extends Extension {
    enable() {
        this._spotlight = new Spotlight();
        try {
            this._spotlight.start();
        } catch (e) {
            this.disable();
            throw e;
        }
    }

    disable() {
        this._spotlight?.destroy();
        this._spotlight = null;
    }
}
