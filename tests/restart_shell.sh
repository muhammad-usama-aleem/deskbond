#!/bin/bash
# Restart GNOME Shell on the hidden desktop, as Alt+F2 r does on the real one.
kill $(cat $DESK/shell.pid); sleep 0.6; kill -9 $(cat $DESK/shell.pid) 2>/dev/null
gnome-shell --x11 --unsafe-mode >>$DESK/shell.log 2>&1 & echo $! > $DESK/shell.pid; echo $! >> $DESK/pids
for i in $(seq 150); do gdbus call --session -d org.gnome.Shell -o /org/gnome/Shell -m org.gnome.Shell.Eval 'Main.layoutManager._startingUp' 2>/dev/null | grep -q "'false'" && exit 0; sleep 0.1; done; exit 1
