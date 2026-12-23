#!/bin/bash
# SPDX-License-Identifier: MIT
set -euo pipefail
top=$PWD
mkdir -p work/evidence bin/{control,fixed} donor
e=$PWD/work/evidence
git rev-parse HEAD > "$e/source.txt"
sudo sed -i 's/^Types: deb$/Types: deb deb-src/' /etc/apt/sources.list.d/ubuntu.sources
sudo apt-get update -qq
sudo apt-get install -y --no-install-recommends libglib2.0-dev libpixman-1-dev libfdt-dev zlib1g-dev ninja-build meson python3-venv python3-tomli python3-pip device-tree-compiler dpkg-dev
cd donor
apt-get source qemu
sha256sum *.dsc *.tar.* > "$e/source-hashes"
cd qemu-8.2*/
grep -Fx '8.2.2' VERSION
sha256sum hw/gpio/bcm2835_gpio.c hw/sd/sdhci.c hw/sd/core.c > "$e/donor"
mkdir out
cd out
../configure --target-list=aarch64-softmmu --without-default-features --enable-tcg --enable-fdt=system --enable-trace-backends=log --disable-werror --disable-docs --disable-debug-info --disable-install-blobs --extra-cflags=-O1 > configure.log 2>&1 || { tail -100 configure.log; exit 1; }
for lane in control fixed; do
    if test "$lane" = fixed; then
        patch -d .. -p1 --fuzz=0 < "$top/experiments/arm/ext4-console/clock.patch"
    fi
    ninja -j"$(nproc)" qemu-system-aarch64 > build.log 2>&1 || { tail -40 build.log; exit 1; }
    cp qemu-system-aarch64 "$top/bin/$lane/"
    ./qemu-system-aarch64 --version >> "$e/tools.txt"
    sha256sum qemu-system-aarch64 ../hw/gpio/bcm2835_gpio.c >> "$e/$lane.sha256"
done
! cmp -s "$top/bin/control/qemu-system-aarch64" "$top/bin/fixed/qemu-system-aarch64"
