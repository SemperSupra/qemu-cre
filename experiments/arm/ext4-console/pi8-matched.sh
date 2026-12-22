#!/bin/bash
# SPDX-License-Identifier: MIT
set -euo pipefail
top=$PWD
mkdir -p work/evidence bin/{control,fixed} donor
e=$PWD/work/evidence
git rev-parse HEAD > "$e/source.txt"
sudo apt-get update -qq
sudo apt-get install -y --no-install-recommends libglib2.0-dev libpixman-1-dev libfdt-dev zlib1g-dev ninja-build meson python3-venv python3-tomli python3-pip device-tree-compiler dpkg-dev gcc-aarch64-linux-gnu bc flex bison libssl-dev libelf-dev cpio rsync
python3 experiments/arm/ext4-console/verify_bundle.py verify "$top/reference" 92f86737423b96aa2819297f7f4a0c8c33d8c4bd620b62e1bda80e9d261095cb > "$e/bundle-validation.json"
grep -Fx 9be2259b31f2676e440d9bee02919a9a8fea6e5b "$top/reference/source.txt"
cp "$top/reference/Image" "$top/work/candidate-kernel"
cp "$top/reference/cre_live.ko" "$top/work/cre_live.ko"
cp "$top/reference/release" "$top/reference/kernel-candidate.patch" "$top/reference/module-info.txt" "$top/reference/manifest.json" "$e/"
printf '%s\n' 'b801aa328c2ca5ed068d460341e4105e5d0ee7b24a2fbca32f3351a6615f8e86  work/candidate-kernel' '966ff2291647deeaf6752dff3ded52fcde9e78da0bb7ea75d914dd0efa533f29  work/cre_live.ko' > "$e/same-binary.sha256"
sha256sum -c "$e/same-binary.sha256" | tee "$e/binary-before.txt"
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
    timeout 280 docker run --rm --cpus=2 --memory=2g --pids-limit=384 --mount "type=bind,source=$PWD,target=/out" -i "$base" bash -s < "$here/soak-root.sh"
    cd "$top"
    mv work work-seed
    mkdir -p matched-evidence
    case "$1" in
      cpu) modes=(cpu1 cpu cpu cpu1);;
      file) modes=(filebuf fileio fileio filebuf);;
      *) exit 2;;
    esac
    printf '%s\n' "$1" > matched-evidence/lane.txt
    git rev-parse HEAD > matched-evidence/source.txt
    token=$(python3 -c 'import secrets; print(secrets.token_hex(16))')
    printf '%s\n' "$token" > matched-evidence/session.txt
    declare -A seen
    for i in 0 1 2 3; do
      mode="${modes[i]}"
      rep=$((1+${seen[$mode]:-0}))
      seen[$mode]=$rep
      test ! -e work
      cp -a --reflink=auto work-seed work
      printf '%s\n' "$mode" > work/evidence/order
      printf '%s\t%s\t%s\t%s\n' "$token" "$i" "$mode" "$rep" > work/evidence/phase.tsv
      sha256sum -c work/evidence/same-binary.sha256 > work/evidence/binary-before.txt
      rc=0
      (cd work; timeout 620 python3 -B "$here/soak.py" "$mode") || rc=$?
      if test "$rc" -eq 0; then
        sha256sum -c work/evidence/same-binary.sha256 > work/evidence/binary-after.txt || rc=$?
        printf '%s\n' 'b801aa328c2ca5ed068d460341e4105e5d0ee7b24a2fbca32f3351a6615f8e86  work/kernel' | sha256sum -c - > work/evidence/runtime-kernel-after.txt || rc=$?
      fi
      printf '%s\t%s\t%s\t%s\n' "$i" "$mode" "$rep" "$rc" >> matched-evidence/status.tsv
      python3 -m zipfile -c "matched-evidence/pi8r-$mode-$rep.zip" work/evidence/*
      test "$rc" -eq 0 || exit "$rc"
      # Only this disposable, freshly copied fixture directory is removed.
      rm -rf -- work
    done
