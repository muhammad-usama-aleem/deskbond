#!/bin/bash
# Installs Deskbond for this user (no root). Run it again to update; your settings and switches are kept.
#   ./install.sh                asks its questions
#   ./install.sh --yes [--here NAME] [--peer NAME] [--ssh-host HOST] [--side left|right|top|bottom]
#                [--city NAME --lat N --lon N]     asks nothing; what isn't given keeps its value
#   --captions   also set up live captions (NVIDIA card; takes about 6 GB of disk)
#   --phone      also install Deskbond Phone (calls and messages of an Android phone, over adb)
#   --no-peer    leave the other laptop alone, even if there is an ssh host
# Separate steps, only if you want them: deskflow/build.sh --install, sudo lights-driver/install.sh
set -euo pipefail
SRC=$(dirname "$(readlink -f "$0")"); DATA=${XDG_DATA_HOME:-$HOME/.local/share}; CONF=${XDG_CONFIG_HOME:-$HOME/.config}
ROOT=$HOME/.local/share/deskbond; EXT=$DATA/gnome-shell/extensions; UNITS=$CONF/systemd/user; APPS=$DATA/applications
PARTS=(hub clipsync second-screen phone bin); ADDONS=(island look spotlight startup widgets)
SERVER=org.deskflow.deskflow; say() { printf '%s\n' "$@"; }; die() { say "$*" >&2; exit 1; }
copy() { rm -rf "$2.new"; mkdir -p "$(dirname "$2")"; cp -r "$1" "$2.new"; rm -rf "$2"; mv "$2.new" "$2"; }

if [ "${1:-}" = --other-laptop ]; then  # run by the main laptop's installer, on the other one
  for p in "${PARTS[@]}"; do copy "$SRC/$p" "$ROOT/$p"; done
  mkdir -p "$CONF/deskbond"; cp "$SRC/config.json" "$CONF/deskbond/config.json"
  missing=(); for p in python3-gi python3-gi-cairo gir1.2-gtk-3.0 gir1.2-gst-plugins-base-1.0 gstreamer1.0-plugins-base gstreamer1.0-plugins-good gstreamer1.0-x xinput x11-xserver-utils pulseaudio-utils; do dpkg-query -W -f='${Status}' $p 2>/dev/null | grep -q "ok installed" || missing+=($p); done
  [ ! -f "$SRC/captions" ] || DBUS_SESSION_BUS_ADDRESS=${DBUS_SESSION_BUS_ADDRESS:-unix:path=/run/user/$(id -u)/bus} "$ROOT/bin/captions-shortcut" on || say "Couldn't set the captions shortcut on the other laptop"
  [ ${#missing[@]} = 0 ] || say "On the other laptop, also run: sudo apt install ${missing[*]}"
  exit 0
fi

YES=; CAPTIONS=; PHONE=; NOPEER=; declare -A SET=()
while [ $# -gt 0 ]; do case $1 in
  --yes) YES=1;; --captions) CAPTIONS=1;; --phone) PHONE=1;; --no-peer) NOPEER=1;;
  --here|--peer|--ssh-host|--side|--city|--lat|--lon) [ $# -ge 2 ] || die "$1 needs a value"; SET[$1]=$2; shift;;
  -h|--help) sed -n '2,/^set /{/^set /d;s/^# \{0,1\}//;p}' "$0"; exit 0;; *) die "unknown option: $1 (see --help)";; esac; shift; done

