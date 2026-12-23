set -euo pipefail
export LC_ALL=C TZ=UTC SOURCE_DATE_EPOCH=1704067200
umask 022
base="$PWD"; d="$base/hardware/accelerators/rutabaga"
mkdir -p out
(cd "$d" && python3 -B -m unittest -v test_hos_repro03_witness && python3 -BO -m unittest -v test_hos_repro03_witness) >out/repro03-unit.log 2>&1
# Exact previous producer and unchanged generic fixture, first build and both restores.
first_status=0
bash "$d/hos_repro02.sh" || first_status=$?
printf '%s\n' "$first_status" >out/repro03-first.status
test -x qb/qemu-system-aarch64 && test -f runtime/qemu-system-aarch64
python3 "$d/hos_repro03_witness.py" capture "$base" >out/repro03-build-a.json
python3 "$d/hos_repro02_elf.py" qb/qemu-system-aarch64 >out/repro03-elf-a.json
sha256sum runtime/qemu-system-aarch64 >out/repro03-stripped-a.sha256
# Reuse precisely the configure/ninja commands from the already-normalized donor,
# not a separate handwritten configure. No package/dependency download step is repeated.
python3 - <<'PY'
from pathlib import Path
lines=Path('reference/qemu.sh').read_text().splitlines()
configure=[l for l in lines if l.startswith('../qemu-10.2.0/configure ')]
ninja=[l for l in lines if l.startswith('ninja -j4 qemu-system-aarch64 ')]
if len(configure)!=1 or len(ninja)!=1:raise ValueError('donor configure/build drift')
Path('repro03-commands.sh').write_text('set -euo pipefail\n'+configure[0]+'\n'+ninja[0]+'\n')
PY
sha256sum repro03-commands.sh >out/repro03-commands.sha256
# Preserve first-build hash receipts before freeing only runner-owned QEMU build tree.
df -h . >out/repro03-disk-before.txt
mv qb qb-first
rm -rf -- qb-first
mkdir qb
export OPT=O2 PKG_CONFIG_PATH="$base/stage/lib/pkgconfig" LD_LIBRARY_PATH="$base/stage/lib"
export LIBGL_ALWAYS_SOFTWARE=1 EGL_PLATFORM=surfaceless
# The QEMU source tar and existing stage stay in place. Disallow online pip resolution.
second_status=0
(cd qb; PIP_NO_INDEX=1 bash "$base/repro03-commands.sh") || second_status=$?
printf '%s\n' "$second_status" >out/repro03-second.status
for x in config qbuild; do if test -f "/tmp/$x"; then tail -80 "/tmp/$x" >"out/repro03-$x-tail.log"; fi; done
test "$second_status" -eq 0
python3 "$d/hos_repro03_witness.py" capture "$base" >out/repro03-build-b.json
python3 "$d/hos_repro02_elf.py" qb/qemu-system-aarch64 >out/repro03-elf-b.json
python3 "$d/hos_repro03_witness.py" compare out/repro03-build-a.json out/repro03-build-b.json >out/repro03-comparison.json
# Reuse exact kernel/initrd and same retirement-host fixture, replacing only QEMU.
mkdir replay-second
cp -a runtime replay-second/runtime
cp qb/qemu-system-aarch64 replay-second/runtime/qemu-system-aarch64
strip replay-second/runtime/qemu-system-aarch64
sha256sum replay-second/runtime/qemu-system-aarch64 >out/repro03-stripped-b.sha256
ln -s "$base/kernel" "$base/root.gz" replay-second/
mkdir replay-second/out
smoke_status=0
(cd replay-second; export LD_LIBRARY_PATH="$PWD/runtime"; python3 -u "$d/hos_retirement_host.py" "$BLOCK") || smoke_status=$?
printf '%s\n' "$smoke_status" >out/repro03-smoke.status
mv replay-second/out out/repro03-second-smoke
sha256sum kernel root.gz >out/repro03-final-guest.sha256
# Eligibility requires both clean builds and exact observed linked+stripped hashes,
# frozen QEMU source/stage, and unchanged original and second fixture gates.
python3 - <<'PY'
import json
from pathlib import Path
q=json.loads(Path('out/repro03-comparison.json').read_text())
a=Path('out/repro03-stripped-a.sha256').read_text().split()[0]
b=Path('out/repro03-stripped-b.sha256').read_text().split()[0]
q['stripped_same']=a==b
q['first_status']=int(Path('out/repro03-first.status').read_text())
q['smoke_status']=int(Path('out/repro03-smoke.status').read_text())
q['within_allocation_gate']=q['linked_same'] and q['stripped_same'] and q['qemu_tar_same'] and q['counts']['stage']==q['counts']['source']==0 and q['first_status']==q['smoke_status']==0
Path('out/repro03-disposition.json').write_text(json.dumps(q,sort_keys=True,indent=2)+'\n')
if not q['within_allocation_gate']:raise SystemExit(1)
PY
