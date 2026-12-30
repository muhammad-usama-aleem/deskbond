#!/bin/bash
# Restart the dev Deskflow on the hidden desktop and give its window's number (source desk.sh env first).
HERE=$(cd "$(dirname "$0")" && pwd)
[ -f $DESK/deskflow.pid ] && kill $(cat $DESK/deskflow.pid) 2>/dev/null && sleep 1
("$HERE/deskflow-dev.sh" "$@" > $DESK/deskflow.log 2>&1 & echo $! >> $DESK/pids; echo $! > $DESK/deskflow.pid)
for i in $(seq 60); do W=$(xdotool search --name "^Deskbond" 2>/dev/null | head -1); [ -n "$W" ] && break; sleep 0.2; done
sleep 1.2; xdotool windowactivate --sync $W 2>/dev/null; sleep 0.4; echo "$W"