[ "$(id -u)" != 0 ] || die "Run this as yourself, not with sudo."
[ "$SRC" != "$ROOT" ] || die "Run this from the folder you downloaded, not from $ROOT."
command -v gnome-shell >/dev/null || die "Deskbond needs GNOME (made for GNOME 46 on Ubuntu 24.04)."
V=$(gnome-shell --version | grep -oE '[0-9]+' | head -1); [ "$V" = 46 ] || die "Deskbond's add-ons are for GNOME 46; this is GNOME $V."
[ "${XDG_SESSION_TYPE:-x11}" != wayland ] || die "Deskbond needs an X11 session: on the login screen, pick your name, then the gear, then “Ubuntu on Xorg”."
missing=(); for p in python3-gi python3-gi-cairo python3-pil gir1.2-gtk-3.0 gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-wnck-3.0 gir1.2-gst-plugins-base-1.0 \
  gstreamer1.0-plugins-base gstreamer1.0-plugins-good gstreamer1.0-libav gstreamer1.0-x gstreamer1.0-gl gstreamer1.0-gtk3 ffmpeg xinput x11-xserver-utils pulseaudio-utils libnotify-bin netcat-openbsd openssh-client; do
  dpkg-query -W -f='${Status}' $p 2>/dev/null | grep -q "ok installed" || missing+=($p); done
