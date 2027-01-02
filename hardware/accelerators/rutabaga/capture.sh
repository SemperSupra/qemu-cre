set -euo pipefail
d=hardware/accelerators/rutabaga
mkdir reference
for n in build.sh guest.c guest.sh caps.c qemu.sh; do
 curl --retry 3 -fsSL "https://raw.githubusercontent.com/SemperSupra/agent-dispatch/81919b58a273bff4cdbfdef0e53d28cf8f14189f/reference/$n" -o "reference/$n"
done
sha256sum -c hardware/accelerators/rutabaga/source.sha256
export PATH="$ANDROID_HOME/cmdline-tools/latest/bin:$PATH"
sdkmanager 'system-images;android-34;default;arm64-v8a' >/tmp/install
img="$ANDROID_HOME/system-images/android-34/default/arm64-v8a"
gzip -dc "$img/kernel-ranchu" >kernel
sha256sum kernel "$img/ramdisk.img" "$img/system.img"
cc=$(find "$ANDROID_HOME/ndk" -name aarch64-linux-android34-clang|sort -V|tail -1)
"$cc" "$d/boundary.c" -landroid -lGLESv2 -lEGL -o probe
sha256sum probe
sudo apt-get update -qq
sudo apt-get install -y gdisk libgles1 >/dev/null
sed -i '/^ *bash reference\/guest.sh/d' reference/build.sh
OPT=O2 bash reference/build.sh
truncate -s 34M meta.img
sgdisk -n 1:2048:67583 -c 1:metadata meta.img
mkfs.ext4 -q -F -b 4096 -O ^orphan_file -L metadata meta.fs 8192
mkfs.ext4 -q -F -b 4096 -O encrypt,^quota,verity,^orphan_file -L userdata data.img 524288
for f in metadata_file:meta.fs system_data_root_file:data.img;do
 printf 'u:object_r:%s:s0\0' "${f%:*}" >label
 debugfs -w -R 'ea_set -f label / security.selinux' "${f#*:}"
done
dd if=meta.fs of=meta.img bs=1M seek=1 conv=notrunc status=none
export LD_LIBRARY_PATH=$PWD/runtime
export LIBGL_ALWAYS_SOFTWARE=1 EGL_PLATFORM=surfaceless
mkfifo tty.in tty.out
args=()
i=31
for f in data.img meta.img "$img/system.img";do
 args+=(-drive "if=none,id=d$i,file=$f,format=raw,snapshot=on" -device "virtio-blk-device,drive=d$i,bus=virtio-mmio-bus.$i")
 i=$((i-1))
done
runtime/qemu-system-aarch64 -trace enable=virtio_gpu_cmd_ctx*,file=gpu -machine virt,gic-version=3,virtualization=on -cpu cortex-a57 -smp 2 -m 3072 -nic none -nodefaults -display none -monitor none -no-reboot -serial file:serial -global virtio-mmio.force-legacy=false "${args[@]}" -device virtio-serial-device,bus=virtio-mmio-bus.27,id=vs -chardev pipe,id=s,path=tty -device virtconsole,bus=vs.0,nr=0,chardev=s -device virtio-gpu-rutabaga-pci,hostmem=256M,blob=on,gfxstream-vulkan=on,x-gfxstream-gles=on,x-gfxstream-composer=on -kernel kernel -initrd "$img/ramdisk.img" -append 'console=ttyAMA0 rdinit=/init panic=1 printk.devkmsg=on fw_devlink=on enforcing=1 androidboot.hardware=ranchu androidboot.console=hvc0 androidboot.hardwareegl=emulation androidboot.qemu.gltransport=virtio-gpu-asg androidboot.boot_devices=a003e00.virtio_mmio,a003c00.virtio_mmio,a003a00.virtio_mmio' 2>renderer &
pid=$!
trap 'kill "$pid" || true; wait "$pid" || true; for f in serial gpu renderer; do if test -f "$f"; then cp "$f" "out/$f"; fi; done; grep -aE "first stage started|second stage started|started service .console|Kernel panic|Failed to mount|cap set|Failed to open" serial |tail -18;tail -3 renderer' EXIT
timeout 500 python3 -u "$d/capture.py" | tee out/attempts.log
grep -aE 'hwcomposer|surfaceflinger' serial | tail -40 || true
grep -aE 'ctx_create|ctx_destroy' gpu |tail -40 || true
