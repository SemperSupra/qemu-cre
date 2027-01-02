set -euo pipefail
d=hardware/accelerators/rutabaga
mkdir -p reference out
python3 -B -m unittest discover -v -s "$d" -p test_pending_source.py
python3 -BO -m unittest discover -s "$d" -p test_pending_source.py
sudo apt-get update -qq
sudo apt-get install -y --no-install-recommends qemu-system-arm gcc-aarch64-linux-gnu libc6-dev-arm64-cross libdrm-dev cpio gzip curl
qemu-system-aarch64 --version | tee out/qemu-version
sha256sum "$(command -v qemu-system-aarch64)" | tee out/qemu.sha256
aarch64-linux-gnu-gcc --version | head -1 >out/cc-version
aarch64-linux-gnu-gcc -std=gnu11 -Wall -Wextra -Werror -fsyntax-only -I/usr/include/libdrm "$d/pending_source.c"
aarch64-linux-gnu-gcc -std=gnu11 -Wall -Wextra -Werror -DCRE_VGEM_NO_SYSTEM_HEADER -fsyntax-only -I/usr/include/libdrm "$d/pending_source.c"
curl --retry 3 -fsSL "https://raw.githubusercontent.com/SemperSupra/agent-dispatch/81919b58a273bff4cdbfdef0e53d28cf8f14189f/reference/guest.sh" -o reference/guest.sh
grep ' reference/guest.sh$' "$d/source.sha256" | sha256sum -c -
cp "$d/pending_source.c" reference/guest.c
# Reuse pinned stock guest preparation, adding only optional stock guest vgem module.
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
start=src.index('for test in plain android;do')
Path('prepare-guest.sh').write_text(src[:start])
PY
bash prepare-guest.sh
cp root/modules out/modules
sha256sum kernel root.gz reference/guest.c prepare-guest.sh >out/guest.sha256
if compgen -G 'sysroot/boot/config-*' >/dev/null; then grep -E '^CONFIG_DRM_VGEM=|^# CONFIG_DRM_VGEM is not set|^CONFIG_DMABUF' sysroot/boot/config-* >out/kernel-config || true; fi
timeout 120 qemu-system-aarch64 -machine virt -cpu max -smp 2 -m 1024 -nodefaults -nic none -display none -no-reboot -kernel kernel -initrd root.gz -append 'console=ttyAMA0 rdinit=/init panic=1' -device virtio-gpu-pci -serial file:out/serial >out/host 2>&1
python3 -B "$d/pending_source_check.py" out/serial | tee out/result.json
python3 -BO "$d/pending_source_check.py" out/serial | diff - out/result.json
