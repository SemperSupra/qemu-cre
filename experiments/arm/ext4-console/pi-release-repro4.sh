#!/bin/bash
set -euo pipefail
export LC_ALL=C TZ=UTC SOURCE_DATE_EPOCH=1760000000 CCACHE_DISABLE=1
arm=${PI_REPRO_ARM:?}
flags='-O1 -march=x86-64 -mtune=generic'
case "$arm" in
 python-replica|sorted-decoder) export PYTHONHASHSEED=0 ;;
 *) exit 2 ;;
esac
top=$PWD; d=$top/work/evidence; here=$top/experiments/arm/ext4-console
mkdir -p "$d"
trap 'rc=$?; echo "$rc" > "$d/exit.txt"' EXIT
git rev-parse HEAD > "$d/source.txt"
printf "%s\n" "$arm" > "$d/arm.txt"
sudo apt-get update -qq
sudo apt-get install -y --no-install-recommends libglib2.0-dev libpixman-1-dev libfdt-dev zlib1g-dev ninja-build meson python3-venv python3-tomli python3-pip device-tree-compiler
gcc --version > "$d/toolchain.txt"; ld --version >> "$d/toolchain.txt"; dpkg-query -W > "$d/packages.txt"
(cd /proc; grep -m1 'model name' cpuinfo) > "$d/cpu.txt"
cd donor
test "$(git rev-parse HEAD)" = 9751c62358073580cbf330a4df22077a7c6a407c
patch -p1 --fuzz=0 < "$here/rc2.patch"
python3 "$here/install.py"
if test "$arm" = sorted-decoder; then
 python3 - <<'PY'
from pathlib import Path
p=Path("scripts/decodetree.py"); s=p.read_text(); old="            r.extend(ordered)\n"; new="            r.extend(sorted(ordered))\n"
if s.count(old)!=1: raise ValueError("pinned unsorted topological tie")
p.write_text(s.replace(old,new))
PY
fi
configure() {
 ../configure --target-list=aarch64-softmmu --without-default-features --enable-tcg --enable-fdt=system --enable-trace-backends=log --enable-tests --disable-werror --disable-docs --disable-install-blobs --extra-cflags="$flags"
}
# Stage dependency checkout before either measured configure/build.
mkdir out; cd out; configure > "$d/prefetch.log" 2>&1; cd ..
mv out "$RUNNER_TEMP/pi-config-prefetch"
git status --porcelain=v1 > "$d/source-status.txt"
git diff --binary > "$d/source.diff"
for s in keycodemapdb berkeley-softfloat-3 berkeley-testfloat-3; do git -C "subprojects/$s" rev-parse HEAD; done > "$d/subprojects.txt"
for n in 1 2; do
 if test "$arm" = sorted-decoder; then if test "$n" = 1; then export PYTHONHASHSEED=1; else export PYTHONHASHSEED=7; fi; fi
 printf "%s\n" "$PYTHONHASHSEED" > "$d/python-hash-seed-$n.txt"
 mkdir out; cd out
 configure > "$d/configure-$n.log" 2>&1
 ninja -t commands qemu-system-aarch64 > "$d/commands-$n.txt"
 ninja -j4 qemu-system-aarch64 > "$d/build-$n.log" 2>&1
 sha256sum qemu-system-aarch64 > "$d/binary-$n.sha256"
 find . -type f -name '*.o' -print0 | sort -z | xargs -0 -r sha256sum > "$d/objects-$n.sha256"
 find . -type f \( -name '*.c' -o -name '*.h' -o -name '*.inc' \) -print0 | sort -z | xargs -0 -r sha256sum > "$d/generated-source-$n.sha256"
 readelf -W -S -n qemu-system-aarch64 > "$d/elf-$n.txt"
 nm -S --size-sort qemu-system-aarch64 > "$RUNNER_TEMP/pi-symbols-$n"
 find . -maxdepth 2 -type f \( -name 'config-host.h' -o -name 'qemu-version.h' -o -name '*config-target.h' \) -print0 | sort -z | xargs -0 -r sha256sum > "$d/generated-$n.sha256"
 cp qemu-system-aarch64 "$RUNNER_TEMP/pi-repro-$n"
 cd ..
 mv out "$RUNNER_TEMP/pi-repro-build-$n"
 git status --porcelain=v1 > "$d/source-status-$n.txt"
 cmp "$d/source-status.txt" "$d/source-status-$n.txt"
done
for what in commands generated elf; do
 case "$what" in commands) suffix=txt;; generated) suffix=sha256;; elf) suffix=txt;; esac
 if cmp -s "$d/$what-1.$suffix" "$d/$what-2.$suffix"; then echo same; else echo different; fi > "$d/$what-comparison.txt"
done
if cmp -s "$RUNNER_TEMP/pi-repro-1" "$RUNNER_TEMP/pi-repro-2"; then echo identical; else echo different; fi > "$d/full.txt"
diff -u "$RUNNER_TEMP/pi-symbols-1" "$RUNNER_TEMP/pi-symbols-2" > "$RUNNER_TEMP/pi-symbols.diff" || test "$?" = 1
head -1000 "$RUNNER_TEMP/pi-symbols.diff" > "$d/symbols.diff"

python3 - "$d" "$RUNNER_TEMP" <<'PY'
import hashlib,json, pathlib,subprocess,sys,tempfile
d,tmp=map(pathlib.Path,sys.argv[1:])
def read(f):
    return {p:h for h,p in (x.split(maxsplit=1) for x in f.read_text().splitlines())}
def compare(key):
    a,b=[read(d/f'{key}-{i}.sha256') for i in [1,2]]
    return {'counts':[len(a),len(b)],'only_first':sorted(a.keys()-b.keys()),'only_second':sorted(b.keys()-a.keys()),'different':sorted(k for k in a.keys()&b.keys() if a[k]!=b[k])}
o=compare('objects');g=compare('generated-source');sections=[]
with tempfile.TemporaryDirectory() as t:
    for path in o['different'][:24]:
        pair=[]
        for i in [1,2]:
            obj=tmp/f'pi-repro-build-{i}'/path
            f=pathlib.Path(t)/f'section-{i}'
            f.unlink(missing_ok=True)
            out=subprocess.run(['objcopy','--dump-section','.text='+str(f),str(obj),str(f)+'.obj'],capture_output=True)
            pair.append({'size':obj.stat().st_size,'text_sha256':hashlib.sha256(f.read_bytes()).hexdigest() if f.exists() else None,'returncode':out.returncode})
        sections.append({'path':path,'blocks':pair})
(d/'localization.json').write_text(json.dumps({'objects':o,'generated_source':g,'first_24_changed_text':sections},indent=2))
PY
