#!/bin/bash
set -euo pipefail
here=$PWD/experiments/arm/ext4-console
if [[ $1 == pi4 ]]; then
    timeout 90 python3 -B "$here/pi4.py"
else
    (cd donor; python3 "$here/install.py"; cd out; ninja -j"$(nproc)" qemu-system-aarch64 > probe.log 2>&1 || { tail -30 probe.log; exit 1; })
    cp donor/out/qemu-system-aarch64 bin/fixed/
    sha256sum bin/fixed/qemu-system-aarch64 > work/evidence/trial.sha256
    export CRE_SDIO=1
    bash "$here/clock-test.sh" root
    grep -a 'new .*SDIO card' work/evidence/fixed{1,2}/uart0
    for d in fixed1 fixed2; do grep -aq 'new .*SDIO card' work/evidence/$d/uart0; done
    ! grep -aq 'new .*SDIO card' work/evidence/control{1,2}/uart0
fi
