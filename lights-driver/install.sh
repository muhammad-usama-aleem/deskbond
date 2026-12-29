#!/bin/bash
# Installs the driver so it loads at every start and is rebuilt for new kernels (DKMS).
set -eu; cd "$(dirname "$(readlink -f "$0")")"; V=1.0; S=/usr/src/omen-lights-$V
[ "$(id -u)" = 0 ] || { echo "needs sudo"; exit 1; }
dkms remove omen-lights/$V --all >/dev/null 2>&1 || true
install -d $S; install -m 644 driver/{omen_lights.c,Makefile,dkms.conf} $S/
# The group every desktop user here is in may change the lights; the files stay closed to others.
cat > /etc/udev/rules.d/70-omen-lights.rules <<'R'
ACTION=="bind", SUBSYSTEM=="platform", KERNEL=="omen-lights", RUN+="/bin/chgrp plugdev /sys%p/colors", RUN+="/bin/chmod 664 /sys%p/colors"
R
udevadm control --reload
dkms add omen-lights/$V; dkms build omen-lights/$V; dkms install omen-lights/$V
rmmod omen_lights 2>/dev/null || true; modprobe omen_lights; udevadm settle
ls -la /sys/devices/platform/omen-lights/{colors,on}; echo installed
