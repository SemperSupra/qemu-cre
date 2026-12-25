#!/bin/bash
# SPDX-License-Identifier: MIT
set -euo pipefail
cell="$1"; src=qualification/open-linux-graphics
mkdir -p evidence guest/{bin,sbin,usr/bin,usr/sbin,dev,proc,sys,tmp,run}
root="$(realpath guest)"
rel="$(find /lib/modules -mindepth 1 -maxdepth 1 -type d -printf '%f\n' | sort -V | tail -1)"
test -n "$rel"; test -f "/boot/vmlinuz-$rel"
printf '%s\n' "$rel" > evidence/kernel.txt
cp "/boot/vmlinuz-$rel" kernel
sha256sum kernel > evidence/kernel-sha.txt
cp /bin/busybox "$root/bin/busybox"
for x in sh mount mkdir sleep cat ls od tr echo poweroff;do ln -s busybox "$root/bin/$x";done
add_file(){ cp -L --parents "$1" "$root"; }
add_binary(){ local f="$1"; add_file "$f"; while read -r lib;do if [ -f "$lib" ];then add_file "$lib";fi;done < <(ldd "$f" 2>/dev/null | awk '/=> \//{print $3} /^[[:space:]]*\/[^ ]+/{print $1}'); }
add_binary "$(command -v modprobe)"
mkdir -p "$root/lib/modules/$rel"
cp -L /lib/modules/"$rel"/modules.* "$root/lib/modules/$rel/"
for module in virtio_pci virtio_gpu; do
  modprobe -S "$rel" --show-depends "$module" | tee -a evidence/module-deps.txt
  while read -r p;do add_file "$p";done < <(modprobe -S "$rel" --show-depends "$module" | awk '$1=="insmod"{print $2}')
done
cc -std=c11 -O2 -Wall -Wextra "$src/display.c" -lEGL -lGLESv2 -lgbm -o /tmp/open-display
add_binary /tmp/open-display
if [ "$cell" = virgl ];then
  # Mesa GBM loads this backend dynamically; ldd of libgbm cannot discover it.
  gbm=/usr/lib/x86_64-linux-gnu/gbm/dri_gbm.so
  test -f "$gbm"
  add_binary "$gbm"
  printf 'Guest GBM backend: %s\n' "$gbm" > evidence/gbm-backend.txt
  add_binary /usr/lib/x86_64-linux-gnu/dri/virtio_gpu_dri.so
  add_binary /usr/lib/x86_64-linux-gnu/libEGL_mesa.so.0
  add_file /usr/share/glvnd/egl_vendor.d/50_mesa.json
elif [ "$cell" = venus ];then
  cc -std=c11 -O2 -Wall -Wextra "$src/venus.c" -lvulkan -o /tmp/open-venus
  add_binary /tmp/open-venus
  add_binary /usr/lib/x86_64-linux-gnu/libvulkan_virtio.so
  mapfile -t icds < <(dpkg -L mesa-vulkan-drivers | grep -E '/virtio_icd[^/]*\.json$')
  test "${#icds[@]}" = 1
  add_file "${icds[0]}"
  printf '%s\n' "${icds[0]}" > "$root/venus-manifest"
fi
printf '%s\n' "$cell" > "$root/cell"
cat > "$root/init" <<'INIT'
#!/bin/sh
export PATH=/bin:/sbin:/usr/bin:/usr/sbin
mount -t devtmpfs devtmpfs /dev
mount -t proc proc /proc
mount -t sysfs sysfs /sys
echo GUEST_OPEN_LINUX
modprobe virtio_pci || echo MODULE_PCI_FAIL
modprobe virtio_gpu || echo MODULE_GPU_FAIL
sleep 2
ls -l /dev/dri /dev/fb0
cell=$(cat /cell)
case "$cell" in
  2d|virgl) /tmp/open-display "$cell"; rc=$?;;
  venus) export VK_DRIVER_FILES=$(cat /venus-manifest); export VK_ICD_FILENAMES="$VK_DRIVER_FILES"; /tmp/open-venus A /tmp/output.rgba; rc=$?; if [ "$rc" = 0 ];then echo -n PIXELS=; od -An -v -tx1 /tmp/output.rgba | tr -d ' \n';echo;fi;;
  *) rc=99;;
esac
echo "FIXTURE_EXIT=$rc"
while :; do sleep 2;done
INIT
chmod +x "$root/init"
(cd "$root"; find . -print0 | cpio --null -o -H newc 2>/dev/null) > guest.cpio
# Add only synthetic initramfs device-node metadata, not host device nodes.
python3 - <<'PY' >> guest.cpio
import sys
def entry(name,mode,ino,major=0,minor=0):
    name=name.encode()+b"\x00"
    fields=[ino,mode,0,0,1,0,0,0,0,major,minor,len(name),0]
    b=b"070701"+b"".join(f"{n:08x}".encode() for n in fields)+name
    return b+b"\x00"*((-len(b))%4)
sys.stdout.buffer.write(entry("dev/console",0o20600,1,5,1)+entry("dev/null",0o20666,2,1,3)+entry("TRAILER!!!",0,3))
PY
gzip -1 -c guest.cpio > guest.cpio.gz
sha256sum guest.cpio.gz > evidence/initramfs-sha.txt
