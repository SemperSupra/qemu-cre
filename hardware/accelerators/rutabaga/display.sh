set -euo pipefail
d=hardware/accelerators/rutabaga
mkdir reference
for n in build.sh guest.c guest.sh caps.c qemu.sh; do
 curl --retry 3 -fsSL "https://raw.githubusercontent.com/SemperSupra/agent-dispatch/81919b58a273bff4cdbfdef0e53d28cf8f14189f/reference/$n" -o "reference/$n"
done
sha256sum -c hardware/accelerators/rutabaga/source.sha256
export LIBGL_ALWAYS_SOFTWARE=1 EGL_PLATFORM=surfaceless
sed -i '/^ *bash reference\/guest.sh/d' reference/build.sh
OPT=O2 bash reference/build.sh
cp "$d/display.c" reference/guest.c
sha256sum reference/guest.c
sed '/^for test in plain android;do/,$d' reference/guest.sh >prepare-guest.sh
case "$profile" in
 lifecycle) ;;
 exchange) sed -i 's/aarch64-linux-gnu-gcc -static/aarch64-linux-gnu-gcc -DCRE_EXCHANGE -static/' prepare-guest.sh ;;
 *) exit 2 ;;
esac
export profile
bash prepare-guest.sh
export LD_LIBRARY_PATH="$PWD/runtime"
python3 -u "$d/display_host.py"
