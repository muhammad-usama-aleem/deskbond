#!/bin/bash
# Restart the dev Deskflow on the hidden desktop and open its Extras window (source desk.sh env first).
HERE=$(cd "$(dirname "$0")" && pwd)
[ -f $DESK/deskflow.pid ] && kill $(cat $DESK/deskflow.pid) 2>/dev/null && sleep 1
("$HERE/deskflow-dev.sh" "$@" > $DESK/deskflow.log 2>&1 & echo $! >> $DESK/pids; echo $! > $DESK/deskflow.pid)
for i in $(seq 60); do W=$(xdotool search --name "^Deskbond" 2>/dev/null | head -1); [ -n "$W" ] && break; sleep 0.2; done
sleep 1; xdotool windowactivate --sync $W 2>/dev/null; sleep 0.4; xdotool key alt+x; sleep 0.5; xdotool key Up Return
for i in $(seq 30); do E=$(xdotool search --name "^Extras$" 2>/dev/null | head -1); [ -n "$E" ] && break; sleep 0.2; done
sleep 0.8; echo "$E"
