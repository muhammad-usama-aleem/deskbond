#!/usr/bin/python3
"""A stand-in for Touchégg's daemon, for the tests: it listens where the real one does (the abstract socket
"touchegg", only free while Touchégg isn't installed) and, for each line on stdin like "swipe up 3 [percent]", sends a
whole swipe to every client, as the real daemon sends a finger swipe on the touchpad. Prints READY or BUSY."""
import sys, threading
from gi.repository import Gio, GLib

PATH, IFACE = "/io/github/joseexposito/Touchegg", "io.github.joseexposito.Touchegg"
DIRS = {"up": 1, "down": 2, "left": 3, "right": 4}
clients = []


def on_new(_server, conn):
    clients.append(conn)
    conn.connect("closed", lambda c, *_: clients.remove(c) if c in clients else None)
    print(f"CLIENT {len(clients)}", flush=True)
    return True


def emit(name, direction, percent, fingers):
    for conn in list(clients):
        try:
            conn.emit_signal(None, PATH, IFACE, name, GLib.Variant("(uudiut)", (1, direction, percent, fingers, 1, 0)))
        except GLib.Error:
            pass


def swipe(direction, fingers, travel=60.0):
    steps = [0.0] + [p * travel / 20 for p in range(1, 21)]  # % of the pad: 60 is an ordinary swipe (a long fast one reaches the app grid)
    emit("OnGestureBegin", direction, 0.0, fingers)
    i = [1]
    def step():
        if i[0] < len(steps):
            emit("OnGestureUpdate", direction, steps[i[0]], fingers); i[0] += 1
            return True
        emit("OnGestureEnd", direction, steps[-1], fingers)
        print("SWIPED", flush=True)
        return False
    GLib.timeout_add(40, step)  # 0.8 s for the whole swipe: an unhurried hand


try:
    server = Gio.DBusServer.new_sync("unix:abstract=touchegg", Gio.DBusServerFlags.NONE, Gio.dbus_generate_guid(), None, None)
except GLib.Error as e:
    print(f"BUSY {e.message}", flush=True)
    sys.exit(0)
server.connect("new-connection", on_new)
server.start()
print("READY", flush=True)
loop = GLib.MainLoop()


def read():
    for line in sys.stdin:
        parts = line.split()
        if len(parts) in (3, 4) and parts[0] == "swipe" and parts[1] in DIRS:
            GLib.idle_add(swipe, DIRS[parts[1]], int(parts[2]), float(parts[3]) if len(parts) == 4 else 60.0)
    GLib.idle_add(loop.quit)


threading.Thread(target=read, daemon=True).start()
loop.run()
