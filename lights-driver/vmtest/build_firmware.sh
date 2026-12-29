#!/bin/bash
# Builds the pretend firmwares: ssdt_<keyboard type>_<fault>.aml
cd "$(dirname "$0")"
for c in "1 0" "2 0" "3 0" "0 0" "1 1" "1 2" "1 3" "1 4" "1 5" "1 6"; do set -- $c
  gcc-13 -E -P -x assembler-with-cpp -DKBTYPE=$1 -DFAULT=$2 wmi.asl -o ssdt_$1_$2.asl && ./x/usr/bin/iasl -p ssdt_$1_$2 ssdt_$1_$2.asl > iasl_$1_$2.log 2>&1 || { grep -B1 -A2 Error iasl_$1_$2.log | head -${LINES_SHOWN:-8}; }
done; ls *.aml 2>/dev/null | tr '\n' ' '
