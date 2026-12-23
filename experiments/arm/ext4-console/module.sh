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
grep -Fx c9052a63bb0e133439573d6eb78cfa98c36f19bf "$e/linux-source"
python3 "$top/experiments/arm/ext4-console/patch_poll_cap.py"
git diff -- drivers/mmc/core/sdio_io.c > "$e/kernel-candidate.patch"
test -s "$e/kernel-candidate.patch"
make bcm2711_defconfig
scripts/config --set-str LOCALVERSION "-v8-cre-poll" --disable DEBUG_INFO --disable DEBUG_INFO_BTF --enable DEBUG_INFO_NONE
make olddefconfig
make -j"$(nproc)" Image >build-pi.log 2>&1 || { tail -80 build-pi.log; exit 1; }
make -j"$(nproc)" modules_prepare >"$e/modules-prepare.log" 2>&1 || { tail -80 "$e/modules-prepare.log"; exit 1; }
test -s scripts/module.lds
sha256sum scripts/module.lds > "$e/module-linker.sha256"
cat include/config/kernel.release | tee "$e/release"
grep -F cre-poll "$e/release"
if test ! -s Module.symvers; then test -s vmlinux.symvers; cp vmlinux.symvers Module.symvers; fi
test -s Module.symvers
cp arch/arm64/boot/Image "$top/work/candidate-kernel"
sha256sum "$top/work/candidate-kernel" "$e/kernel-candidate.patch" > "$e/kernel-candidate.sha256"
make M="$top/mod" modules 2>&1 | tee "$e/external-module.log"
test -s "$top/mod/cre_live.ko"
aarch64-linux-gnu-readelf -p .modinfo "$top/mod/cre_live.ko" | tee "$e/module-info.txt"
grep -F "vermagic=$(cat "$e/release") " "$e/module-info.txt"
cp "$top/mod/cre_live.ko" "$top/work/"
sha256sum Module.symvers .config ../work/cre_live.ko >"$e/module.sha256"
