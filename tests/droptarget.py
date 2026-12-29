#!/usr/bin/python3
"""A window that prints what is dropped on it, and the actions offered."""
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gdk
w = Gtk.Window(title="drop"); w.set_default_size(300, 200); w.move(1250, 650); w.add(Gtk.Label(label="drop here"))
w.drag_dest_set(Gtk.DestDefaults.ALL, [Gtk.TargetEntry.new("text/uri-list", 0, 0)], Gdk.DragAction.COPY | Gdk.DragAction.MOVE)
w.connect("drag-data-received", lambda _w, c, x, y, sel, i, t: print(sel.get_uris(), c.get_actions(), flush=True))
w.show_all(); Gtk.main()
