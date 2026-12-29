#!/bin/bash
# Runs the tests: run_all.sh OUTDIR [desktop suite... | unit]. See README.md in this folder.
cd "$(dirname "$0")"; O=$(realpath "${1:?where should the results go?}"); mkdir -p "$O"; shift
S=("$@"); [ ${#S[@]} = 0 ] && S=(unit switches pill panel data look clicks lights mac lightswin widgets phone effects startup)
[ "${S[0]}" = unit ] && {
  for t in *_test.py; do /usr/bin/python3 $t > $O/r_$t.txt 2>&1 || echo "FAIL  $t (exit $?)" >> $O/r_$t.txt & done
  for t in *_test.js; do gjs -m $t > $O/r_$t.txt 2>&1 || echo "FAIL  $t (exit $?)" >> $O/r_$t.txt & done; wait
  tail -qn1 $O/r_*_test.*.txt; S=("${S[@]:1}"); }
# One desktop at a time: each takes about 25 of the 128 file watchers a user gets, and the real session needs the rest.
for s in "${S[@]}"; do env -i PATH=$PATH HOME=$HOME USER=$USER /usr/bin/python3 -u suite.py $s > $O/r_$s.txt 2>&1; tail -n 1 $O/r_$s.txt; done
! grep -HE "^FAIL|Traceback" $O/r_*.txt
