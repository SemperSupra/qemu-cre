#!/bin/bash
set -euo pipefail
top=$PWD; d=$top/work/consumer; mkdir -p "$d"
trap 'rc=$?; echo "$rc" > "$d/exit.txt"' EXIT
git rev-parse HEAD > "$d/source.txt"
gh run download "$GITHUB_RUN_ID" --name pi-release-runtime --dir runtime --repo "$GITHUB_REPOSITORY"
sudo apt-get update -qq
sudo apt-get install -y --no-install-recommends libglib2.0-0t64 libpixman-1-0 libfdt1 zlib1g
cd runtime
chmod +x qemu-system-aarch64 tests/qtest/*
sha256sum -c SHA256SUMS > "$d/before.txt"
cp SHA256SUMS "$d/runtime.sha256"
printf '%s  qemu-system-aarch64\n' f547e0aba6bf8ac475514c0e0e6789148d2e92cb1632c738142253a6e937a000 | sha256sum -c
export QTEST_QEMU_BINARY="$PWD/qemu-system-aarch64"
for pair in bcm2835-i2c:3 bcm2835-dma:1 bcm2835-ic:2 bcm2838-genet:2; do
 name=${pair%:*}; n=${pair#*:}
 for rep in 1 2; do
  timeout 120 "tests/qtest/$name-test" --tap > "$d/$name-$rep.tap" 2> "$d/$name-$rep.stderr"
  grep -Fx "1..$n" "$d/$name-$rep.tap"
  test "$(grep -c '^ok ' "$d/$name-$rep.tap")" = "$n"
  ! grep -Eq '^not ok|^Bail out!' "$d/$name-$rep.tap"
 done
done
python3 "$top/experiments/arm/ext4-console/pi-release-retire.py" "$PWD/qemu-system-aarch64" "$d/lifecycle"
sha256sum -c SHA256SUMS > "$d/after.txt"
cmp "$d/before.txt" "$d/after.txt"
