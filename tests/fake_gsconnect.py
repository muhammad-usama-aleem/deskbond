#!/usr/bin/python3
"""A stand-in for GSConnect's service, for the tests: one paired phone at a device path, as GSConnect 57 offers it
(an object manager, the Device interface, and org.gtk.Actions with battery, ring, clipboardPush and shareFile).
Each Activate is printed as "ACTIVATE name [parameter]". Lines on stdin change it: "connected true|false",
"battery LEVEL CHARGING", "name NEW NAME", "unpair". Prints READY."""
import sys, threading
from gi.repository import Gio, GLib

NAME, ROOT = "org.gnome.Shell.Extensions.GSConnect", "/org/gnome/Shell/Extensions/GSConnect"
PATH = f"{ROOT}/Device/test_phone"
DEVICE = "org.gnome.Shell.Extensions.GSConnect.Device"
XML = f"""<node>
  <interface name="org.freedesktop.DBus.ObjectManager">
    <method name="GetManagedObjects"><arg type="a{{oa{{sa{{sv}}}}}}" direction="out"/></method>
    <signal name="InterfacesAdded"><arg type="o"/><arg type="a{{sa{{sv}}}}"/></signal>
    <signal name="InterfacesRemoved"><arg type="o"/><arg type="as"/></signal>
  </interface>
</node>"""
DEV_XML = f"""<node>
  <interface name="{DEVICE}">
    <property name="Name" type="s" access="read"/><property name="Connected" type="b" access="read"/>
    <property name="Paired" type="b" access="read"/>
  </interface>
  <interface name="org.gtk.Actions">
    <method name="Describe"><arg type="s" direction="in"/><arg type="(bgav)" direction="out"/></method>
    <method name="Activate"><arg type="s" direction="in"/><arg type="av" direction="in"/><arg type="a{{sv}}" direction="in"/></method>
    <signal name="Changed"><arg type="as"/><arg type="a{{sb}}"/><arg type="a{{sv}}"/><arg type="a{{s(bgav)}}"/></signal>
  </interface>
</node>"""
state = {"name": "Test Phone 12", "connected": True, "paired": True, "battery": (False, "battery-good-symbolic", 76, 0)}
conn = [None]


def props():
    return {"Name": GLib.Variant("s", state["name"]), "Connected": GLib.Variant("b", state["connected"]),
            "Paired": GLib.Variant("b", state["paired"])}


def on_root(_c, _s, _p, _i, method, _params, inv):
    objects = {PATH: {DEVICE: props()}} if state["paired"] else {}
    inv.return_value(GLib.Variant("(a{oa{sa{sv}}})", (objects,)))


def on_device(_c, _s, _p, iface, method, params, inv):
    if method == "Describe":
        name = params.unpack()[0]
        if name == "battery":
            inv.return_value(GLib.Variant("((bgav))", ((True, "(bsii)", [GLib.Variant("(bsii)", state["battery"])]),)))
        else:
            inv.return_value(GLib.Variant("((bgav))", ((True, "", []),)))
    elif method == "Activate":
        name, param, _ = params.unpack()
        print("ACTIVATE", name, *[str(p) for p in param], flush=True)
        inv.return_value(None)


def get_prop(_c, _s, _p, _i, prop):
    return props()[prop]


def emit_props(changed):
    conn[0].emit_signal(None, PATH, "org.freedesktop.DBus.Properties", "PropertiesChanged",
                        GLib.Variant("(sa{sv}as)", (DEVICE, {k: props()[k] for k in changed}, [])))


def command(line):
    parts = line.split()
    if not parts:
        return
    if parts[0] == "connected":
        state["connected"] = parts[1] == "true"; emit_props(["Connected"])
    elif parts[0] == "battery":
        state["battery"] = (parts[2] == "true", "battery-symbolic", int(parts[1]), 0)
        conn[0].emit_signal(None, PATH, "org.gtk.Actions", "Changed",
                            GLib.Variant("(asa{sb}a{sv}a{s(bgav)})", ([], {}, {"battery": GLib.Variant("(bsii)", state["battery"])}, {})))
    elif parts[0] == "name":
        state["name"] = " ".join(parts[1:]); emit_props(["Name"])
    elif parts[0] == "unpair":
        state["paired"] = False
        conn[0].emit_signal(None, ROOT, "org.freedesktop.DBus.ObjectManager", "InterfacesRemoved",
                            GLib.Variant("(oas)", (PATH, [DEVICE])))
    print("DONE", line.strip(), flush=True)


def on_bus(c, _name):
    conn[0] = c
    c.register_object(ROOT, Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0], on_root, None, None)
    for iface in Gio.DBusNodeInfo.new_for_xml(DEV_XML).interfaces:
        c.register_object(PATH, iface, on_device, get_prop, None)


loop = GLib.MainLoop()
Gio.bus_own_name(Gio.BusType.SESSION, NAME, Gio.BusNameOwnerFlags.NONE, on_bus, lambda *_: print("READY", flush=True),
                 lambda *_: loop.quit())


def read():
    for line in sys.stdin:
        GLib.idle_add(lambda l=line: command(l) or False)
    GLib.idle_add(loop.quit)


threading.Thread(target=read, daemon=True).start()
loop.run()
