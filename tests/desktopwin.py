#!/usr/bin/python3
"""A stand-in for a desktop-kind window (Hidamari, the desktop icons): desktopwin.py COLOUR. Fills the screen in
one colour, under every other window, and prints each click: "PRESS x y"."""
import sys, gi
gi.require_version("Gtk", "3.0"); gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk
w = Gtk.Window(title="desktop stand-in"); w.set_type_hint(Gdk.WindowTypeHint.DESKTOP)
screen = Gdk.Screen.get_default(); w.move(0, 0); w.set_default_size(screen.get_width(), screen.get_height())
c = Gdk.RGBA(); c.parse(sys.argv[1] if len(sys.argv) > 1 else "#1e5a8a"); w.override_background_color(Gtk.StateFlags.NORMAL, c)
e = Gtk.EventBox(); w.add(e)
e.connect("button-press-event", lambda _w, ev: print("PRESS", int(ev.x_root), int(ev.y_root), flush=True))
w.show_all(); Gtk.main()
