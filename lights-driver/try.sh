#!/bin/bash
# Tries the driver on the real keyboard without installing anything: after a restart it is gone.
#   sudo ./try.sh look    only asks the firmware what it is; changes nothing
#   sudo ./try.sh colors  shows colours for about 12 s, measures the speed, puts yours back
set -u; cd "$(dirname "$(readlink -f "$0")")"; D=/sys/devices/platform/omen-lights; K=driver/omen_lights.ko
[ "$(id -u)" = 0 ] || { echo "needs sudo"; exit 1; }
[ "$(modinfo -F vermagic $K | cut -d' ' -f1)" = "$(uname -r)" ] || { echo "built for another kernel: run make in driver/"; exit 1; }
grep -q '^omen_lights ' /proc/modules && { echo "already loaded"; exit 1; }
modprobe wmi; sync
case "${1:-}" in
look) insmod $K look_only=1 || { dmesg | grep omen | tail -3; exit 1; }; sleep 0.3; echo "colours: $(cat $D/colors)"; echo "on: $(cat $D/on)"; dmesg | grep 'omen-lights' | tail -1; rmmod omen_lights && echo "unloaded";;
colors) insmod $K || { dmesg | grep omen | tail -3; exit 1; }; before=$(cat $D/colors); echo "before: $before"; [ "$(cat $D/on)" = 1 ] || echo "the light is off: press the keyboard light key (Fn+F4)"
  trap 'echo "$before" > $D/colors; rmmod omen_lights; echo "your colours are back; unloaded"' EXIT
  show() { echo "$1" > $D/colors && echo "now $2" && sleep "$3"; }
  show "ff0000 00ff00 0000ff ffffff" "right red, centre green, left blue, WASD white" 6
  show "ffff00 ffff00 ffff00 ffff00" "all yellow" 2
  python3 -I - <<'P'
import time
d = "/sys/devices/platform/omen-lights/colors"; took = []
for i in range(60):
    c = f"{i * 4:02x}00{255 - i * 4:02x}"; t = time.perf_counter()
    with open(d, "w") as f: f.write(" ".join([c] * 4))
    took.append((time.perf_counter() - t) * 1000); time.sleep(0.04)
took.sort(); print(f"60 changes: typical {took[30]:.2f} ms, slowest {took[-1]:.2f} ms")
P
  ;;
*) sed -n 2,5p "$0";;
esac
