#!/usr/bin/python3
"""Quick Look switched off: started by D-Bus in place of GNOME's previewer (gnome-sushi), it answers Files and the
desktop icons as the previewer would, and shows nothing. It goes away by itself after a few quiet seconds, or at
once when told to close while Quick Look is being switched back on (mactouch.py). A previewer that can't be
started at all would make the desktop icons try again every second, forever."""
import sys

from gi.repository import Gio, GLib

NAME, PATH = "org.gnome.NautilusPreviewer", "/org/gnome/NautilusPreviewer"
IDLE = 10  # seconds
XML = """<node>
  <interface name="org.gnome.NautilusPreviewer">
    <method name="ShowFile"><arg type="s" direction="in"/><arg type="i" direction="in"/><arg type="b" direction="in"/></method>
    <method name="Close"/>
    <signal name="SelectionEvent"><arg type="u"/></signal>
  </interface>
  <interface name="org.gnome.NautilusPreviewer2">
    <method name="ShowFile"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="b" direction="in"/></method>
    <method name="Close"/>
    <property name="Visible" type="b" access="read"/>
    <signal name="SelectionEvent"><arg type="u"/></signal>
  </interface>
</node>"""
loop = GLib.MainLoop()
timer = [0]


def quiet_later():
    if timer[0]:
        GLib.source_remove(timer[0])
    timer[0] = GLib.timeout_add_seconds(IDLE, loop.quit)


def on_call(_conn, _sender, _path, _iface, method, _params, invocation):
    invocation.return_value(None)
    if method == "Close":
        GLib.idle_add(loop.quit)  # Quick Look may be coming back on: make room for the real previewer
    else:
        quiet_later()


def on_property(*_args):
    return GLib.Variant("b", False)


def on_bus(conn, _name):
    for iface in Gio.DBusNodeInfo.new_for_xml(XML).interfaces:
        conn.register_object(PATH, iface, on_call, on_property, None)


Gio.bus_own_name(Gio.BusType.SESSION, NAME, Gio.BusNameOwnerFlags.NONE, on_bus, None, lambda *_: loop.quit())
quiet_later()
loop.run()
sys.exit(0)
