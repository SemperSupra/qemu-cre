set -euo pipefail
d=hardware/accelerators/rutabaga
case $lane in
mesa)
 docker run --rm -v "$PWD/out:/out" -w /out debian:trixie-slim bash -ec 'apt-get update -qq; apt-get download libgles1 mesa-vulkan-drivers; sha256sum *.deb >packages.sha256; cat packages.sha256'
 ;;
ndk)
 cc=$(find "$ANDROID_HOME/ndk" -name aarch64-linux-android34-clang |sort -V|tail -1)
 "$cc" --version
 "$cc" "$d/pixels.c" -o out/pixels -landroid -lGLESv2 -lEGL
 readelf -h out/pixels |grep AArch64
 sha256sum "$d/pixels.c" out/pixels
 ;;
reference)
 bash "$d/emulator.sh"
 ;;
*) exit 2;;
esac