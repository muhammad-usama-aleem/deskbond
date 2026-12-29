# Shared by the tests: source it after `source <(desk.sh env)`.
SW=$HOME/.var/app/org.deskflow.deskflow/config/Deskflow/extras.json
ev() { gdbus call --session -d org.gnome.Shell -o /org/gnome/Shell -m org.gnome.Shell.Eval "$1" | sed -E "s/^\((true|false), '(.*)'\)$/\2/; s/^\"(.*)\"$/\1/; s/\\\\\\\\\"/\"/g; s/\\\\\"/\"/g"; }
I='Main.extensionManager.lookup("island@deskbond").stateObj._island'
switch() { /usr/bin/python3 -I - "$SW" "$@" <<'P'
import json, os, sys
p = sys.argv[1]
try: d = json.load(open(p))
except Exception: d = {"version": 1}
for a in sys.argv[2:]:
    k, v = a.split("="); d[k] = json.loads(v)
os.makedirs(os.path.dirname(p), exist_ok=True)
open(p + ".new", "w").write(json.dumps(d)); os.replace(p + ".new", p)
P
}
shot() { ffmpeg -loglevel error -y -f x11grab -video_size ${2:-1920x1080} -i $DISPLAY${3:-} -frames:v 1 "$1"; }
errors() { grep -nE "JS ERROR|Stack trace|JS WARNING|Traceback|island.*(rror|can't)" $DESK/shell.log $DESK/hub.log | grep -v "GDM" | tail -${1:-20}; }
T=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
player() { /usr/bin/python3 -I $T/fake_player.py $1 > $DESK/player-$1.log 2>&1 & echo $! >> $DESK/pids; eval "PL_$1=$!"; sleep 0.6; }
pset() { gdbus call --session -d org.mpris.MediaPlayer2.$1 -o /org/mpris/MediaPlayer2 -m org.test.Player.Set "$2" >/dev/null; }
battery() { gdbus call --system -d org.test.Fakes -o /org/test/Fakes -m org.test.Fakes.Battery $1 $2 $3 >/dev/null; }
osd() { gdbus call --session -d org.gnome.Shell -o /org/gnome/Shell -m org.gnome.Shell.ShowOSD "$1" >/dev/null; }
tab() { ev "$I.panel.show('$1')" >/dev/null; sleep ${2:-0.6}; }
openpanel() { xdotool mousemove ${1:-993} 16; sleep 0.7; }
# drag_to_pill SECONDS URI...: drag from a small window onto the pill, then down into the shelf, and drop
drag_to_pill() { /usr/bin/python3 -I $T/dragsrc.py "$@" > $DESK/dragsrc.log 2>&1 & sleep 1.2
  xdotool mousemove 290 780; sleep 0.2; xdotool mousedown 1; local i; for i in $(seq 12); do xdotool mousemove $((290+58*i)) $((780-60*i)); sleep 0.04; done
  for i in 1 2 3 4 5; do xdotool mousemove $((988+i)) 14; sleep 0.1; done; sleep 0.5; DRAG_OPEN=$(ev "$I.panel.open+' '+$I.panel.tab")
  for i in 1 2 3 4 5 6; do xdotool mousemove 990 $((14+36*i)); sleep 0.06; done; sleep 0.3; xdotool mouseup 1; sleep 0.8; }
