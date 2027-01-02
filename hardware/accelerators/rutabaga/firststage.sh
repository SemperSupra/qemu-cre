set -euo pipefail
export PATH="$ANDROID_HOME/cmdline-tools/latest/bin:$PATH"
sdkmanager 'system-images;android-34;default;arm64-v8a' >/tmp/install
sudo apt-get update -qq
sudo apt-get install -y --no-install-recommends qemu-system-arm >/tmp/packages
img="$ANDROID_HOME/system-images/android-34/default/arm64-v8a"
gzip -dc "$img/kernel-ranchu" >/tmp/Image
sha256sum /tmp/Image "$img/ramdisk.img" "$img/system.img" "$(command -v qemu-system-aarch64)"
qemu-system-aarch64 --version
echo "CPU $cpu"
rc=0
timeout 75 qemu-system-aarch64 -machine virt,gic-version=3 -accel tcg -cpu "$cpu" -smp 2 -m 3072 -nodefaults -display none -nic none -serial file:out/serial -no-reboot -kernel /tmp/Image -initrd "$img/ramdisk.img" -append 'console=ttyAMA0 earlycon=pl011,mmio32,0x09000000 rdinit=/init panic=1 ignore_loglevel printk.devkmsg=on androidboot.hardware=ranchu androidboot.console=ttyAMA0' || rc=$?
echo "EXIT $rc"
grep -aE 'Booting Linux|init first stage started|Kernel panic|Restarting system' out/serial
grep -aq 'init first stage started!' out/serial
if grep -aq 'Attempted to kill init!' out/serial;then exit 1;fi
