set -euo pipefail
mkdir reference
for n in build.sh guest.c guest.sh caps.c qemu.sh; do
 curl --retry 3 -fsSL "https://raw.githubusercontent.com/SemperSupra/agent-dispatch/81919b58a273bff4cdbfdef0e53d28cf8f14189f/reference/$n" -o "reference/$n"
done
sha256sum -c hardware/accelerators/rutabaga/source.sha256
python3 - <<'PY'
from pathlib import Path
src=Path('reference/guest.c')
s=src.read_text().replace('int main(void)',Path('hardware/accelerators/rutabaga/context.inc').read_text()+'\nint main(void)')
src.write_text(s.replace('reboot(RB_POWER_OFF);','context_probe(8); context_probe(9); reboot(RB_POWER_OFF);'))
PY
sha256sum reference/guest.c
OPT=O2 bash reference/build.sh
python3 -BO hardware/accelerators/rutabaga/check.py
