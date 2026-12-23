set -euo pipefail
d=hardware/accelerators/rutabaga
if [ "$lane" = arm64 ];then
set -euo pipefail
mkdir reference
for n in build.sh guest.c guest.sh caps.c qemu.sh; do
 curl --retry 3 -fsSL "https://raw.githubusercontent.com/SemperSupra/agent-dispatch/81919b58a273bff4cdbfdef0e53d28cf8f14189f/reference/$n" -o "reference/$n"
done
sha256sum -c hardware/accelerators/rutabaga/source.sha256
python3 - <<'PY'
from pathlib import Path
src=Path('reference/guest.c')
s=src.read_text().replace('int main(void)',Path('hardware/accelerators/rutabaga/memory.inc').read_text()+'\nint main(void)')
src.write_text(s.replace('reboot(RB_POWER_OFF);','for(int i=0;i<8;i++){context_probe(8);context_probe(9);usleep(125000);} sleep(3); reboot(RB_POWER_OFF);'))
PY
sed -i 's@qb/qemu-system-aarch64 -machine@qb/qemu-system-aarch64 -trace enable=virtio_gpu_*,file=out/$test.trace -machine@' reference/guest.sh
sha256sum reference/guest.c
OPT=O2 bash reference/build.sh
python3 -BO hardware/accelerators/rutabaga/lifetime.py

 grep '^RETAIN 8 4096 OK' out/android.serial
 grep '^RETAIN 9 4096 OK' out/android.serial
else
 sed "s/android-34;/android-${lane#api};/;s@/pixels.c@/lifetime.c@" "$d/emulator.sh" >/tmp/emu.sh
 bash /tmp/emu.sh
fi