#!/usr/bin/python3
"""A window to drag files from: dragsrc.py SECONDS URI..."""
import sys, gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gdk, GLib
w = Gtk.Window(title="src"); w.set_default_size(200, 120); w.move(200, 700); e = Gtk.EventBox(); e.add(Gtk.Label(label="files")); w.add(e)
e.drag_source_set(Gdk.ModifierType.BUTTON1_MASK, [Gtk.TargetEntry.new("text/uri-list", 0, 0)], Gdk.DragAction.COPY | Gdk.DragAction.MOVE)
e.connect("drag-data-get", lambda _w, c, sel, i, t: sel.set_uris(sys.argv[2:]))
e.connect("drag-data-delete", lambda *_: print("ASKED TO DELETE", flush=True))
e.connect("drag-begin", lambda *_: print("begin", flush=True)); e.connect("drag-end", lambda *_: print("end", flush=True))
w.show_all(); GLib.timeout_add_seconds(int(sys.argv[1]), Gtk.main_quit); Gtk.main()
