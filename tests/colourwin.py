#!/usr/bin/python3
"""A full-screen window in three bands, for screen sync: colourwin.py LEFT MIDDLE RIGHT (hex colours)."""
import sys, gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk
bands = [tuple(int(c[i:i + 2], 16) / 255 for i in (0, 2, 4)) for c in sys.argv[1:4]]
w = Gtk.Window(title="colours"); a = Gtk.DrawingArea(); w.add(a)
def draw(_a, cr):
    width, height = a.get_allocated_width(), a.get_allocated_height()
    for i, (r, g, b) in enumerate(bands):
        cr.set_source_rgb(r, g, b); cr.rectangle(width * i / 3, 0, width / 3 + 1, height); cr.fill()
a.connect("draw", draw); w.fullscreen(); w.show_all(); Gtk.main()
