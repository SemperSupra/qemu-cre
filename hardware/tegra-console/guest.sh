#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
set -euo pipefail
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
for soc in 210 194 234 264; do
    case "$soc" in
      210) base=0x70006000 ;;
      264) base=0xc4e0000 ;;
      *) base=0x3100000 ;;
    esac
    aarch64-linux-gnu-as --defsym BASE="$base" -o "$tmp/probe.o" "$(dirname "$0")/probe.S"
    aarch64-linux-gnu-objcopy -O binary -j .text "$tmp/probe.o" "$tmp/probe.bin"
    sha256sum "$tmp/probe.bin"
    for trial in 1 2; do
        rc=0
        timeout -k 2 1 "$1" -machine "cre-t$soc" -accel tcg -display none -nodefaults \
            -bios "$tmp/probe.bin" 2>"$tmp/log" || rc=$?
        cat "$tmp/log"
        test "$rc" = 124
        grep '^CRE_TX=' "$tmp/log" | diff -u <(printf 'CRE_TX=54\nCRE_TX=58\n') -
        echo "PASS T$soc guest TX cold start $trial"
    done
done
