#!/bin/bash
# SPDX-License-Identifier: MIT
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
mkdir evidence
git rev-parse HEAD > evidence/source.txt
qemu-system-arm --version > evidence/tools.txt
sha256sum "$(command -v qemu-system-arm)" >> evidence/tools.txt
arm-linux-gnueabihf-gcc --version >> evidence/tools.txt
arm-linux-gnueabihf-gcc -static -O2 -Wall -Wextra -Werror -o init "$here/init.c"
qemu-system-arm -trace help > evidence/events.txt 2>&1
export PYTHONDONTWRITEBYTECODE=1
timeout 290 python3 -u "$here/geometry.py" run
python3 "$here/geometry.py" replay | tee evidence/replay.json
python3 "$here/card_trace.py" evidence | tee evidence/block-join.json
