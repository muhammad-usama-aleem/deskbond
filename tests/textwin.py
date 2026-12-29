#!/usr/bin/python3
"""A window with a text box: textwin.py TITLE X Y. Prints its text on every change, and each Escape it gets."""
import sys, gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk
w = Gtk.Window(title=sys.argv[1]); w.set_default_size(260, 160); w.move(int(sys.argv[2]), int(sys.argv[3]))
t = Gtk.TextView(); w.add(t); b = t.get_buffer()
b.connect("changed", lambda *_: print("TEXT", repr(b.get_text(*b.get_bounds(), True)), flush=True))
w.connect("key-press-event", lambda _w, e: print("KEY", e.keyval, flush=True) if e.keyval == 0xff1b else None)
t.connect("button-press-event", lambda _w, e: print("PRESS", int(e.x_root), int(e.y_root), flush=True))
w.connect("focus-in-event", lambda *_: print("FOCUS IN", flush=True)); w.connect("focus-out-event", lambda *_: print("FOCUS OUT", flush=True))
if len(sys.argv) > 4: w.fullscreen()
w.show_all(); Gtk.main()
