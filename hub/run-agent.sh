#!/bin/sh
# Started over SSH by the main laptop's deskbond service: join the logged-in desktop session and
# run the other laptop's side of Deskbond (live captions: records what this laptop plays).
eval "$(systemctl --user show-environment | grep -E '^(DISPLAY|XAUTHORITY|DBUS_SESSION_BUS_ADDRESS)=' | sed 's/^/export /')"
exec /usr/bin/python3 -I "$(dirname "$(readlink -f "$0")")/extras.py" --agent
