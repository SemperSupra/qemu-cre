#!/bin/bash
# SPDX-License-Identifier: MIT
set -euo pipefail
top=$PWD
mkdir -p work/evidence bin/{control,fixed} donor
e=$PWD/work/evidence
git rev-parse HEAD > "$e/source.txt"
sudo apt-get update -qq
sudo apt-get install -y --no-install-recommends libglib2.0-dev libpixman-1-dev libfdt-dev zlib1g-dev ninja-build meson python3-venv python3-tomli python3-pip device-tree-compiler dpkg-dev gcc-aarch64-linux-gnu bc flex bison libssl-dev libelf-dev cpio rsync
bash experiments/arm/ext4-console/module.sh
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
here=$top/experiments/arm/ext4-console
cd ..
patch -p1 --fuzz=0 < "$here/rc2.patch"
python3 "$here/install.py"
cd out
ninja -j"$(nproc)" qemu-system-aarch64 > build.log 2>&1 || { tail -50 build.log; exit 1; }
cd "$top"
cp donor/out/qemu-system-aarch64 bin/fixed/
sha256sum bin/fixed/qemu-system-aarch64 > "$e/trial.sha256"
echo "$1" > "$e/order"
    cd work
    digest=sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0
    base=docker.io/library/debian@$digest
    if ! timeout 100 docker pull "$base"; then
        base=public.ecr.aws/docker/library/debian@$digest
        timeout 100 docker pull "$base"
    fi
    echo "$base" > evidence/builder.txt
    timeout 280 docker run --rm --cpus=2 --memory=2g --pids-limit=384 --mount "type=bind,source=$PWD,target=/out" -i "$base" bash -s < "$here/live-root.sh"
    timeout 450 python3 -B "$here/live.py" "$1"
