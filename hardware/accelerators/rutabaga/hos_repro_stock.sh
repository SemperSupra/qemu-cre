#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C TZ=UTC
here=$(cd "$(dirname "$0")" && pwd)
repo=$PWD
mkdir -p out
cp "$1" out/pins.json
work=$(mktemp -d)
trap 'sudo rm -rf "$work"' EXIT
cd "$work"
python3 "$here/hos_repro_consume.py" "$repo/out/pins.json"
sudo apt-get update -qq
sudo apt-get install -y --no-install-recommends "./qemu.deb" cpio binutils > "$repo/out/install.log" 2>&1
dpkg-deb -x qemu.deb qemu-pkg
dpkg-deb -x kernel.deb kernel-pkg
mkdir -p payload/{bin,libs,data,guest} root/{dev,proc}
qemu=$(command -v qemu-system-x86_64)
cmp "$qemu" qemu-pkg/usr/bin/qemu-system-x86_64
cp -L "$qemu" payload/bin/qemu
readelf -l "$qemu" > "$repo/out/qemu-elf.txt"
loader=$(sed -n 's/.*Requesting program interpreter: \([^]]*\).*$/\1/p' "$repo/out/qemu-elf.txt")
test -n "$loader" && test -f "$loader"
cp -L "$loader" payload/bin/loader
ldd "$qemu" > "$repo/out/ldd.txt"
! grep -q 'not found' "$repo/out/ldd.txt"
awk '/=> \// {print $3} /^[[:space:]]*\// {print $1}' "$repo/out/ldd.txt" | sort -u > "$repo/out/ldd-paths.txt"
while IFS= read -r lib; do
  test -f "$lib"
  dest=payload/libs/$(basename "$lib")
  if test -e "$dest"; then cmp "$lib" "$dest"; else cp -L "$lib" "$dest"; fi
done < "$repo/out/ldd-paths.txt"
cp -aL /usr/share/qemu/. payload/data/
if test -d /usr/share/seabios; then
  mkdir -p payload/seabios
  cp -aL /usr/share/seabios/. payload/seabios/
fi
module=/usr/lib/x86_64-linux-gnu/qemu
if test -d "$module"; then mkdir -p payload/modules; cp -aL "$module"/. payload/modules/; fi
# Include actual kernel bytes and a normalized guest initrd.
mapfile -t kernels < <(find kernel-pkg/boot -maxdepth 1 -type f -name 'vmlinuz-*' | sort)
test ${#kernels[@]} -eq 1
cp "${kernels[0]}" payload/guest/kernel
as --64 -o init.o "$here/hos_repro_init.S"
ld -m elf_x86_64 --build-id=none -nostdlib -static -o root/init init.o
sudo mknod root/dev/console c 5 1
sudo chmod 600 root/dev/console
chmod 755 root root/dev root/proc root/init
sudo find root -exec touch -h -d @1 {} +
(cd root; find . -print0 | sort -z | cpio --null -o -H newc --reproducible --owner=0:0 | gzip -n -9) > payload/guest/initrd
(cd root; find . -print0 | sort -z | cpio --null -o -H newc --reproducible --owner=0:0 | gzip -n -9) > initrd-second
cmp payload/guest/initrd initrd-second
find payload -type d -exec chmod 755 {} +
find payload -type f -exec chmod 644 {} +
chmod 755 payload/bin/{qemu,loader}
manifest(){ (cd "$1"; find . -type f -print0 | sort -z | xargs -0 sha256sum); }
manifest payload > "$repo/out/payload.sha256"
(cd payload; tar --sort=name --format=gnu --mtime=@0 --owner=0 --group=0 --numeric-owner -cf - . | gzip -n -9) > bundle.tar.gz
(cd payload; tar --sort=name --format=gnu --mtime=@0 --owner=0 --group=0 --numeric-owner -cf - . | gzip -n -9) > bundle-second.tar.gz
cmp bundle.tar.gz bundle-second.tar.gz
sha256sum bundle.tar.gz > "$repo/out/bundle.sha256"
stat -c %s bundle.tar.gz > "$repo/out/bundle.size"
mkdir restored
tar -xzf bundle.tar.gz -C restored
manifest restored > "$repo/out/restored.sha256"
cmp "$repo/out/payload.sha256" "$repo/out/restored.sha256"
rm -rf payload
base="$work/restored"
export QEMU_MODULE_DIR="$base/modules"
# Use packaged ELF interpreter, libraries, QEMU data and kernel/initrd, not installed executable.
export LD_DEBUG=libs LD_DEBUG_OUTPUT="$repo/out/lddebug"
set +e
timeout -k 5s 90s "$base/bin/loader" --library-path "$base/libs" "$base/bin/qemu" -L "$base/data" -machine pc,accel=tcg -cpu qemu64 -m 512 -nodefaults -display none -serial stdio -monitor none -no-reboot -kernel "$base/guest/kernel" -initrd "$base/guest/initrd" -append 'console=ttyS0 rdinit=/init panic=-1 quiet' > "$repo/out/serial.txt" 2> "$repo/out/qemu-stderr.txt"
rc=$?
set -e
unset LD_DEBUG LD_DEBUG_OUTPUT
printf '%s\n' "$rc" > "$repo/out/exit-code"
printf '%s\n' "$base" > "$repo/out/restored-path.txt"
test "$rc" -eq 0
test "$(grep -c HOS_REPRO_STOCK_BOOT_OK "$repo/out/serial.txt")" -eq 1
! grep -q HOS_REPRO_POWEROFF_FAILED "$repo/out/serial.txt"
# Record tool version/host census outside the bundle. Equality is verified, not assumed.
{ uname -a; as --version | head -1; ld --version | head -1; cpio --version | head -1; gzip --version | head -1; tar --version | head -1; } > "$repo/out/tools.txt"
dpkg-query -W -f='${Package} ${Version}\n' qemu-system-x86 qemu-system-common qemu-system-data seabios > "$repo/out/packages.txt"
