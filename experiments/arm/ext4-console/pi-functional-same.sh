#!/bin/bash
# SPDX-License-Identifier: MIT
# Single build for ordinary positive upstream functional suites; no firmware or guest disk.
set -euo pipefail
top=$PWD
e=$top/work/evidence/common
mkdir -p "$e" "$top/work/evidence/i2c" "$top/work/evidence/dma"
trap 'rc=$?; printf "%s\n" "$rc" > "$e/exit-code.txt"' EXIT
git rev-parse HEAD > "$e/source.txt"
sudo apt-get update -qq
sudo apt-get install -y --no-install-recommends libglib2.0-dev libpixman-1-dev libfdt-dev zlib1g-dev ninja-build meson python3-venv python3-tomli python3-pip device-tree-compiler
cd donor
test "$(git rev-parse HEAD)" = 9751c62358073580cbf330a4df22077a7c6a407c
git rev-parse HEAD > "$e/upstream.txt"
test "$(git -C subprojects/keycodemapdb rev-parse HEAD)" = f5772a62ec52591ff6870b7e8ef32482371f22c6
git -C subprojects/keycodemapdb rev-parse HEAD > "$e/keycodes.txt"
git diff --exit-code -- tests/qtest/bcm2835-i2c-test.c tests/qtest/bcm2835-dma-test.c
here=$top/experiments/arm/ext4-console
sha256sum "$here/rc2.patch" "$here/install.py" "$here/probe.h" | sed "s|$top/||" > "$e/candidate-source.sha256"
mkdir out
cd out
../configure --target-list=aarch64-softmmu --without-default-features --enable-tcg --enable-fdt=system --enable-trace-backends=log --enable-tests --disable-werror --disable-docs --disable-install-blobs --extra-cflags=-O1 > "$e/configure.log" 2>&1 || { tail -100 "$e/configure.log"; exit 1; }
cd ..
patch -p1 --fuzz=0 < "$here/rc2.patch"
python3 "$here/install.py"
git diff --exit-code -- tests/qtest/bcm2835-i2c-test.c tests/qtest/bcm2835-dma-test.c
for lane in i2c dma; do
    d=$top/work/evidence/$lane
    test=bcm2835-$lane-test
    sha256sum "tests/qtest/$test.c" > "$d/test-source.sha256"
    printf '%s\n' "$test" > "$d/test.txt"
done
cd out
ninja -j"$(nproc)" qemu-system-aarch64 tests/qtest/bcm2835-i2c-test tests/qtest/bcm2835-dma-test > "$e/build.log" 2>&1 || { tail -50 "$e/build.log"; exit 1; }
./qemu-system-aarch64 --version > "$e/qemu-version.txt"
sha256sum qemu-system-aarch64 tests/qtest/bcm2835-i2c-test tests/qtest/bcm2835-dma-test > "$e/binaries.sha256"
unset CRE_SDIO
# Two rounds, alternating suites, each on a fresh instance of the same emulator binary.
for rep in 1 2; do
    for lane in i2c dma; do
        d=$top/work/evidence/$lane
        test=bcm2835-$lane-test
        sha256sum -c "$e/binaries.sha256" > "$d/binary-before-$rep.txt"
        set +e
        timeout 90 env QTEST_QEMU_BINARY=./qemu-system-aarch64 "./tests/qtest/$test" --tap > "$d/tap-$rep.txt" 2> "$d/stderr-$rep.txt"
        rc=$?
        set -e
        printf '%s\n' "$rc" > "$d/rc-$rep.txt"
        sha256sum -c "$e/binaries.sha256" > "$d/binary-after-$rep.txt"
        test "$rc" = 0
    done
done
