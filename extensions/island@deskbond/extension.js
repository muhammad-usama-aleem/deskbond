// The Island: a live pill in the top bar that opens into a panel. This half only draws; timers,
// notes, the shelf, readings and the clipboard live in the deskbond service (island.py).
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import {Extension, InjectionManager} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {Hub} from './hub.js';
import {Panel} from './panel.js';
import {Pill} from './pill.js';
import {Players} from './players.js';
import {Timers, accentOf} from './ui.js';

// The switches from Deskflow's Extras window. A missing one means on (the service's defaults).
// The lights driver's folder: without it there is no Lights tab. The variable is only for tests.
const LIGHTS = GLib.getenv('EXTRAS_LIGHTS') || '/sys/devices/platform/omen-lights';
const SWITCHES = GLib.build_filenamev([GLib.get_home_dir(), '.var/app/org.deskflow.deskflow/config/Deskflow/extras.json']);
const UPOWER = ['org.freedesktop.UPower', '/org/freedesktop/UPower'];
const BATTERY = '/org/freedesktop/UPower/devices/DisplayDevice';

class Island {
    constructor() {
        this._timers = new Timers();
        this._switches = {};
        this._injections = new InjectionManager();
        this.lastTab = 'calendar';
        this.timer = null;
        this.players = null;
    }

    start() {
        this._readSwitches();
        this._monitor = Gio.File.new_for_path(SWITCHES).monitor_file(Gio.FileMonitorFlags.WATCH_MOVES, null);
        this._monitor.connect('changed', () => this._timers.after('switches', 150, () => {
            if (this._readSwitches())
                this._sync();
        }));

        this.pill = new Pill(accentOf(Main.panel));
        this.hub = new Hub();
        this.panel = new Panel(this);
        this.hub.connect('connected', () => {
            this.panel.again();
            this._songSent = null;
            this._sendSong();
        });
        this.hub.connect('disconnected', () => {
            this.pill.setWarning(false);
            this.panel.each(tab => tab.lost?.());
        });
        this.hub.connect('message::timer', (_h, m) => {
            this.timer = m.timer;
            this.skew = Date.now() / 1000 - m.now;
            this._showTimer();
            this.panel.each(tab => tab.onTimer?.(this.timer, this.skew));
        });
        this.hub.connect('message::memory', (_h, m) => this.pill.setWarning(m.full && this.on('memory'), m.app, m.bytes));
        for (const kind of ['laptops', 'health', 'clipboard', 'notes', 'notes-saved', 'lights', 'phone', 'phone-said'])
            this.hub.connect(`message::${kind}`, (_h, m) => this.panel.each(tab => tab.onMessage?.(m)));

        this._takeOverPopups();
        this._followCharger();
        this._sync();
    }

    // ---- switches ----
    _readSwitches() {
        try {
            const [, bytes] = GLib.file_get_contents(SWITCHES);
            const saved = JSON.parse(new TextDecoder().decode(bytes));
            if (typeof saved !== 'object' || saved === null || Array.isArray(saved))
                return false;
            this._switches = saved;
            return true;
        } catch (e) {
            return false;  // missing or damaged: the last ones stay
        }
    }

    on(part) {
        return this._switches[`island_${part}`] !== false;
    }

    tabOn(name) {
        return !!name && this.on(`tab_${name}`) && (name !== 'lights' || GLib.file_test(LIGHTS, GLib.FileTest.IS_DIR));
    }

    _sync() {
        const music = this.on('music') || this.tabOn('music') || this._lightsFollowMusic;
        if (music && !this.players) {
            this.players = new Players();
            this.players.connect('changed', () => {
                this._showMusic();
                this.panel.each(tab => tab.onMusic?.());
            });
            this.players.connect('cover', () => {
                this._showMusic();
                this.panel.each(tab => tab.onMusic?.());
            });
        }
        this.panel.syncTabs();
        if (!music && this.players) {
            this.players.destroy();
            this.players = null;
        }
        this._showMusic();
        this._showTimer();
        if (!this.on('memory'))
            this.pill.setWarning(false);
    }

    _showMusic() {
        this.pill.setMusic(this.on('music') ? this.players : null);
        this._sendSong();
    }

    // ---- the keyboard lights take the song's colour ----
    get _lightsFollowMusic() {
        return this._switches.lights === true && this._switches.lights_music !== false;
    }

