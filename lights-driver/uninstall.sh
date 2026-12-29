#!/bin/bash
# Takes the driver out completely.
[ "$(id -u)" = 0 ] || { echo "needs sudo"; exit 1; }
rmmod omen_lights 2>/dev/null; dkms remove omen-lights/1.0 --all; rm -rf /usr/src/omen-lights-1.0 /etc/udev/rules.d/70-omen-lights.rules; udevadm control --reload; echo removed
