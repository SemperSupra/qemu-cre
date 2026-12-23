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
# Both architectures validate request source and mock ABI before actual guest build.
aarch64-linux-gnu-gcc -std=gnu11 -Wall -Wextra -Werror -fsyntax-only -I/usr/include/libdrm "$d/input_fence_cycle.c" 2>&1 | tee out/compiler-strict.log
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cc -std=gnu11 -Wall -Wextra -Werror -O2 -I/usr/include/libdrm "$d/input_fence_cycle_abi_test.c" -o "$tmp/abi"
"$tmp/abi" 2>&1 | tee out/abi.log
cp "$d/input_fence_cycle.c" reference/guest.c
sha256sum reference/guest.c
sed '/^for test in plain android;do/,$d' reference/guest.sh >prepare-guest.sh
export profile
bash prepare-guest.sh
export LD_LIBRARY_PATH="$PWD/runtime"
python3 -u "$d/input_fence_cycle_host.py"