    _sendSong() {
        const playing = this._lightsFollowMusic && this.players?.playing && this.players.cover;
        const color = playing ? this.players.color.match(/\d+/g).map(v => Number(v).toString(16).padStart(2, '0')).join('') : '';
        if (color !== (this._songSent ?? '') && this.hub.send({do: 'song', color: color || null}))
            this._songSent = color;
    }

    _showTimer() {
        this.pill.setTimer(this.on('countdown') && this.timer || null, this.skew);
    }

    // ---- volume and brightness: in the pill instead of GNOME's box ----
    _takeOverPopups() {
        const island = this;
        this._injections.overrideMethod(Object.getPrototypeOf(Main.osdWindowManager), 'show', original =>
            function (monitorIndex, icon, text, level, maxLevel) {
                const name = icon instanceof Gio.ThemedIcon ? icon.get_names()[0] ?? '' : '';
                const part = /^(audio-volume|audio-headphones|audio-headset|microphone)/.test(name) ? 'volume'
                    : /^display-brightness/.test(name) ? 'brightness' : null;
                if (part && typeof level === 'number' && island.on(part) && island.pill.visible) {
                    this.hideAll();
                    island.pill.flash({gicon: icon, level, max: maxLevel, text: /muted/.test(name) ? 'Muted' : null});
                } else {
                    original.call(this, monitorIndex, icon, text, level, maxLevel);
                }
            });
    }

    // ---- charger ----
    _followCharger() {
        this._cancel = new Gio.Cancellable();
        this._power = Gio.DBus.system.signal_subscribe(UPOWER[0], 'org.freedesktop.DBus.Properties', 'PropertiesChanged', UPOWER[1],
            UPOWER[0], Gio.DBusSignalFlags.NONE, (...args) => {
                const onBattery = args[5].deepUnpack()[1].OnBattery?.deepUnpack();
                if (typeof onBattery === 'boolean') {
                    this._onBattery = onBattery;
                    this._timers.after('charger', 1000, () => this._showCharger());  // waits out a plug that bounces
                }
            });
        this._property(UPOWER[1], UPOWER[0], 'OnBattery', value => (this._shownBattery = value));
    }

    _property(path, iface, name, callback) {
        Gio.DBus.system.call(UPOWER[0], path, 'org.freedesktop.DBus.Properties', 'Get', new GLib.Variant('(ss)', [iface, name]),
            new GLib.VariantType('(v)'), Gio.DBusCallFlags.NONE, 3000, this._cancel, (bus, result) => {
                try {
                    callback(bus.call_finish(result).recursiveUnpack()[0]);
                } catch (e) {
                    if (!e.matches(Gio.IOErrorEnum, Gio.IOErrorEnum.CANCELLED))
                        console.warn(`island: no battery reading: ${e.message}`);
                }
            });
    }

    _showCharger() {
        if (this._onBattery === this._shownBattery)
            return;
        this._shownBattery = this._onBattery;
        if (!this.on('charger') || !this.pill.visible)
            return;
        this._property(BATTERY, 'org.freedesktop.UPower.Device', 'Percentage', percent => {
            const n = Math.round(percent);
            const step = Math.max(0, Math.min(100, Math.round(n / 10) * 10));
            const charging = !this._onBattery;
            this.pill.flash({
                gicon: new Gio.ThemedIcon({name: `battery-level-${step}${charging ? step === 100 ? '-charged' : '-charging' : ''}-symbolic`}),
                text: charging ? n >= 100 ? 'Charged' : `Charging ${n}%` : `On battery ${n}%`, ms: 2200,
            });
        });
    }

    destroy() {
        this._injections.clear();
        this._cancel?.cancel();
        if (this._power)
            Gio.DBus.system.signal_unsubscribe(this._power);
        this._monitor?.cancel();
        this._timers.clear();
        this.panel?.destroy();
        this.hub?.destroy();
        this.players?.destroy();
        this.pill?.destroy();
    }
}

export default class IslandExtension extends Extension {
    enable() {
        this._island = new Island();
        try {
            this._island.start();
        } catch (e) {
            this.disable();  // GNOME's own clock must come back whatever went wrong
            throw e;
        }
    }

    disable() {
        this._island?.destroy();
        this._island = null;
    }
}
