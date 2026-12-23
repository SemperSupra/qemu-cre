set -euo pipefail
d=hardware/accelerators/rutabaga
mkdir -p out reference
(cd "$d" && python3 -B -m unittest -v test_hos_runtime_bundle test_hos_retirement test_hos_doe && python3 -BO -m unittest -v test_hos_runtime_bundle test_hos_retirement test_hos_doe) >out/pilot-unit.log 2>&1
{ uname -smr; lscpu; printf '\nAFFINITY\n'; grep -E '^(Cpus_allowed_list|Mems_allowed_list):' /proc/self/status; printf '\nCGROUP\n'; for f in /sys/fs/cgroup/cpu.max /sys/fs/cgroup/memory.max /sys/fs/cgroup/cpuset.cpus.effective; do printf '%s: ' "$f"; cat "$f" 2>/dev/null || echo UNKNOWN; done; printf '\nVIRTUALIZATION\n'; systemd-detect-virt || true; if test -c /dev/kvm; then echo KVM_DEVICE_PRESENT; else echo KVM_DEVICE_NOT_PRESENT; fi; } >out/census.txt
for n in build.sh guest.c guest.sh caps.c qemu.sh; do
 curl --retry 3 -fsSL "https://raw.githubusercontent.com/SemperSupra/agent-dispatch/81919b58a273bff4cdbfdef0e53d28cf8f14189f/reference/$n" -o "reference/$n"
done
sha256sum -c "$d/source.sha256"
export LIBGL_ALWAYS_SOFTWARE=1 EGL_PLATFORM=surfaceless
sed -i '/^ *bash reference\/guest.sh/d' reference/build.sh
OPT=O2 bash reference/build.sh
aarch64-linux-gnu-gcc -std=gnu11 -Wall -Wextra -Werror -fsyntax-only -I/usr/include/libdrm "$d/hos_doe_guest.c"
cp "$d/hos_doe_guest.c" reference/guest.c
sed '/^for test in plain android;do/,$d' reference/guest.sh >prepare-guest.sh
export profile=plain
bash prepare-guest.sh
export LD_LIBRARY_PATH="$PWD/runtime"
sha256sum runtime/qemu-system-aarch64 runtime/*.so* kernel root.gz reference/guest.c >out/pilot-inputs.sha256
runtime/qemu-system-aarch64 --version >out/pilot-qemu-version
dpkg-query -W -f='${Package} ${Version}\n' libdrm-dev gcc-aarch64-linux-gnu libc6-dev-arm64-cross mesa-vulkan-drivers >out/pilot-packages.txt 2>&1 || true
printf 'LIBGL_ALWAYS_SOFTWARE=%s\nEGL_PLATFORM=%s\nVK_ICD_FILENAMES=%s\n' "$LIBGL_ALWAYS_SOFTWARE" "$EGL_PLATFORM" "${VK_ICD_FILENAMES:-UNKNOWN}" >out/pilot-renderer-env.txt
if test -f vulkan/lvp_icd.json; then cp vulkan/lvp_icd.json out/pilot-lvp-icd.json; fi

# Binary payload remains local to this free-tier runner, never under out/.
base="$PWD"; d="$base/hardware/accelerators/rutabaga"
df -h . >out/bundle-storage.txt
python3 "$d/hos_runtime_bundle.py" pack "$base" "$base/local-runtime.tar" "$GITHUB_SHA" >out/bundle.json
digest=$(python3 -c 'import json;print(json.load(open("out/bundle.json"))["bundle_sha256"])')
status=0
for id in a b; do
  target="$base/hydrated-$id"
  python3 "$d/hos_runtime_bundle.py" restore "$base/local-runtime.tar" "$target" "$digest" >"$base/out/restore-$id.json"
  if test "$id" = a; then
    python3 "$d/hos_runtime_bundle.py" pack "$target" "$base/local-repacked.tar" "$GITHUB_SHA" >"$base/out/repack.json"
    cmp "$base/local-runtime.tar" "$base/local-repacked.tar"
    rm "$base/local-repacked.tar"
    cmp "$base/out/bundle.json" "$base/out/repack.json"
  fi
  (
    cd "$target" || exit 1; export LD_LIBRARY_PATH="$PWD/runtime"; mkdir out || exit 1
    for f in runtime/qemu-system-aarch64 runtime/*.so*;do ldd "$f" || exit 1;done >out/loader.txt
    if grep -F 'not found' out/loader.txt;then exit 1;fi
    python3 - <<'PY_DEP' || exit 1
from pathlib import Path
import hashlib,re
rows=set()
for l in Path('out/loader.txt').read_text().splitlines():
    m=re.search(r'(?:=>\s*|^\s*)(/[^\s]+)\s+\(',l)
    if m:
        p=Path(m.group(1))
        with p.open('rb') as f: rows.add((p.name,hashlib.file_digest(f,'sha256').hexdigest()))
Path('out/loader.sha256').write_text(''.join(f'{h}  {n}\n' for n,h in sorted(rows)))
PY_DEP
    test -s out/loader.sha256 || exit 1
    python3 -u "$d/hos_retirement_host.py" "$BLOCK"
  ) || status=1
  python3 "$d/hos_runtime_bundle.py" verify "$target" "$base/out/bundle.json" >"$base/out/post-$id.txt" || status=1
  mv "$target/out" "$base/out/hydrated-$id"
  rm -rf "$target"
done
cmp "$base/out/hydrated-a/loader.sha256" "$base/out/hydrated-b/loader.sha256" || status=1
sha256sum -c out/pilot-inputs.sha256 || status=1
rm "$base/local-runtime.tar"
exit "$status"
