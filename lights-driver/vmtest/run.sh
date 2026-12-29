#!/bin/bash
# Tests ../driver/omen_lights.ko in virtual machines: run.sh [case...]
cd "$(dirname "$0")"; K=$(ls x/boot/vmlinuz-*) || exit 1; R=$(uname -r); T=$(mktemp -d); trap 'rm -rf $T' EXIT
mkdir -p $T/r/{bin,mods/extra}; cp /usr/bin/busybox $T/r/bin/; ln -s busybox $T/r/bin/sh; cp init $T/r/init; chmod +x $T/r/init; cp ../driver/omen_lights.ko $T/r/; mkdir $T/r/diag; cp ../diag/omen_lights.ko ../diag/steps.sh $T/r/diag/ 2>/dev/null
: > $T/r/mods/order; seen=" "
for top in wmi hp-wmi; do /usr/sbin/modprobe -S $R --show-depends $top 2>/dev/null | awk '/^insmod/{print $2}' | while read -r m; do b=$(basename ${m%.zst}); d=$T/r/mods/$b; [ $b = hp-wmi.ko ] && d=$T/r/mods/extra/$b; [ -f $d ] || { zstd -qdc $m > $d; [ $b = hp-wmi.ko ] || echo $b >> $T/r/mods/order; }; done; done
(cd $T/r && find . | cpio -oH newc --quiet | gzip -1) > $T/initrd
vm() { local board=8BAB; [ $1 = otherlaptop ] && board=8BCA
  timeout 55 qemu-system-x86_64 -enable-kvm -cpu host -smp 4 -m 512 -nographic -no-reboot -nodefaults -serial stdio -net none -kernel $K -initrd $T/initrd -append "console=ttyS0 quiet panic=1 oops=panic case=$1" \
    -acpitable file=ssdt_$2.aml -smbios type=2,manufacturer=HP,product=$board 2>&1 | tr -d '\r' | grep -E "^(pass|FAIL|vm/|      )|panic" > $T/$1.out; [ -s $T/$1.out ] || echo "FAIL  vm/$1: no answer from the virtual machine" > $T/$1.out; }
ALL="good:1_0 nopad:2_0 otherlaptop:1_0 perkey:3_0 unlit:0_0 refuses:1_1 short:1_2 number:1_3 tiny:1_4 crash:1_5 slow:1_6 steps:2_0"; i=0
for c in $ALL; do [ $# -gt 0 ] && [[ " $* " != *" ${c%:*} "* ]] && continue; vm ${c%:*} ${c#*:} & i=$((i+1)); [ $((i%4)) = 0 ] && wait; done; wait
for c in $ALL; do [ -f $T/${c%:*}.out ] && cat $T/${c%:*}.out; done
