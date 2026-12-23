#!/bin/bash
set -euo pipefail
top=$PWD; d=$top/work/evidence/module-admission
mkdir -p "$d" work/cre-modules mod-i2c
trap 'rc=$?; echo "$rc" > "$d/build-exit.txt"' EXIT
mapfile -t packages < reference/apt-pins.txt
sudo apt-get update -qq
sudo apt-get install -y --no-install-recommends "${packages[@]}"
export ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- LOCALVERSION=+
cd linux
test "$(git rev-parse HEAD)" = c9052a63bb0e133439573d6eb78cfa98c36f19bf
git rev-parse HEAD > "$d/linux-source"
git apply "$top/reference/kernel-candidate.patch"
cp "$top/reference/kernel.config" .config
cp "$top/reference/Module.symvers" Module.symvers
sha256sum .config Module.symvers > "$d/original-pins.sha256"
export SOURCE_DATE_EPOCH=$(git show -s --format=%ct HEAD)
export KBUILD_BUILD_TIMESTAMP=$(date -u -d "@$SOURCE_DATE_EPOCH" '+%a %b %d %T UTC %Y')
export KBUILD_BUILD_USER=cre KBUILD_BUILD_HOST=public-gha KBUILD_BUILD_VERSION=1
make olddefconfig > "$d/configure.log" 2>&1
cmp .config "$top/reference/kernel.config"
make -j"$(nproc)" modules_prepare > "$d/prepare.log" 2>&1
cmp Module.symvers "$top/reference/Module.symvers"
cmp include/config/kernel.release "$top/reference/release"
# Unmodified exact donor sources compiled as a bounded external-module group
# so modpost sees dependencies between these modules against original symvers.
for p in drivers/base/regmap/regmap-i2c.c drivers/base/regmap/internal.h drivers/i2c/busses/i2c-bcm2835.c drivers/hwmon/lm75.c drivers/hwmon/lm75.h drivers/i2c/i2c-dev.c; do
 sha256sum "$p" >> "$d/donor-files.sha256"
 cp "$p" "$top/mod-i2c/"
done
printf 'obj-m := regmap-i2c.o i2c-bcm2835.o lm75.o i2c-dev.o\n' > "$top/mod-i2c/Makefile"
make -j"$(nproc)" M="$top/mod-i2c" modules > "$d/mod-build.log" 2>&1 || { tail -100 "$d/mod-build.log"; exit 1; }
for m in regmap-i2c i2c-bcm2835 lm75 i2c-dev; do
 aarch64-linux-gnu-readelf -p .modinfo "$top/mod-i2c/$m.ko" > "$d/$m.modinfo"
 grep -F "vermagic=$(cat "$top/reference/release") " "$d/$m.modinfo"
 cp "$top/mod-i2c/$m.ko" "$top/work/cre-modules/"
done
cd "$top"
sha256sum work/cre-modules/*.ko > "$d/modules.sha256"
