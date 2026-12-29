#!/bin/sh
# Started over SSH by the main laptop's clipsync service: join the logged-in desktop session and sync.
# Any arguments (e.g. --drag-edge right) are passed on to clipsync.
eval "$(systemctl --user show-environment | grep -E '^(DISPLAY|XAUTHORITY|DBUS_SESSION_BUS_ADDRESS)=' | sed 's/^/export /')"
exec /usr/bin/python3 -I "$(dirname "$(readlink -f "$0")")/clipsync.py" "$@"
