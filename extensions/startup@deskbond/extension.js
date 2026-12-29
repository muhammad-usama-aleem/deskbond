// Start on the desktop: at login GNOME opens the overview unless Ubuntu's dock has told it not to, and the dock only
// manages that when it starts before GNOME plays its startup animation. Add-ons that start before the dock can make
// it late. This one starts early (GNOME starts add-ons with more session modes first) and, while GNOME is starting,
// fades the desktop in where GNOME would open the overview. If it's late too, it closes that overview once startup
// is over. It does nothing when the dock's "Show overview on startup" is on, and nothing after startup.
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

const DOCK_SCHEMA = 'org.gnome.shell.extensions.dash-to-dock';
const FADE_MS = 250;

export function dockWantsOverview() {
    const schema = Gio.SettingsSchemaSource.get_default()?.lookup(DOCK_SCHEMA, true);
    if (!schema?.has_key('disable-overview-on-startup'))
        return false;
    return !new Gio.Settings({settings_schema: schema}).get_boolean('disable-overview-on-startup');
}

export default class StartupExtension extends Extension {
    enable() {
        const layout = Main.layoutManager;
        if (!layout._startingUp || dockWantsOverview())
            return;
        if (Main.overview.visible) {  // GNOME already opened it: close it when startup is over
            this._done = layout.connect('startup-complete', () => this._closeOverview());
            return;
        }
        Main.overview.runStartupAnimation = callback => this._fadeIn(callback);
        this._patched = true;
        this._done = layout.connect('startup-complete', () => this._restore());
    }

    _fadeIn(callback) {
        const ui = Main.layoutManager.uiGroup;
        ui.opacity = 0;
        ui.ease({opacity: 255, duration: FADE_MS, mode: Clutter.AnimationMode.EASE_OUT_QUAD, onStopped: callback});
    }

    _closeOverview() {
        this._restore();
        Main.overview.hide();
    }

    _restore() {
        if (this._patched) {
            delete Main.overview.runStartupAnimation;  // GNOME's own again (it lives on the class)
            this._patched = false;
        }
        if (this._done) {
            Main.layoutManager.disconnect(this._done);
            this._done = 0;
        }
    }

    disable() {
        this._restore();
    }
}
