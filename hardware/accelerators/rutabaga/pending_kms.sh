set -euo pipefail
d=hardware/accelerators/rutabaga
mkdir -p reference out
(cd "$d" && python3 -B -m unittest -v test_pending_kms test_mode_cycle && python3 -BO -m unittest -v test_pending_kms test_mode_cycle) >out/oracle.log 2>&1
for n in build.sh guest.c guest.sh caps.c qemu.sh; do
 curl --retry 3 -fsSL "https://raw.githubusercontent.com/SemperSupra/agent-dispatch/81919b58a273bff4cdbfdef0e53d28cf8f14189f/reference/$n" -o "reference/$n"
done
sha256sum -c "$d/source.sha256"
export LIBGL_ALWAYS_SOFTWARE=1 EGL_PLATFORM=surfaceless
sed -i '/^ *bash reference\/guest.sh/d' reference/build.sh
OPT=O2 bash reference/build.sh
aarch64-linux-gnu-gcc -std=gnu11 -Wall -Wextra -Werror -fsyntax-only -I/usr/include/libdrm "$d/pending_kms.c"
aarch64-linux-gnu-gcc -std=gnu11 -Wall -Wextra -Werror -DCRE_VGEM_NO_SYSTEM_HEADER -fsyntax-only -I/usr/include/libdrm "$d/pending_kms.c"
cp "$d/pending_kms.c" reference/guest.c
python3 - <<'PY'
from pathlib import Path
src=Path('reference/guest.sh').read_text()
needle='for driver in virtio_pci virtio_gpu; do modprobe -d "$PWD/sysroot" -S "$v" --show-depends "$driver"; done'
replacement='''{ for driver in virtio_pci virtio_gpu; do modprobe -d "$PWD/sysroot" -S "$v" --show-depends "$driver"; done
 if modprobe -d "$PWD/sysroot" -S "$v" --show-depends vgem >/tmp/vgem-deps 2>/tmp/vgem-err; then
  cat /tmp/vgem-deps
 else
  echo "vgem module not available in stock guest" >&2
  cat /tmp/vgem-err >&2
 fi; }'''
if src.count(needle)!=1:raise SystemExit('pinned prepare shape changed')
src=src.replace(needle,replacement)
Path('prepare-guest.sh').write_text(src[:src.index('for test in plain android;do')])
PY
export profile=plain
bash prepare-guest.sh
export LD_LIBRARY_PATH="$PWD/runtime"
cp root/modules out/modules
sha256sum runtime/qemu-system-aarch64 runtime/*.so* kernel root.gz reference/guest.c prepare-guest.sh >out/p1-inputs.sha256
if compgen -G 'sysroot/boot/config-*' >/dev/null; then grep -E '^CONFIG_DRM_VGEM=|^# CONFIG_DRM_VGEM is not set|^CONFIG_DMABUF' sysroot/boot/config-* >out/kernel-config || true; fi
bad=0
for profile in plain rutabaga; do
 export profile
 if python3 -u "$d/pending_kms_host.py"; then
  python3 -B "$d/pending_kms_check.py" "out/scanout-$profile/serial" | tee "out/scanout-$profile/p1.json"
  python3 -BO "$d/pending_kms_check.py" "out/scanout-$profile/serial" | diff - "out/scanout-$profile/p1.json"
 else
  echo "P1_BACKEND_FAILED $profile"; bad=1
 fi
done
sha256sum -c out/p1-inputs.sha256
exit "$bad"
