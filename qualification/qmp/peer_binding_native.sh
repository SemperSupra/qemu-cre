#!/usr/bin/env bash
# Synthetic R7 same-connection peer identity; does not execute guest code.
set -euo pipefail
umask 077
out="out/cre-qmp-r7"
if [[ $# -ge 1 ]]; then out="$1"; fi
mkdir -p "$out"
out="$(realpath "$out")"
scratch="$(mktemp -d -t cre-qmp-peer-XXXXXXXX)"
pid=""
cleanup(){
  if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
    kill -TERM "$pid" 2>/dev/null || true
    sleep .2
    if kill -0 "$pid" 2>/dev/null; then
      kill -KILL "$pid" 2>/dev/null || true
    fi
    wait "$pid" 2>/dev/null || true
  fi
  rm -rf -- "$scratch"
}
trap cleanup EXIT
qemu="$(command -v qemu-system-x86_64)"
"$qemu" -machine q35 -accel tcg -m 128M -nodefaults -S \
  -display none -monitor none -serial none -nic none \
  -qmp "unix:$scratch/qmp.sock,server=on,wait=off" \
  >"$out/qemu-stdout.txt" 2>"$out/qemu-stderr.txt" &
pid=$!
found=0
for _ in {1..120}; do
  if [[ -S "$scratch/qmp.sock" ]]; then found=1; break; fi
  if ! kill -0 "$pid" 2>/dev/null; then
    echo "QEMU terminated before socket bind" >&2; exit 1
  fi
  sleep .05
done
if [[ "$found" != 1 ]]; then echo "QMP socket unavailable" >&2; exit 1; fi
ticks="$(python3 - "$pid" <<'PY'
import pathlib,sys
s=pathlib.Path(f"/proc/{sys.argv[1]}/stat").read_text()
print(s.rsplit(")",1)[1].split()[19])
PY
)"
exe_sha="$(sha256sum "/proc/$pid/exe" | cut -d' ' -f1)"
printf 'pid=%s\nstart_ticks=%s\nexe_sha=%s\n' "$pid" "$ticks" "$exe_sha" >"$out/host-original.txt"
go run ./cmd/crebind -socket "$scratch/qmp.sock" -pid "$pid" \
  -start-ticks "$ticks" -exe-sha256 "$exe_sha" -timeout 8s >"$out/identity.json"
python3 - "$out/identity.json" "$pid" "$ticks" "$exe_sha" <<'PY'
import json,sys
x=json.load(open(sys.argv[1]))
assert x["schema"]=="cre.qmp.peer-binding/v1"
assert x["identity_bound"] is True and x["peer_pid"]==int(sys.argv[2])
assert x["process_start_ticks"]==sys.argv[3]
assert x["process_executable_sha256"]==sys.argv[4]
assert x["socket_inode"]>0
assert x["authorization"]=="NOT_ESTABLISHED"
assert x["workspace_connection"]=="NOT_CONNECTED"
assert x["guest_execution"]=="NOT_OBSERVED"
assert x["descendant_retirement"]=="NOT_ESTABLISHED"
assert x["qmp"]["schema"]=="cre.qmp.observation/v1"
assert x["qmp"]["source"]=="qmp-readonly" and x["qmp"]["protocol_handshake"] is True
assert x["qmp"]["running"] is False and x["qmp"]["guest_effects"] is False
print("R7_PEER_SAME_CONNECTION:PASS")
PY
if go run ./cmd/crebind -socket "$scratch/qmp.sock" -pid "$pid" \
  -start-ticks 1 -exe-sha256 "$exe_sha" -timeout 5s >"$out/forged-start-output.txt" 2>&1; then
  echo "stale process incarnation accepted" >&2; exit 1
fi
if go run ./cmd/crebind -socket "$scratch/qmp.sock" -pid "$((pid+1))" \
  -start-ticks "$ticks" -exe-sha256 "$exe_sha" -timeout 5s >"$out/forged-pid-output.txt" 2>&1; then
  echo "wrong PID accepted" >&2; exit 1
fi
ln -s "$scratch/qmp.sock" "$scratch/alias.sock"
if go run ./cmd/crebind -socket "$scratch/alias.sock" -pid "$pid" \
  -start-ticks "$ticks" -exe-sha256 "$exe_sha" -timeout 5s >"$out/forged-socket-output.txt" 2>&1; then
  echo "symlink socket accepted" >&2; exit 1
fi
echo "R7_WRONG_TICKS_PID_SOCKET:REFUSED" >>"$out/host-original.txt"
kill -TERM "$pid"
wait "$pid" 2>/dev/null || true
if kill -0 "$pid" 2>/dev/null; then
  echo "owned QEMU process still present" >&2; exit 1
fi
pid=""
echo "HOST_OWNED_QEMU_REAP:PASS" >>"$out/host-original.txt"
printf '%s\n' "R7_PEER_INCARNATION_NATIVE:PASS"
