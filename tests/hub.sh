#!/bin/bash
# The hub on the hidden desktop: hub.sh start|stop. Source desk.sh env first.
HERE=$(cd "$(dirname "$0")" && pwd); : "${DESK:?source desk.sh env first}"
case "$1" in
stop) [ -f $DESK/hub.pid ] && kill $(cat $DESK/hub.pid) 2>/dev/null; for i in $(seq 30); do kill -0 $(cat $DESK/hub.pid 2>/dev/null) 2>/dev/null || break; sleep 0.1; done; rm -f $DESK/hub.pid;;
start)
  mkdir -p $HOME/.var/app/org.deskflow.deskflow/config/Deskflow $XDG_RUNTIME_DIR/app/org.deskflow.deskflow/extras-{status,actions}
  # Never the real other laptop, its screen, or a real alarm.
  export EXTRAS_SSH="[\"/usr/bin/python3\", \"-I\", \"$HERE/fake_agent.py\"]" EXTRAS_AGENT_COMMAND=x EXTRAS_MEMORY_EVERY=${EXTRAS_MEMORY_EVERY:-1}
  export EXTRAS_CLIPSYNC="[\"touch\", \"$DESK/clipsync-restarted\"]" EXTRAS_SCREEN="[\"touch\", \"$DESK/screen-opened\"]" EXTRAS_ALARM="[\"touch\", \"$DESK/alarm-rang\"]"
  export EXTRAS_LIGHTS=$DESK/omen-lights; [ -d $EXTRAS_LIGHTS ] || { mkdir -p $EXTRAS_LIGHTS; echo "112233 112233 112233 112233" > $EXTRAS_LIGHTS/colors; echo 1 > $EXTRAS_LIGHTS/on; }  # never the real keyboard
  /usr/bin/python3 -I $HERE/../hub/extras.py >>$DESK/hub.log 2>&1 & echo $! > $DESK/hub.pid; echo $! >> $DESK/pids;;
esac
