// What is playing: follows every MPRIS player on the bus, with its cover picture and colour.
import GdkPixbuf from 'gi://GdkPixbuf';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import {EventEmitter} from 'resource:///org/gnome/shell/misc/signals.js';
import {MprisPlayer} from 'resource:///org/gnome/shell/ui/mpris.js';

import {Timers} from './ui.js';

const PREFIX = 'org.mpris.MediaPlayer2.';
const COVER = 256;  // pixels
const MAX_COVER_BYTES = 12 * 1024 * 1024;
const PLAIN = 'rgb(235, 235, 240)';

// Cuts the middle square out, rounds its corners, and picks a lively colour from it.
function prepare(source) {
    const side = Math.min(source.get_width(), source.get_height());
    const square = source.new_subpixbuf(Math.floor((source.get_width() - side) / 2),
        Math.floor((source.get_height() - side) / 2), side, side);
    const scaled = square.scale_simple(COVER, COVER, GdkPixbuf.InterpType.BILINEAR).add_alpha(false, 0, 0, 0);
    const pixels = scaled.get_pixels();
    const stride = scaled.get_rowstride();
    const r = Math.round(COVER * 0.14);
    for (let y = 0; y < r; y++) {
        for (let x = 0; x < r; x++) {
            const inside = Math.max(0, Math.min(1, r - Math.hypot(r - x - 0.5, r - y - 0.5) + 0.5));
            if (inside >= 1)
                continue;
            for (const [px, py] of [[x, y], [COVER - 1 - x, y], [x, COVER - 1 - y], [COVER - 1 - x, COVER - 1 - y]])
                pixels[py * stride + px * 4 + 3] = Math.round(255 * inside);
        }
    }
    const pixbuf = GdkPixbuf.Pixbuf.new_from_bytes(new GLib.Bytes(pixels), GdkPixbuf.Colorspace.RGB, true, 8,
        COVER, COVER, stride);

    // The average of the picture, weighted towards its colourful parts, then lightened to read on black.
    const tiny = square.scale_simple(12, 12, GdkPixbuf.InterpType.BILINEAR);
    const p = tiny.get_pixels(), n = tiny.get_n_channels(), row = tiny.get_rowstride();
    let sum = [0, 0, 0], total = 0;
    for (let y = 0; y < 12; y++) {
        for (let x = 0; x < 12; x++) {
            const c = [0, 1, 2].map(i => p[y * row + x * n + i]);
            const weight = 1 + (Math.max(...c) - Math.min(...c)) ** 2 / 64;
            c.forEach((v, i) => (sum[i] += v * weight));
            total += weight;
        }
    }
    const average = sum.map(v => v / total);
    const top = Math.max(...average, 1);
    const spread = (top - Math.min(...average)) / top;
    const color = spread < 0.12 ? PLAIN : `rgb(${average.map(v => {
        const bright = v / top * 255;  // full brightness, then a little towards white
        return Math.round(bright + (255 - bright) * 0.18);
    }).join(', ')})`;
    return [pixbuf, color];
}

export class Players extends EventEmitter {
    constructor() {
        super();
        this._players = new Map();
        this._timers = new Timers();
        this._cancel = new Gio.Cancellable();
        this.current = null;
        this.cover = null;  // a pixbuf, or null
        this.color = PLAIN;
        this._coverUrl = null;
        this._nameId = Gio.DBus.session.signal_subscribe('org.freedesktop.DBus', 'org.freedesktop.DBus', 'NameOwnerChanged',
            '/org/freedesktop/DBus', PREFIX.slice(0, -1), Gio.DBusSignalFlags.MATCH_ARG0_NAMESPACE, (...args) => {
                const [name, , owner] = args[5].deepUnpack();
                if (owner)
                    this._add(name);
            });
        Gio.DBus.session.call('org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus', 'ListNames', null, null,
            Gio.DBusCallFlags.NONE, -1, this._cancel, (bus, result) => {
                try {
                    const [names] = bus.call_finish(result).deepUnpack();
                    names.filter(n => n.startsWith(PREFIX)).forEach(n => this._add(n));
                } catch (e) {
                    if (!e.matches(Gio.IOErrorEnum, Gio.IOErrorEnum.CANCELLED))
                        logError(e, 'island: music players');
                }
            });
    }

    get all() {
        return [...this._players.values()].filter(p => p._playerProxy?.CanPlay);
    }

    get playing() {
        return this.current?.status === 'Playing';
    }

