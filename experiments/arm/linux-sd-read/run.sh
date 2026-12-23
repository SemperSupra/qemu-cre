#!/bin/bash
# SPDX-License-Identifier: MIT
set -euo pipefail
case "$1" in
  raspi2b) triplet=arm-linux-gnueabihf; q=qemu-system-arm ;;
  raspi3b) triplet=aarch64-linux-gnu; q=qemu-system-aarch64 ;;
  *) exit 2 ;;
esac
export PYTHONDONTWRITEBYTECODE=1
source_dir=$(cd "$(dirname "$0")" && pwd)
mkdir build
cd build
mkdir evidence
git rev-parse HEAD > evidence/source.txt
"$q" --version | tee evidence/tools.txt
sha256sum "$(command -v "$q")" >> evidence/tools.txt
"$triplet-gcc" --version >> evidence/tools.txt
"$triplet-gcc" -static -O2 -Wall -Wextra -Werror -o init "$source_dir/init.c"
if [[ "${2-}" == paired ]]; then
    test "$1" = raspi2b
    python3 "$source_dir/check_window.py"
    timeout 380 python3 -u "$source_dir/paired.py" run
    exit 0
fi
timeout 470 python3 -u "$source_dir/linux_sd.py" "$1"
python3 "$source_dir/verify_sd.py" "$1" evidence
