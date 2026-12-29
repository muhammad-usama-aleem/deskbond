#!/usr/bin/python3
"""Top-bar icon for Deskbond Phone (GTK3 process, AppIndicator)."""
import os, subprocess, gi
gi.require_version("Gtk", "3.0"); gi.require_version("AyatanaAppIndicator3", "0.1")
from gi.repository import GLib, Gtk, AyatanaAppIndicator3 as AI
PARENT = os.getppid()
def act(name): return lambda *_: subprocess.Popen(["gapplication", "action", "local.deskbond.Phone", name])
ind = AI.Indicator.new("deskbond-phone", "phone-symbolic", AI.IndicatorCategory.COMMUNICATIONS)
ind.set_status(AI.IndicatorStatus.ACTIVE)
m = Gtk.Menu()
for label, name in [("Open Deskbond Phone", "show"), (None, None), ("Answer call", "answer"), ("Hang up", "hangup"), (None, None), ("Quit", "quit")]:
    i = Gtk.SeparatorMenuItem() if label is None else Gtk.MenuItem(label=label)
    if label: i.connect("activate", act(name))
    m.append(i)
m.show_all(); ind.set_menu(m)
def alive():
    if os.getppid() != PARENT: Gtk.main_quit(); return False
    return True
GLib.timeout_add_seconds(5, alive)
Gtk.main()
