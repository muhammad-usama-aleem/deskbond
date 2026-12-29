#!/bin/bash
# Runs the dev build of the patched Deskflow GUI on the hidden desktop (source desk.sh env first).
# Its own config and runtime folders: never the real Deskflow's settings, core or single-instance lock.
: "${DESK:?source desk.sh env first}"; HOME_REAL=${HOME_REAL:-$(getent passwd "$(id -un)" | cut -d: -f6)}
SRC=${DESKFLOW_SRC:-$HOME_REAL/.cache/deskflow-build/state/build/deskflow-2}
CONF=$HOME/.var/app/org.deskflow.deskflow/config
mkdir -p $CONF/Deskflow
[ -f $CONF/Deskflow/Deskflow.conf ] || cat > $CONF/Deskflow/Deskflow.conf <<C
[core]
coreMode=1
[gui]
startCoreWithGui=false
autoHide=false
closeToTray=false
enableUpdateCheck=false
C
exec env HOME=$HOME_REAL XDG_DATA_HOME=$HOME_REAL/.local/share XDG_CONFIG_HOME=$HOME_REAL/.config XDG_CACHE_HOME=$HOME_REAL/.cache flatpak build --die-with-parent --bind-mount=/run/build/deskflow=$SRC --filesystem=$DESK --socket=x11 --share=network --bind-mount=/run/host/fonts=/usr/share/fonts --bind-mount=/run/host/user-fonts=$HOME_REAL/.local/share/fonts \
  --env=DISPLAY=$DISPLAY --env=XDG_CONFIG_HOME=$CONF --env=XDG_RUNTIME_DIR=$XDG_RUNTIME_DIR --env=HOME=$HOME \
  --env=DBUS_SESSION_BUS_ADDRESS=$DBUS_SESSION_BUS_ADDRESS --env=QT_QPA_PLATFORM=xcb \
  $HOME_REAL/.cache/deskflow-build/devbuild /run/build/deskflow/bin/deskflow "$@"
