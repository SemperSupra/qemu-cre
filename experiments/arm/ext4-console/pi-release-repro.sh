#!/bin/bash
set -euo pipefail
export LC_ALL=C TZ=UTC SOURCE_DATE_EPOCH=1760000000 CCACHE_DISABLE=1
top=$PWD
e=$top/work/evidence
mkdir -p "$e"
bash experiments/arm/ext4-console/pi-release-integrated.sh
cd donor
d="$e/repro"; mkdir -p "$d"
cp out/qemu-system-aarch64 "$RUNNER_TEMP/pi-first"
gcc --version > "$d/toolchain.txt"
ld --version >> "$d/toolchain.txt"
dpkg-query -W > "$d/packages.txt"
sha256sum "$RUNNER_TEMP/pi-first" > "$d/first.sha256"
readelf -W -S -n "$RUNNER_TEMP/pi-first" > "$d/first.elf.txt"
mv out "$RUNNER_TEMP/pi-build-first"
mkdir out
cd out
../configure --target-list=aarch64-softmmu --without-default-features --enable-tcg --enable-fdt=system --enable-trace-backends=log --enable-tests --disable-werror --disable-docs --disable-install-blobs --extra-cflags=-O1 > "$d/configure-second.log" 2>&1
ninja -j"$(nproc)" qemu-system-aarch64 > "$d/build-second.log" 2>&1
sha256sum qemu-system-aarch64 > "$d/second.sha256"
readelf -W -S -n qemu-system-aarch64 > "$d/second.elf.txt"
if cmp -s "$RUNNER_TEMP/pi-first" qemu-system-aarch64; then echo identical > "$d/full.txt"; else echo different > "$d/full.txt"; fi
strip --strip-debug -o "$RUNNER_TEMP/pi-first-stripped" "$RUNNER_TEMP/pi-first"
strip --strip-debug -o "$RUNNER_TEMP/pi-second-stripped" qemu-system-aarch64
sha256sum "$RUNNER_TEMP/pi-first-stripped" "$RUNNER_TEMP/pi-second-stripped" > "$d/stripped.sha256"
if cmp -s "$RUNNER_TEMP/pi-first-stripped" "$RUNNER_TEMP/pi-second-stripped"; then echo identical > "$d/stripped.txt"; else echo different > "$d/stripped.txt"; fi
diff -u "$d/first.elf.txt" "$d/second.elf.txt" > "$d/elf.diff" || test "$?" = 1
python3 - "$RUNNER_TEMP/pi-first" qemu-system-aarch64 > "$d/section-diffs.txt" <<'PY'
import subprocess,sys,hashlib
from pathlib import Path
import tempfile
with tempfile.TemporaryDirectory() as d:
    for s in (".text",".rodata",".data",".debug_info",".debug_line",".note.gnu.build-id"):
        hs=[]
        for i,p in enumerate(sys.argv[1:]):
            f=Path(d)/str(i); f.unlink(missing_ok=True)
            subprocess.run(["objcopy","--dump-section",s+"="+str(f),p,str(f)+".elf"],check=False,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            hs.append(hashlib.sha256(f.read_bytes()).hexdigest() if f.exists() else "missing")
        print(s,*hs, "same" if hs[0]==hs[1] else "different")
PY
