#!/bin/bash
# SPDX-License-Identifier: MIT
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
case "$1" in
  raspi2b) triplet=arm-linux-gnueabihf; opts=(-march=armv7-a); address=0x10000; q=qemu-system-arm ;;
  raspi3b) triplet=aarch64-linux-gnu; opts=(--defsym wide=1); address=0x80000; q=qemu-system-aarch64 ;;
  *) exit 2 ;;
esac
mkdir out
cd out
git rev-parse HEAD > source.txt
"$q" --version | tee version.txt
sha256sum "$(command -v "$q")" >> version.txt
"$triplet-as" --version >> version.txt
"$triplet-as" "${opts[@]}" "$here/guest.s" -o guest.o
"$triplet-ld" --build-id=none -e uart_boot -Ttext="$address" -o guest.elf guest.o
"$triplet-objcopy" -O binary --only-section=.text guest.elf guest.bin
"$triplet-nm" -n -S --defined-only guest.elf > symbols.txt
"$triplet-objdump" -d guest.elf | tee disassembly.txt
timeout 45 python3 "$here/capture.py" "$1"
python3 "$here/verify.py" "$1" native
