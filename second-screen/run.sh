#!/bin/sh
# Run second-screen from an SSH session, inside the desktop session (its display and D-Bus).
eval "$(systemctl --user show-environment | grep -E "^(DISPLAY|XAUTHORITY|DBUS_SESSION_BUS_ADDRESS)=" | sed "s/^/export /")"
exec /usr/bin/python3 -I "$HOME/.local/share/second-screen/second-screen.py" "$@"
