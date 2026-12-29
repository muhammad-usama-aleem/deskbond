#!/bin/bash
# Photographs the tabs with content in them, for judging the look: look.sh OUTDIR
cd "$(dirname "$0")"; source <(./desk.sh env); source lib.sh; S=$1
./hub.sh stop; ./restart_shell.sh; ./hub.sh start; ev '(imports.gi.St.Settings.get().uninhibit_animations(),1)' >/dev/null; sleep 4
P=$HOME/Pictures; D=$HOME/Downloads
printf 'x' > "$D/Report #2.pdf"; printf 'hello' > "$D/notes 50%.txt"; mkdir -p "$D/Holiday photos"; printf 'x' > "$D/ملف.txt"; printf 'a,b' > "$D/budget.csv"
switch clipboard_history=true; sleep 1
for t in "https://en.wikipedia.org/wiki/Desk" "Lunch at one? The usual place." "مرحبا، نراكم غدا"; do printf '%s' "$t" | xclip -selection clipboard -i; sleep 0.6; done
xclip -selection clipboard -t image/png -i "$P/cover2.png"; sleep 0.8; printf 'git status' | xclip -selection clipboard -i; sleep 0.6
xdotool mousemove 300 700; sleep 0.3; openpanel; tab calendar
ev "{const e=$I.panel._tabs.get('calendar')._entry; $I.panel.startTyping(e.clutter_text)}" >/dev/null; sleep 0.2; xdotool type "call mum 6pm"; sleep 0.4; xdotool key Return; sleep 1.2
xdotool type "dentist 22:15"; sleep 0.3; xdotool key Return; sleep 1.5; xdotool type "pay rent tomorrow 9am"; sleep 0.5; shot $S/t1.png 800x440 +593,0
ev "$I.panel._tabs.get('calendar')._entry.text=''" >/dev/null
tab laptops 0.2
for d in 40 ; do echo "{\"names\":[\"Holiday photos\"],\"count\":3,\"done\":$((d*4000000)),\"total\":400000000,\"rate\":23000000,\"state\":\"running\",\"sender\":\"peer\",\"error\":null,\"at\":$(date +%s)}" > $XDG_RUNTIME_DIR/clipsync-progress.json; done
echo "{\"updated\": $(date +%s), \"connected\": true, \"rows\": {}}" > $XDG_RUNTIME_DIR/app/org.deskflow.deskflow/extras-status/clipsync.json; sleep 3.4; shot $S/t2.png 800x440 +593,0
ev "$I.panel.show('shelf')" >/dev/null; sleep 0.4
mapfile -t U < <(/usr/bin/python3 -I -c 'import pathlib,sys; [print(f.as_uri()) for d in sys.argv[1:] for f in sorted(pathlib.Path(d).iterdir())]' "$D" "$P")
xdotool mousemove 300 500; sleep 0.6; drag_to_pill 4 "${U[@]}"; sleep 0.6; shot $S/t3.png 800x440 +593,0
tab clipboard 0.7; shot $S/t4.png 800x440 +593,0
tab notes 0.4; ev "$I.panel.startTyping($I.panel._tabs.get('notes')._text)" >/dev/null; sleep 0.2; xdotool type "Buy paint for the shelf"; xdotool key Return; xdotool type "Water the plants"; sleep 1; shot $S/t5.png 800x440 +593,0
xdotool key Escape; sleep 0.5
osd "{'icon':<'audio-volume-high-symbolic'>,'level':<0.62>,'max-level':<1.0>}"; sleep 0.7; shot $S/o1.png 800x40 +593,0; osd "{'icon':<'audio-volume-overamplified-symbolic'>,'level':<1.3>,'max-level':<1.5>}"; sleep 0.5; shot $S/o2.png 800x40 +593,0
errors; echo "panel open after Esc: $(ev "$I.panel.open")"; cat $HOME/.local/state/deskbond/island-notes.txt; echo
cd $S; ffmpeg -loglevel error -y -i t1.png -i t2.png -i t3.png -i t4.png -i t5.png -i o1.png -i o2.png -filter_complex "[0][1][2][3][4][5][6]xstack=inputs=7:layout=0_0|w0_0|0_h0|w0_h0|0_h0+h0|w0_h0+h0|w0_h0+h0+h5" look.png
