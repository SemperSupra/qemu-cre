#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C
mkdir -p /proof
exec > >(tee /proof/conformance.log) 2>&1
work=$(mktemp -d)
pid=
cleanup() {
  if [[ -n "$pid" ]]; then kill -TERM "$pid" 2>/dev/null || true; wait "$pid" || true; fi
  rm -rf "$work"
}
trap cleanup EXIT
qemu-nbd --version
qemu-io --version
dpkg-query -W -f='${Version}\n' qemu-utils | tee /proof/qemu-utils.version
grep -Fx '1:10.0.13+ds-0+deb13u1' /proof/qemu-utils.version
dd if=/dev/zero of="$work/baseline" bs=4096 count=4 status=none
{ head -c 4096 /dev/zero | tr '\000' '\245'; head -c 12288 /dev/zero; } > "$work/expected"
for mode in ro rw; do
  disk="$work/$mode.raw"; sock="$work/$mode.sock"
  cp "$work/baseline" "$disk"
  opts=(--persistent --format=raw --socket="$sock")
  if [[ "$mode" == ro ]]; then opts+=(--read-only); fi
  qemu-nbd "${opts[@]}" "$disk" > "/proof/$mode.server.log" 2>&1 &
  pid=$!
  for _ in {1..100}; do
    [[ -S "$sock" ]] && break
    kill -0 "$pid"
    sleep 0.1
  done
  [[ -S "$sock" ]]
  uri="nbd+unix:///?socket=$sock"
  timeout 20s qemu-nbd --list --socket="$sock" | tee "/proof/$mode.advertisement.log"
  # NBD_FLAG_READ_ONLY is bit 1; parse numeric flags, not renderer spelling.
  flags=$(awk '/^[[:space:]]*flags: 0x/{print $2}' "/proof/$mode.advertisement.log")
  [[ "$flags" =~ ^0x[0-9a-fA-F]+$ ]]
  if [[ "$mode" == ro ]]; then
    (( (flags & 2) != 0 ))
  else
    (( (flags & 2) == 0 ))
  fi
  timeout 20s qemu-io -r -f raw -c 'read -P 0 0 4096' "$uri" | tee "/proof/$mode.read.log"
  set +e
  timeout 20s qemu-io -f raw -c 'write -P 0xa5 0 4096' -c flush "$uri" > "/proof/$mode.write.log" 2>&1
  status=$?
  set -e
  cat "/proof/$mode.write.log"
  printf '%s\n' "$status" > "/proof/$mode.write.exit"
  if [[ "$mode" == ro ]]; then
    [[ "$status" -gt 0 && "$status" -lt 124 ]]
    grep -Ei 'read.?only|permission denied|operation not permitted' "/proof/$mode.write.log"
    cmp "$work/baseline" "$disk"
  else
    [[ "$status" -eq 0 ]]
    cmp "$work/expected" "$disk"
    timeout 20s qemu-io -r -f raw -c 'read -P 0xa5 0 4096' "$uri" | tee /proof/rw.readback.log
  fi
  sha256sum "$disk" | tee "/proof/$mode.backing.sha256"
  kill -TERM "$pid"
  wait "$pid"
  pid=
  [[ ! -e "$sock" && ! -L "$sock" ]]
  python3 - "$sock" <<'PY'
import errno, os, socket, sys
p=sys.argv[1]
try: os.lstat(p)
except FileNotFoundError: pass
else: raise SystemExit("socket path remains")
with socket.socket(socket.AF_UNIX) as s:
    try: s.connect(p)
    except OSError as e:
        if e.errno != errno.ENOENT: raise
    else: raise SystemExit("retired socket accepts connections")
PY
  echo "$mode: retirement verified"
done
sha256sum "$work/baseline" "$work/expected" | tee /proof/reference.sha256
echo 'PASS: declared read-only export rejects ordinary write client; writable comparison changes expected bytes; normal retirement verified'
