set -euo pipefail
d=hardware/accelerators/rutabaga
if [ "$lane" = arm64 ];then
 cc=$(find "$ANDROID_HOME/ndk" -name aarch64-linux-android34-clang |sort -V|tail -1)
 "$cc" "$d/pbuffer.c" -o out/pbuffer -landroid -lGLESv2 -lEGL
 readelf -h out/pbuffer|grep AArch64
 sha256sum "$d/pbuffer.c" out/pbuffer
else
 sed 's@/pixels.c@/pbuffer.c@' "$d/emulator.sh" >/tmp/emu.sh
 bash /tmp/emu.sh
fi