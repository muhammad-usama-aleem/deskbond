#!/usr/bin/python3
"""Stand-ins for the system services, on the hidden desktop's own "system" bus: UPower's battery.
org.test.Fakes.Battery(percent, state, on_battery) changes it."""
import gi
from gi.repository import Gio, GLib

DEVICE = """<node><interface name='org.freedesktop.UPower.Device'>
<property name='Type' type='u' access='read'/><property name='State' type='u' access='read'/>
<property name='Percentage' type='d' access='read'/><property name='IsPresent' type='b' access='read'/>
<property name='TimeToEmpty' type='x' access='read'/><property name='TimeToFull' type='x' access='read'/>
<property name='IconName' type='s' access='read'/></interface></node>"""
POWER = """<node><interface name='org.freedesktop.UPower'><property name='OnBattery' type='b' access='read'/>
<method name='EnumerateDevices'><arg type='ao' direction='out'/></method>
<method name='GetDisplayDevice'><arg type='o' direction='out'/></method></interface></node>"""
TEST = """<node><interface name='org.test.Fakes'><method name='Battery'>
<arg type='d' direction='in'/><arg type='u' direction='in'/><arg type='b' direction='in'/></method></interface></node>"""
DISPLAY_DEVICE = "/org/freedesktop/UPower/devices/DisplayDevice"
state = {"Type": ("u", 2), "State": ("u", 4), "Percentage": ("d", 84.0), "IsPresent": ("b", True),
         "TimeToEmpty": ("x", 0), "TimeToFull": ("x", 0), "IconName": ("s", "battery-good-symbolic")}
power = {"OnBattery": ("b", False)}
bus = Gio.bus_get_sync(Gio.BusType.SYSTEM)


def changed(path, iface, values):
    bus.emit_signal(None, path, "org.freedesktop.DBus.Properties", "PropertiesChanged", GLib.Variant(
        "(sa{sv}as)", (iface, {k: GLib.Variant(*v) for k, v in values.items()}, [])))


def on_call(_c, _s, _p, _i, method, params, inv):
    if method == "EnumerateDevices":
        inv.return_value(GLib.Variant("(ao)", ([],)))
    elif method == "GetDisplayDevice":
        inv.return_value(GLib.Variant("(o)", (DISPLAY_DEVICE,)))
    elif method == "Battery":
        percent, st, on = params.unpack()
        state["Percentage"], state["State"], power["OnBattery"] = ("d", percent), ("u", st), ("b", on)
        changed(DISPLAY_DEVICE, "org.freedesktop.UPower.Device", {k: state[k] for k in ("Percentage", "State")})
        changed("/org/freedesktop/UPower", "org.freedesktop.UPower", power)
        inv.return_value(None)


def register(path, xml, props):
    bus.register_object(path, Gio.DBusNodeInfo.new_for_xml(xml).interfaces[0], on_call,
                        lambda _c, _s, _p, _i, prop: GLib.Variant(*props[prop]), None)


register(DISPLAY_DEVICE, DEVICE, state)
register("/org/freedesktop/UPower", POWER, power)
register("/org/test/Fakes", TEST, {})
for name in ("org.freedesktop.UPower", "org.test.Fakes"):
    Gio.bus_own_name_on_connection(bus, name, Gio.BusNameOwnerFlags.NONE, None, None)
GLib.MainLoop().run()