    _add(name) {
        if (this._players.has(name))
            return;
        const player = new MprisPlayer(name);
        player.since = 0;
        this._players.set(name, player);
        player.connect('changed', () => this._changed(player));
        player.connect('closed', () => {
            if (this._players.get(name) === player)
                this._players.delete(name);
            this._choose();
        });
    }

    _changed(player) {
        if (player.status === 'Playing' && !player.wasPlaying)
            player.since = ++this._turn || (this._turn = 1);  // whoever started last is in front
        player.wasPlaying = player.status === 'Playing';
        this._choose();
    }

    // A player the user picked in the Music tab stays in front until it closes.
    pick(player) {
        this._picked = player;
        this._choose();
    }

    _choose() {
        const all = this.all;
        if (!all.includes(this._picked))
            this._picked = null;
        this.current = this._picked ??
            all.sort((a, b) => (b.status === 'Playing') - (a.status === 'Playing') || b.since - a.since)[0] ?? null;
        this._loadCover(this.current?.trackCoverUrl || '');
        this.emit('changed');
    }

    _loadCover(url) {
        if (url === this._coverUrl)
            return;
        this._coverUrl = url;
        this._coverCancel?.cancel();
        this._coverCancel = new Gio.Cancellable();
        if (!/^(file|https?|data):/.test(url)) {
            this._setCover(null, PLAIN);
            return;
        }
        // The old cover stays for a moment, so a new song doesn't flash an empty square.
        this._timers.after('cover', 1500, () => this._setCover(null, PLAIN));
        const cancel = this._coverCancel;
        const ready = bytes => {
            if (bytes.get_size() > MAX_COVER_BYTES)
                throw new Error('the cover is too large');
            const stream = Gio.MemoryInputStream.new_from_bytes(bytes);
            GdkPixbuf.Pixbuf.new_from_stream_at_scale_async(stream, 512, 512, true, cancel, (_s, result) => {
                try {
                    const pixbuf = GdkPixbuf.Pixbuf.new_from_stream_finish(result);
                    if (!cancel.is_cancelled())
                        this._setCover(...prepare(pixbuf));
                } catch (e) {
                    // Not a picture we can read: the plain note is shown.
                }
            });
        };
        if (url.startsWith('data:')) {
            try {
                ready(new GLib.Bytes(GLib.base64_decode(url.slice(url.indexOf(',') + 1))));
            } catch (e) {
                // As above.
            }
            return;
        }
        Gio.File.new_for_uri(url).load_bytes_async(cancel, (file, result) => {
            try {
                ready(file.load_bytes_finish(result)[0]);
            } catch (e) {
                // Offline, or the player already deleted it.
            }
        });
    }

    _setCover(pixbuf, color) {
        this._timers.stop('cover');
        this.cover = pixbuf;
        this.color = color;
        this.emit('cover');
    }

    // ---- the place in the song, which GNOME's own player object doesn't follow ----
    length(player) {
        const value = player?._playerProxy?.Metadata?.['mpris:length']?.deepUnpack();
        return Number(value) > 0 ? Number(value) / 1e6 : 0;
    }

    position(player, callback) {
        Gio.DBus.session.call(player._busName, '/org/mpris/MediaPlayer2', 'org.freedesktop.DBus.Properties', 'Get',
            new GLib.Variant('(ss)', ['org.mpris.MediaPlayer2.Player', 'Position']), new GLib.VariantType('(v)'),
            Gio.DBusCallFlags.NO_AUTO_START, 2000, this._cancel, (bus, result) => {
                try {
                    callback(Number(bus.call_finish(result).recursiveUnpack()[0]) / 1e6);
                } catch (e) {
                    // The player doesn't say, or has just closed.
                }
            });
    }

    seek(player, seconds) {
        const track = player._playerProxy?.Metadata?.['mpris:trackid']?.deepUnpack();
        if (typeof track !== 'string' || !GLib.Variant.is_object_path(track))
            return;
        Gio.DBus.session.call(player._busName, '/org/mpris/MediaPlayer2', 'org.mpris.MediaPlayer2.Player', 'SetPosition',
            new GLib.Variant('(ox)', [track, Math.round(seconds * 1e6)]), null, Gio.DBusCallFlags.NO_AUTO_START, 2000,
            this._cancel, null);
    }

    destroy() {
        this._cancel.cancel();
        this._coverCancel?.cancel();
        this._timers.clear();
        Gio.DBus.session.signal_unsubscribe(this._nameId);
        for (const player of this._players.values()) {
            player.disconnectAll();
            if (player._mprisProxy && player._playerProxy)
                player._close();
        }
        this._players.clear();
        this.current = this._picked = this.cover = null;
        this.disconnectAll();
    }
}
