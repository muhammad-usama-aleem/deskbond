#!/bin/bash
# Takes Deskbond out again: first every switch off, so GNOME gets back what it had, then the files.
#   ./uninstall.sh [--other-laptop-too]     your settings (~/.config/deskbond) and notes are kept; --purge removes them too
# The keyboard driver and the Deskflow build have their own way back: sudo lights-driver/uninstall.sh, and
#   flatpak install --user --reinstall flathub org.deskflow.deskflow
set -euo pipefail
DATA=${XDG_DATA_HOME:-$HOME/.local/share}; CONF=${XDG_CONFIG_HOME:-$HOME/.config}; ROOT=$HOME/.local/share/deskbond; PEER=; PURGE=
for a in "$@"; do case $a in --other-laptop-too) PEER=1;; --purge) PURGE=1;; *) sed -n '2,/^set /{/^set /d;s/^# \{0,1\}//;p}' "$0"; exit 1;; esac; done
D=$HOME/.var/app/org.deskflow.deskflow/config/Deskflow
if [ -d "$ROOT/hub" ]; then
  systemctl --user start deskbond.service 2>/dev/null || true
  /usr/bin/python3 -I - "$D/extras.json" "${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/app/org.deskflow.deskflow/extras-status/extras.json" <<'PY'
import json, os, sys, time
path, status = sys.argv[1:]
try: s = json.load(open(path))
except (OSError, ValueError): s = {}
if not isinstance(s, dict): s = {}
s.update(dict.fromkeys(("smooth_screen", "fonts", "rounded_corners", "startup_desktop", "day_night_wallpaper", "clipboard_history",
                        "lights", "island", "look", "spotlight", "gestures", "effects", "widgets"), False), quicklook=True, version=1)
os.makedirs(os.path.dirname(path), exist_ok=True); open(path + ".new", "w").write(json.dumps(s, indent=4)); os.replace(path + ".new", path)
start = time.time()
while time.time() < start + 20:  # until the service has reported after our change
    try:
        if json.load(open(status))["updated"] > start + 1.5: break
    except (OSError, ValueError, KeyError): pass
    time.sleep(0.3)
else: print("Deskbond's service didn't answer: some looks may still be on")
PY
  if [ -n "$PEER" ]; then h=$(/usr/bin/python3 -I "$ROOT/hub/config.py" ssh_host); [ -z "$h" ] || ssh -o ConnectTimeout=10 "$h" "DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/\$(id -u)/bus .local/share/deskbond/bin/captions-shortcut off; rm -rf .local/share/deskbond .cache/clipsync${PURGE:+ .config/deskbond}" || echo "Couldn't reach the other laptop"; fi
fi
systemctl --user disable -q --now deskbond.service deskbond-clipsync.service 2>/dev/null || true
[ ! -x "$ROOT/bin/captions-shortcut" ] || "$ROOT/bin/captions-shortcut" off || true
rm -f "$CONF"/systemd/user/deskbond{,-clipsync}.service "$DATA"/applications/{deskbond-,local.deskbond.}*.desktop "$CONF/autostart/local.deskbond.Phone.desktop" "$D/extras-catalog.json"
systemctl --user daemon-reload || true; systemctl --user reset-failed "deskbond*" 2>/dev/null || true
for a in island look spotlight startup widgets; do rm -rf "${DATA:?}/gnome-shell/extensions/$a@deskbond"; done
rm -rf "$ROOT" "$HOME/.cache/clipsync"  # only copies of files that were on the clipboard
[ -z "$PURGE" ] || rm -rf "$CONF/deskbond" "${XDG_STATE_HOME:-$HOME/.local/state}/deskbond" "$D/extras.json"
echo "Deskbond is gone. Press Alt+F2, type r and press Enter to let GNOME forget its add-ons."
