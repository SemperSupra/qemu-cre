#!/bin/bash
set -euo pipefail
export LC_ALL=C TZ=UTC SOURCE_DATE_EPOCH=1760000000 CCACHE_DISABLE=1 PYTHONHASHSEED=0
top=$PWD; d=$top/work/evidence; here=$top/experiments/arm/ext4-console
mkdir -p "$d" "$top/runtime/tests/qtest"
trap 'rc=$?; echo "$rc" > "$d/exit.txt"' EXIT
git rev-parse HEAD > "$d/source.txt"
sudo apt-get update -qq
sudo apt-get install -y --no-install-recommends libglib2.0-dev libpixman-1-dev libfdt-dev zlib1g-dev ninja-build meson python3-venv python3-tomli python3-pip device-tree-compiler
gcc --version > "$d/toolchain.txt"; ld --version >> "$d/toolchain.txt"; dpkg-query -W > "$d/packages.txt"
cd donor
test "$(git rev-parse HEAD)" = 9751c62358073580cbf330a4df22077a7c6a407c
patch -p1 --fuzz=0 < "$here/rc2.patch"
python3 "$here/install.py"
configure() {
 ../configure --target-list=aarch64-softmmu --without-default-features --enable-tcg --enable-fdt=system --enable-trace-backends=log --enable-tests --disable-werror --disable-docs --disable-install-blobs --extra-cflags="-O1 -march=x86-64 -mtune=generic"
}
mkdir out; cd out; configure > "$d/prefetch.log" 2>&1; cd ..
mv out "$RUNNER_TEMP/pi-config-prefetch"
mkdir out; cd out
configure > "$d/configure.log" 2>&1
ninja -j4 qemu-system-aarch64 > "$d/build.log" 2>&1
expected='f547e0aba6bf8ac475514c0e0e6789148d2e92cb1632c738142253a6e937a000'
printf '%s  qemu-system-aarch64\n' "$expected" | sha256sum -c
sha256sum qemu-system-aarch64 > "$d/binary-before.sha256"
ninja -j4 tests/qtest/bcm2835-i2c-test tests/qtest/bcm2835-dma-test tests/qtest/bcm2835-ic-test tests/qtest/bcm2838-genet-test > "$d/qtest-build.log" 2>&1
sha256sum qemu-system-aarch64 > "$d/binary-after.sha256"
cmp "$d/binary-before.sha256" "$d/binary-after.sha256"
cp qemu-system-aarch64 "$top/runtime/"
cp tests/qtest/{bcm2835-i2c-test,bcm2835-dma-test,bcm2835-ic-test,bcm2838-genet-test} "$top/runtime/tests/qtest/"
cd "$top/runtime"
sha256sum qemu-system-aarch64 tests/qtest/* > SHA256SUMS
cp SHA256SUMS "$d/runtime.sha256"
ldd qemu-system-aarch64 > "$d/ldd.txt"
