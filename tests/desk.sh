#!/bin/bash
# A hidden desktop for testing: real GNOME Shell on Xvfb, with its own home folder, runtime folder
# and message buses. Nothing here reaches the user's session.
#   desk.sh start | stop | env      (then: source <(desk.sh env))
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
N=${DESK_DISPLAY:-93}
W=${DESK_ROOT:-/tmp/island-desk-$N}
case "${1:-}" in
env)
  cat <<E
export HOME=$W/home XDG_RUNTIME_DIR=$W/run XDG_CONFIG_HOME=$W/home/.config XDG_DATA_HOME=$W/home/.local/share
export XDG_STATE_HOME=$W/home/.local/state XDG_CACHE_HOME=$W/home/.cache DISPLAY=:$N GSETTINGS_BACKEND=${DESK_BACKEND:-keyfile}
export DBUS_SESSION_BUS_ADDRESS=unix:path=$W/run/bus DBUS_SYSTEM_BUS_ADDRESS=unix:path=$W/system_bus
export LIBGL_ALWAYS_SOFTWARE=1 GNOME_SHELL_SESSION_MODE=ubuntu XDG_CURRENT_DESKTOP=ubuntu:GNOME XDG_SESSION_TYPE=x11
export DESKBOND_CONFIG=$HERE/config.json EXTRAS_LIGHTS=$W/omen-lights
export NO_AT_BRIDGE=1 GTK_A11Y=none TZ=Etc/GMT-5 LANG=en_US.UTF-8 DESK=$W PULSE_SERVER=unix:$W/no-pulse
unset WAYLAND_DISPLAY XAUTHORITY SESSION_MANAGER INVOCATION_ID JOURNAL_STREAM
E
  ;;
stop)
  [ -f $W/pids ] && tac $W/pids | while read -r p; do kill $p 2>/dev/null; done
  sleep 0.7
  [ -f $W/pids ] && while read -r p; do kill -9 $p 2>/dev/null; done < $W/pids
  # Services the private bus started: they all carry our runtime folder in their environment.
  for e in /proc/[0-9]*/environ; do
    if [ -r $e ] && tr '\0' '\n' 2>/dev/null < $e | grep -qx "XDG_RUNTIME_DIR=$W/run"; then p=${e#/proc/}; kill -9 ${p%/environ} 2>/dev/null; fi
  done
  rm -rf "$W"
  ;;
start)
  "$0" stop 2>/dev/null
  mkdir -p $W/run $W/home/{.config,.cache,Pictures,Downloads,Desktop} $W/home/.local/{state,share/gnome-shell/extensions}; chmod 700 $W/run
  source <("$0" env)
  ln -sfn "$HERE/../extensions/island@deskbond" "$HOME/.local/share/gnome-shell/extensions/island@deskbond"
  ln -sfn "$HERE/../extensions/look@deskbond" "$HOME/.local/share/gnome-shell/extensions/look@deskbond"
  # the reviewed copy (v80, schemas compiled); not enabled: the desktop colours switch it on while frosted
  [ -d "$HERE/addons/blur-my-shell" ] && ln -sfn "$HERE/addons/blur-my-shell" "$HOME/.local/share/gnome-shell/extensions/blur-my-shell@aunetx"
  ln -sfn "$HERE/../extensions/spotlight@deskbond" "$HOME/.local/share/gnome-shell/extensions/spotlight@deskbond"
  ln -sfn "$HERE/../extensions/widgets@deskbond" "$HOME/.local/share/gnome-shell/extensions/widgets@deskbond"
  ln -sfn "$HERE/../extensions/startup@deskbond" "$HOME/.local/share/gnome-shell/extensions/startup@deskbond"
  # the reviewed copy (v25); not enabled: the touchpad gestures switch turns it on
  [ -d "$HERE/addons/x11gestures" ] && ln -sfn "$HERE/addons/x11gestures" "$HOME/.local/share/gnome-shell/extensions/x11gestures@joseexposito.github.io"
  # the reviewed copies (magic lamp v25, windows effect v29); not enabled: the window effects switches turn them on
  [ -d "$HERE/addons/magic-lamp" ] && ln -sfn "$HERE/addons/magic-lamp" "$HOME/.local/share/gnome-shell/extensions/compiz-alike-magic-lamp-effect@hermes83.github.com"
  [ -d "$HERE/addons/wobbly" ] && ln -sfn "$HERE/addons/wobbly" "$HOME/.local/share/gnome-shell/extensions/compiz-windows-effect@hermes83.github.com"
  cat > $W/system.conf <<E
<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN" "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<busconfig><type>system</type><listen>unix:path=$W/system_bus</listen><policy context="default">
<allow user="*"/><allow own="*"/><allow send_type="method_call"/><allow send_destination="*" eavesdrop="true"/><allow eavesdrop="true"/></policy></busconfig>
E
  Xvfb :$N -screen 0 1920x1080x24 -nolisten tcp >$W/xvfb.log 2>&1 & echo $! >> $W/pids
  dbus-daemon --config-file=$W/system.conf --nofork >$W/sysbus.log 2>&1 & echo $! >> $W/pids
  dbus-daemon --session --address=unix:path=$W/run/bus --nofork >$W/bus.log 2>&1 & echo $! >> $W/pids
  for i in $(seq 50); do [ -S $W/run/bus ] && [ -S $W/system_bus ] && xdpyinfo >/dev/null 2>&1 && break; sleep 0.1; done
  /usr/bin/python3 -I "$HERE/fakes.py" >$W/fakes.log 2>&1 & echo $! >> $W/pids
  gsettings set org.gnome.shell welcome-dialog-last-shown-version '99'
  gsettings set org.gnome.desktop.interface color-scheme prefer-dark
  gsettings set org.gnome.desktop.interface gtk-theme Yaru-magenta-dark
  gsettings set org.gnome.desktop.interface clock-format 24h
  sleep 0.5
  ${DESK_SHELL:-gnome-shell --x11 --unsafe-mode} >$W/shell.log 2>&1 & echo $! >> $W/pids; echo $! > $W/shell.pid
  for i in $(seq 150); do
    gdbus call --session -d org.gnome.Shell -o /org/gnome/Shell -m org.gnome.Shell.Eval 'Main.layoutManager._startingUp' 2>/dev/null | grep -q "'false'" && { echo "up after $i tries"; exit 0; }
    sleep 0.2
  done
  echo "GNOME Shell didn't start"; tail -20 $W/shell.log; exit 1
  ;;
esac
