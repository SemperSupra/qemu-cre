#!/bin/bash
# SPDX-License-Identifier: MIT
set -euo pipefail
top=$PWD
mkdir -p work/evidence bin/{control,fixed} donor
e=$PWD/work/evidence
git rev-parse HEAD > "$e/source.txt"
sudo apt-get update -qq
sudo apt-get install -y --no-install-recommends libglib2.0-dev libpixman-1-dev libfdt-dev zlib1g-dev ninja-build meson python3-venv python3-tomli python3-pip device-tree-compiler dpkg-dev
cd donor
git rev-parse HEAD | tee "$e/upstream"
grep -Fx 9751c62358073580cbf330a4df22077a7c6a407c "$e/upstream"
grep -Fx 11.1.92 VERSION
git -C subprojects/keycodemapdb rev-parse HEAD > "$e/keycodes"
grep -Fx f5772a62ec52591ff6870b7e8ef32482371f22c6 "$e/keycodes"
sha256sum hw/gpio/bcm2835_gpio.c hw/sd/sdhci.c hw/sd/core.c > "$e/donor"
mkdir out
cd out
../configure --target-list=aarch64-softmmu --without-default-features --enable-tcg --enable-fdt=system --enable-trace-backends=log --disable-werror --disable-docs --disable-tests --disable-install-blobs --extra-cflags=-O1 > configure.log 2>&1 || { tail -100 configure.log; exit 1; }
for lane in control fixed; do
    if test "$lane" = fixed; then
        patch -d .. -p1 --fuzz=0 < "$top/experiments/arm/ext4-console/rc2.patch"
    fi
    ninja -j"$(nproc)" qemu-system-aarch64 > build.log 2>&1 || { tail -40 build.log; exit 1; }
    cp qemu-system-aarch64 "$top/bin/$lane/"
    ./qemu-system-aarch64 --version >> "$e/tools.txt"
    sha256sum qemu-system-aarch64 ../hw/gpio/bcm2835_gpio.c >> "$e/$lane.sha256"
done
if cmp -s "$top/bin/control/qemu-system-aarch64" "$top/bin/fixed/qemu-system-aarch64"; then exit 1; fi
