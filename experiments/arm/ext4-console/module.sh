#!/bin/bash
set -euo pipefail
top=$PWD
e=$PWD/work/evidence
mkdir -p "$top/mod"
cp experiments/arm/ext4-console/cre_live.c mod/
echo 'obj-m := cre_live.o' >mod/Makefile
cd linux
git rev-parse HEAD > "$e/linux-source"
export ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- LOCALVERSION=+
make bcm2711_defconfig
make -j"$(nproc)" modules_prepare >prepare.log 2>&1 || { tail -40 prepare.log; exit 1; }
cat include/config/kernel.release | tee "$e/release"
grep -Fx 6.18.66-v8+ "$e/release"
curl -fsSL --retry 2 https://raw.githubusercontent.com/raspberrypi/firmware/d38af811ee125d19492fc0666a29477619b2bc07/extra/Module8.symvers -o Module.symvers
test "$(git hash-object Module.symvers)" = c05201a3d11b744c43e979f4f0ad8198521bf7e9
make M="$top/mod" modules
cp "$top/mod/cre_live.ko" "$top/work/"
sha256sum Module.symvers .config ../work/cre_live.ko >"$e/module.sha256"