[ ${#missing[@]} = 0 ] || die "First run: sudo apt install ${missing[*]}"
[ -d "$HOME/.var/app/$SERVER" ] || say "Note: Deskflow (Flatpak, $SERVER) isn't set up here yet. Sharing the mouse and Deskbond's switches window need it."

# ---- the settings ----
had() { /usr/bin/python3 -I "$SRC/hub/config.py" "$1"; }
ask() { # ask OPTION "question" "current value"
  [ -z "$YES" ] || return 0; [ -z "${SET[$1]+x}" ] || return 0; local a; read -rp "$2${3:+ [$3]}: " a; [ -z "$a" ] || SET[$1]=$a; }
ask --here "What is this laptop called?" "$(had here)"
ask --peer "What is the other laptop called?" "$(had peer)"
ask --ssh-host "How does ssh reach it (host name; empty: not now)?" "$(had ssh_host)"
ask --side "Which side of this laptop is it on (left, right, top, bottom)?" "$(had peer_side)"
ask --city "Your city, for weather and sunrise (empty: none)?" "$(had city)"
if [ -n "${SET[--city]:-}" ]; then ask --lat "Its latitude, like 52.52?" ""; ask --lon "Its longitude, like 13.40?" ""; fi
mkdir -p "$CONF/deskbond" "$ROOT"
/usr/bin/python3 -I - "$SRC/hub" "$ROOT/other.json" "${SET[--here]-}" "${SET[--peer]-}" "${SET[--ssh-host]-}" "${SET[--side]-}" "${SET[--city]-}" "${SET[--lat]-}" "${SET[--lon]-}" <<'PY'
import json, os, sys
sys.path.insert(0, sys.argv[1]); import config
try: saved = json.load(open(config.PATH, encoding="utf-8"))
except FileNotFoundError: saved = {}
except ValueError as e: sys.exit(f"{config.PATH} is damaged, fix or remove it first: {e}")
if not isinstance(saved, dict): sys.exit(f"{config.PATH} is damaged, fix or remove it first")
for key, text in zip(("here", "peer", "ssh_host", "peer_side", "city", "latitude", "longitude"), sys.argv[3:]):
    if not text: continue
    try: value = float(text) if key in ("latitude", "longitude") else text
    except ValueError: value = text
    if not config.VALID[key](value): sys.exit(f"That doesn't work as {key}: {text!r}")
    saved[key] = value
now = {**config.DEFAULTS, **saved}
saved.setdefault("here", now["here"]); saved.setdefault("peer", now["peer"])
def write(path, data):
    with open(path + ".new", "w", encoding="utf-8") as f: json.dump(data, f, indent=2, ensure_ascii=False); f.write("\n")
    os.replace(path + ".new", path)
write(config.PATH, saved)
write(sys.argv[2], {"here": now["peer"], "peer": now["here"], "peer_side": config.SIDES[now["peer_side"]], "disabled": now["disabled"]})
PY
name=$(had peer)

# ---- this laptop ----
systemctl --user stop deskbond.service deskbond-clipsync.service 2>/dev/null || true
for p in "${PARTS[@]}"; do [ $p = hub ] && [ -d "$ROOT/hub/venv" ] && mv "$ROOT/hub/venv" "$ROOT/venv.keep"; copy "$SRC/$p" "$ROOT/$p"; [ ! -d "$ROOT/venv.keep" ] || mv "$ROOT/venv.keep" "$ROOT/hub/venv"; done
for a in "${ADDONS[@]}"; do copy "$SRC/extensions/$a@deskbond" "$EXT/$a@deskbond"; done
mkdir -p "$UNITS" "$APPS" "$HOME/.var/app/$SERVER/config/Deskflow"
cp "$SRC"/systemd/deskbond*.service "$UNITS/"
rm -f "$APPS"/{deskbond-,local.deskbond.}*.desktop
launcher() { /usr/bin/python3 -I -c 'import sys; t = open(sys.argv[1], encoding="utf-8").read(); print(t.replace("@ROOT@", sys.argv[2]).replace("@PEER@", sys.argv[3]), end="")' "$SRC/applications/$1.desktop" "$ROOT" "$name" > "$APPS/$1.desktop"; }
launcher deskbond-phone-mirror; [ ! -d /sys/devices/platform/omen-lights ] || launcher local.deskbond.Lights
[ -z "$PHONE" ] || { launcher local.deskbond.Phone; launcher deskbond-tel; }
host=$(had ssh_host); [ -z "$host" ] || { launcher deskbond-peer-screen; launcher deskbond-unstick; }
command -v update-desktop-database >/dev/null && update-desktop-database -q "$APPS" || true

if [ -n "$CAPTIONS" ]; then
  say "Setting up live captions…"; [ -d "$ROOT/hub/venv" ] || python3 -m venv "$ROOT/hub/venv" || die "First run: sudo apt install python3-venv"
  "$ROOT/hub/venv/bin/pip" install -q "faster-whisper>=1.2,<2" nvidia-cublas-cu12 "nvidia-cudnn-cu12>=9,<10"
  "$ROOT/hub/venv/bin/python" -c 'from faster_whisper import download_model; download_model("large-v3")'
fi
[ ! -d "$ROOT/hub/venv" ] || { "$ROOT/bin/captions-shortcut" on; touch "$ROOT/captions"; }

# ---- the other laptop ----
if [ -n "$host" ] && [ -z "$NOPEER" ]; then
  say "Installing on $name…"
  if T=$(ssh -o ConnectTimeout=10 "$host" 'mktemp -d'); then
    tar -C "$SRC" -c --exclude=__pycache__ install.sh applications "${PARTS[@]}" -C "$ROOT" --transform 's/^other\.json$/config.json/' other.json $([ ! -f "$ROOT/captions" ] || echo captions) | ssh "$host" "tar -x -C '$T' && bash '$T/install.sh' --other-laptop; s=\$?; rm -rf '$T'; exit \$s"
  else say "Couldn't reach $name over ssh (try: ssh $host). Run this again once that works."; fi
fi
rm -f "$ROOT/other.json" "$ROOT/captions"

systemctl --user daemon-reload; systemctl --user enable -q deskbond.service; systemctl --user restart deskbond.service
if [ -n "$host" ]; then systemctl --user enable -q deskbond-clipsync.service; systemctl --user restart deskbond-clipsync.service
else systemctl --user disable -q deskbond-clipsync.service 2>/dev/null || true; fi
say "" "Deskbond is installed. Everything that changes how your desktop looks starts switched off." \
  "1. Press Alt+F2, type r and press Enter, so GNOME finds the new add-ons (or log out and in)." \
  "2. The switches are in Deskbond's Extras window, which comes with our Deskflow build: deskflow/build.sh --install" \
  "   Without it, edit ~/.var/app/$SERVER/config/Deskflow/extras.json (names of the switches: docs/switches.md)."
