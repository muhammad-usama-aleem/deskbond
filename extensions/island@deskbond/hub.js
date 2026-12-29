// The line to the deskbond service: one JSON object per line, both ways (see island.py).
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import {EventEmitter} from 'resource:///org/gnome/shell/misc/signals.js';

const SOCKET = GLib.build_filenamev([GLib.get_user_runtime_dir(), 'deskbond-island.sock']);
const RETRY = 3;  // seconds

export class Hub extends EventEmitter {
    constructor() {
        super();
        this.connected = false;
        this._cancel = new Gio.Cancellable();
        this._queue = [];
        this._dial();
    }

    _dial() {
        new Gio.SocketClient().connect_async(Gio.UnixSocketAddress.new(SOCKET), this._cancel, (client, result) => {
            try {
                this._conn = client.connect_finish(result);
            } catch (e) {
                this._retry(e);
                return;
            }
            this._input = new Gio.DataInputStream({base_stream: this._conn.get_input_stream()});
            this._queue = [];
            this._writing = false;
            this.connected = true;
            this._read();
            this.emit('connected');
        });
    }

    _retry(error) {
        if (error?.matches?.(Gio.IOErrorEnum, Gio.IOErrorEnum.CANCELLED) || this._cancel.is_cancelled())
            return;
        this._timer = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, RETRY, () => {
            this._timer = 0;
            this._dial();
            return GLib.SOURCE_REMOVE;
        });
    }

    _lost(error) {
        if (!this._conn)
            return;
        this._conn.close_async(GLib.PRIORITY_DEFAULT, null, null);
        this._conn = null;
        this.connected = false;
        if (this._cancel.is_cancelled())
            return;
        this.emit('disconnected');
        this._retry(error);
    }

    _read() {
        const conn = this._conn;
        this._input.read_line_async(GLib.PRIORITY_DEFAULT, this._cancel, (stream, result) => {
            let line = null;
            try {
                [line] = stream.read_line_finish_utf8(result);
            } catch (e) {
                if (conn === this._conn)
                    this._lost(e);
                return;
            }
            if (conn !== this._conn)
                return;
            if (line === null) {
                this._lost(null);
                return;
            }
            this._read();
            try {
                const message = JSON.parse(line);
                this.emit(`message::${message.t}`, message);
            } catch (e) {
                logError(e, 'island: bad message from the service');
            }
        });
    }

    send(message) {
        if (!this.connected)
            return false;
        this._queue.push(new GLib.Bytes(new TextEncoder().encode(`${JSON.stringify(message)}\n`)));
        this._write();
        return true;
    }

    _write() {
        if (this._writing || !this._queue.length || !this._conn)
            return;
        this._writing = true;
        const conn = this._conn;
        const bytes = this._queue.shift();
        conn.get_output_stream().write_bytes_async(bytes, GLib.PRIORITY_DEFAULT, this._cancel, (stream, result) => {
            let n;
            try {
                n = stream.write_bytes_finish(result);
            } catch (e) {
                if (conn === this._conn)
                    this._lost(e);
                return;
            }
            if (conn !== this._conn)
                return;
            if (n < bytes.get_size())
                this._queue.unshift(bytes.new_from_bytes(n, bytes.get_size() - n));
            this._writing = false;
            this._write();
        });
    }

    destroy() {
        this._cancel.cancel();
        if (this._timer)
            GLib.source_remove(this._timer);
        this._timer = 0;
        this._conn?.close_async(GLib.PRIORITY_DEFAULT, null, null);
        this._conn = null;
        this.connected = false;
        this.disconnectAll?.();
    }
}
