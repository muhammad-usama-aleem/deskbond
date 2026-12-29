import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import St from 'gi://St';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

// The styles are written by the deskbond service (look.py); this only loads them, and again when they change.
const DIR = GLib.build_filenamev([GLib.get_user_state_dir(), 'deskbond', 'look']);

export default class LookExtension extends Extension {
    enable() {
        this._path = GLib.build_filenamev([DIR, 'shell.css']);
        this._loaded = null;
        this._timer = 0;
        this._watch();
        this._reload();
    }

    _watch() {
        this._monitor?.cancel();
        GLib.mkdir_with_parents(DIR, 0o700);
        this._monitor = Gio.File.new_for_path(DIR).monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, null);
        this._monitor.connect('changed', (_m, file, other, event) => {
            if (event === Gio.FileMonitorEvent.DELETED && file.get_path() === DIR)
                this._watch();  // the folder itself was deleted: watch the new one
            else if ([file, other].some(f => f?.get_basename() === 'shell.css'))
                this._soon();
        });
    }

    _soon() {
        if (this._timer)
            return;
        this._timer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 100, () => {
            this._timer = 0;
            this._reload();
            return GLib.SOURCE_REMOVE;
        });
    }

    _theme() {
        return St.ThemeContext.get_for_stage(global.stage).get_theme();
    }

    _unload() {
        if (this._loaded)
            this._theme().unload_stylesheet(this._loaded);
        this._loaded = null;
    }

    _reload() {
        const file = Gio.File.new_for_path(this._path);
        if (!file.query_exists(null))
            return;  // deleted: the colours stay until the service writes them again (off is disable())
        this._unload();
        try {
            this._theme().load_stylesheet(file);
            this._loaded = file;
        } catch (e) {
            logError(e, 'desktop colours: the styles');
        }
    }

    disable() {
        if (this._timer)
            GLib.source_remove(this._timer);
        this._timer = 0;
        this._monitor?.cancel();
        this._monitor = null;
        this._unload();
    }
}
