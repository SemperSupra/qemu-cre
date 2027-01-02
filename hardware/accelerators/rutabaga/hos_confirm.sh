set -euo pipefail
d=hardware/accelerators/rutabaga
mkdir -p out reference
(cd "$d" && python3 -B -m unittest -v test_hos_doe test_hos_confirm && python3 -BO -m unittest -v test_hos_doe test_hos_confirm) >out/pilot-unit.log 2>&1
{ uname -smr; lscpu; printf '\nAFFINITY\n'; grep -E '^(Cpus_allowed_list|Mems_allowed_list):' /proc/self/status; printf '\nCGROUP\n'; for f in /sys/fs/cgroup/cpu.max /sys/fs/cgroup/memory.max /sys/fs/cgroup/cpuset.cpus.effective; do printf '%s: ' "$f"; cat "$f" 2>/dev/null || echo UNKNOWN; done; printf '\nVIRTUALIZATION\n'; systemd-detect-virt || true; if test -c /dev/kvm; then echo KVM_DEVICE_PRESENT; else echo KVM_DEVICE_NOT_PRESENT; fi; } >out/census.txt
for n in build.sh guest.c guest.sh caps.c qemu.sh; do
 curl --retry 3 -fsSL "https://raw.githubusercontent.com/SemperSupra/agent-dispatch/81919b58a273bff4cdbfdef0e53d28cf8f14189f/reference/$n" -o "reference/$n"
done
sha256sum -c "$d/source.sha256"
export LIBGL_ALWAYS_SOFTWARE=1 EGL_PLATFORM=surfaceless
sed -i '/^ *bash reference\/guest.sh/d' reference/build.sh
OPT=O2 bash reference/build.sh
aarch64-linux-gnu-gcc -std=gnu11 -Wall -Wextra -Werror -fsyntax-only -I/usr/include/libdrm "$d/hos_doe_guest.c"
cp "$d/hos_doe_guest.c" reference/guest.c
sed '/^for test in plain android;do/,$d' reference/guest.sh >prepare-guest.sh
export profile=plain
bash prepare-guest.sh
export LD_LIBRARY_PATH="$PWD/runtime"
sha256sum runtime/qemu-system-aarch64 runtime/*.so* kernel root.gz reference/guest.c >out/pilot-inputs.sha256
runtime/qemu-system-aarch64 --version >out/pilot-qemu-version
dpkg-query -W -f='${Package} ${Version}\n' libdrm-dev gcc-aarch64-linux-gnu libc6-dev-arm64-cross mesa-vulkan-drivers >out/pilot-packages.txt 2>&1 || true
printf 'LIBGL_ALWAYS_SOFTWARE=%s\nEGL_PLATFORM=%s\nVK_ICD_FILENAMES=%s\n' "$LIBGL_ALWAYS_SOFTWARE" "$EGL_PLATFORM" "${VK_ICD_FILENAMES:-UNKNOWN}" >out/pilot-renderer-env.txt
if test -f vulkan/lvp_icd.json; then cp vulkan/lvp_icd.json out/pilot-lvp-icd.json; fi
python3 -u "$d/hos_confirm_host.py" "$BLOCK"
sha256sum -c out/pilot-inputs.sha256
python3 -B "$d/hos_confirm_audit.py" out/pilot "$BLOCK" | tee out/pilot-result.json
python3 -BO "$d/hos_confirm_audit.py" out/pilot "$BLOCK" | diff - out/pilot-result.json
