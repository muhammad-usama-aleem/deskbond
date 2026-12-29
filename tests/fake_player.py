#!/usr/bin/python3
"""A music player for the hidden desktop: fake_player.py NAME. Driven over org.test.Player.Set(json):
title, artists, art, length (s), position (s), status, trackid, next, previous. Prints what it is asked to do."""
import json, sys, time
from gi.repository import Gio, GLib
NAME = sys.argv[1]
XML = """<node><interface name='org.mpris.MediaPlayer2'><property name='Identity' type='s' access='read'/><property name='DesktopEntry' type='s' access='read'/>
<property name='CanRaise' type='b' access='read'/><method name='Raise'/></interface>
<interface name='org.mpris.MediaPlayer2.Player'><method name='PlayPause'/><method name='Next'/><method name='Previous'/>
<method name='SetPosition'><arg type='o' direction='in'/><arg type='x' direction='in'/></method>
<property name='PlaybackStatus' type='s' access='read'/><property name='Metadata' type='a{sv}' access='read'/><property name='Position' type='x' access='read'/>
<property name='CanPlay' type='b' access='read'/><property name='CanGoNext' type='b' access='read'/><property name='CanGoPrevious' type='b' access='read'/></interface>
<interface name='org.test.Player'><method name='Set'><arg type='s' direction='in'/></method></interface></node>"""
s = {"title": "Song", "artists": ["Artist"], "art": "", "length": 200, "position": 10, "status": "Paused", "trackid": "/t/1", "next": True, "previous": True}
since = [time.monotonic()]
bus = Gio.bus_get_sync(Gio.BusType.SESSION)
P = "org.mpris.MediaPlayer2.Player"


def pos():
    return s["position"] + (time.monotonic() - since[0] if s["status"] == "Playing" else 0)


def prop(name):
    if name == "Metadata":
        m = {"xesam:title": GLib.Variant("s", s["title"]), "xesam:artist": GLib.Variant("as", s["artists"]), "mpris:trackid": GLib.Variant("o", s["trackid"])}
        if s["art"]: m["mpris:artUrl"] = GLib.Variant("s", s["art"])
        if s["length"]: m["mpris:length"] = GLib.Variant("x", int(s["length"] * 1e6))
        return GLib.Variant("a{sv}", m)
    return {"Identity": GLib.Variant("s", NAME.capitalize()), "DesktopEntry": GLib.Variant("s", ""), "CanRaise": GLib.Variant("b", False),
            "PlaybackStatus": GLib.Variant("s", s["status"]), "Position": GLib.Variant("x", int(pos() * 1e6)), "CanPlay": GLib.Variant("b", True),
            "CanGoNext": GLib.Variant("b", s["next"]), "CanGoPrevious": GLib.Variant("b", s["previous"])}[name]


def changed():
    bus.emit_signal(None, "/org/mpris/MediaPlayer2", "org.freedesktop.DBus.Properties", "PropertiesChanged",
                    GLib.Variant("(sa{sv}as)", (P, {k: prop(k) for k in ("PlaybackStatus", "Metadata", "CanGoNext", "CanGoPrevious")}, [])))


def call(_c, _s, _p, _i, method, params, inv):
    print(method, params.unpack(), flush=True)
    if method == "Set":
        s["position"] = pos(); since[0] = time.monotonic(); s.update(json.loads(params.unpack()[0])); changed()
    elif method == "PlayPause":
        s["position"] = pos(); since[0] = time.monotonic(); s["status"] = "Paused" if s["status"] == "Playing" else "Playing"; changed()
    elif method == "SetPosition":
        s["position"] = params.unpack()[1] / 1e6; since[0] = time.monotonic()
    inv.return_value(None)


for i in Gio.DBusNodeInfo.new_for_xml(XML).interfaces:
    bus.register_object("/org/mpris/MediaPlayer2", i, call, lambda _c, _s, _p, _i, n: prop(n), None)
Gio.bus_own_name_on_connection(bus, f"org.mpris.MediaPlayer2.{NAME}", Gio.BusNameOwnerFlags.NONE, None, None)
GLib.MainLoop().run()
