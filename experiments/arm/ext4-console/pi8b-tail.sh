#!/bin/bash
# SPDX-License-Identifier: MIT
set -euo pipefail
top=$PWD
case "$PI_TAIL_ORDER" in warm-first|direct-first|cold-first|guest|trace) ;; *) exit 6;; esac
mkdir -p work/evidence bin/{control,fixed} donor
case "$1" in fio) want=2f5a7c7d9fd8092150fe6efd62b9ff091275c0b0b7a39a80ee259fd294da0b3a ;; stress-ng) want=672aa78440e59fa25a4f81bce43c7f28c34de32b606b8a75c7f83a7c51878ac3 ;; *) exit 2 ;; esac
printf "%s  package-reference/selected.sha256\n" "$want" | sha256sum -c -
cp -r package-reference work/
e=$PWD/work/evidence
git rev-parse HEAD > "$e/source.txt"
sudo apt-get update -qq
sudo apt-get install -y --no-install-recommends libglib2.0-dev libpixman-1-dev libfdt-dev zlib1g-dev ninja-build meson python3-venv python3-tomli python3-pip device-tree-compiler dpkg-dev gcc-aarch64-linux-gnu bc flex bison libssl-dev libelf-dev cpio rsync
python3 experiments/arm/ext4-console/verify_bundle.py verify "$top/reference" 92f86737423b96aa2819297f7f4a0c8c33d8c4bd620b62e1bda80e9d261095cb > "$e/bundle-validation.json"
grep -Fx 9be2259b31f2676e440d9bee02919a9a8fea6e5b "$top/reference/source.txt"
cp "$top/reference/Image" "$top/work/candidate-kernel"
python3 - "$top/reference/Image" > "$e/kernel-config.json" <<'PY'
import gzip,json,sys,hashlib
from pathlib import Path
b=Path(sys.argv[1]).read_bytes(); start=b.find(b"IKCFG_ST"); end=b.find(b"IKCFG_ED",start+8) if start>=0 else -1
out={"kernel_sha256":hashlib.sha256(b).hexdigest(),"embedded_config":"absent","config":{}}
if start>=0 and end>start:
    try:
        t=gzip.decompress(b[start+8:end]).decode();out["embedded_config"]="verified_gzip";out["config"]={line.split("=",1)[0]:line.split("=",1)[1] for line in t.splitlines() if "=" in line and line.startswith(("CONFIG_I2C","CONFIG_SENSORS_LM75","CONFIG_DMA","CONFIG_TRACING","CONFIG_FTRACE","CONFIG_EVENT_TRACING","CONFIG_MMC"))};out["explicit_not_set"]=[x for x in t.splitlines() if x.startswith(("# CONFIG_I2C","# CONFIG_SENSORS_LM75","# CONFIG_TRACING","# CONFIG_FTRACE","# CONFIG_EVENT_TRACING"))]
    except (OSError,EOFError,UnicodeError) as e:out["embedded_config"]="decode_failed";out["error"]=str(e)
print(json.dumps(out,indent=2))
PY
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
    timeout 480 docker run --rm -e PI_TAIL_ORDER --cpus=2 --memory=2g --pids-limit=384 --mount "type=bind,source=$PWD,target=/out" -i "$base" bash -s < "$here/pi8b-tail-root.sh"
    if test "$1" = stress-ng; then timeout 1500 python3 -B "$here/pi8b-endurance.py" "$1"; else timeout 850 python3 -B "$here/pi8b-file-phase.py" "$1"; fi
    python3 -B "$here/pi8b-endurance-smoke-check.py" "$1" "evidence/$1/uart1" | tee evidence/tool-smoke.json
    cd "$top"
    sha256sum -c "$e/same-binary.sha256" | tee "$e/binary-after.txt"
printf '%s\n' 'b801aa328c2ca5ed068d460341e4105e5d0ee7b24a2fbca32f3351a6615f8e86  work/kernel' | sha256sum -c - | tee "$e/runtime-kernel-after.txt"
