#!/usr/bin/env bash
# Source-safe bounded native QEMU R4 host witness; does not launch guest code.
set -euo pipefail
umask 077
out="out/cre-qmp-r4"
if [[ $# -ge 1 ]]; then out="$1"; fi
mkdir -p "$out"
out="$(realpath "$out")"
scratch="$(mktemp -d -t cre-qmp-r4-XXXXXXXX)"
qemu_pid=""
cleanup() {
  if [[ -n "$qemu_pid" ]] && kill -0 "$qemu_pid" 2>/dev/null; then
    kill -TERM "$qemu_pid" 2>/dev/null || true
    for _ in {1..50}; do
      if ! kill -0 "$qemu_pid" 2>/dev/null; then break; fi
      sleep .1
    done
    if kill -0 "$qemu_pid" 2>/dev/null; then
      printf '%s\n' 'QEMU_TERMINAL:FAILED_FORCED_KILL' >&2
      kill -KILL "$qemu_pid" 2>/dev/null || true
    fi
    wait "$qemu_pid" 2>/dev/null || true
  fi
  rm -rf -- "$scratch"
}
trap cleanup EXIT
binary="$(command -v qemu-system-x86_64)"
printf 'QEMU_BIN=%s\n' "$binary" >"$out/host-observation.txt"
"$binary" --version | head -1 >>"$out/host-observation.txt"
sha256sum "$binary" >>"$out/host-observation.txt"
"$binary" -machine q35 -accel tcg -m 128M -nodefaults \
  -S -display none -monitor none -serial none -nic none \
  -qmp "unix:$scratch/qmp.sock,server=on,wait=off" \
  >"$out/qemu-stdout.txt" 2>"$out/qemu-stderr.txt" &
qemu_pid=$!
available=0
for _ in {1..100}; do
  if [[ -S "$scratch/qmp.sock" ]] ; then available=1; break; fi
  if ! kill -0 "$qemu_pid" 2>/dev/null; then
    echo "QEMU terminated before socket establishment" >&2
    exit 1
  fi
  sleep .1
done
if [[ "$available" != 1 ]]; then echo "QMP socket unavailable" >&2; exit 1; fi
go run ./cmd/creqmp -socket "$scratch/qmp.sock" -timeout 8s >"$out/observation.json"
python3 - "$out/observation.json" <<'PY'
import json,sys
x=json.load(open(sys.argv[1],encoding="utf-8"))
assert x["schema"]=="cre.qmp.observation/v1"
assert x["source"]=="qmp-readonly" and x["protocol_handshake"] is True
assert x["running"] is False and x["status"] in ("prelaunch","paused")
assert x["guest_effects"] is False and x["version"]["major"]>0
print("QMP_R4_NATIVE_OBSERVED:PASS")
PY
# Host owns the process; observer never requests QMP quit.
kill -TERM "$qemu_pid"
retired=0
for _ in {1..100}; do
  if ! kill -0 "$qemu_pid" 2>/dev/null; then retired=1; break; fi
  sleep .1
done
if [[ "$retired" != 1 ]]; then echo "QEMU retirement NOT_OBSERVED" >&2; exit 1; fi
wait "$qemu_pid" 2>/dev/null || true
qemu_pid=""
printf '%s\n' 'HOST_TERMINAL:CONFIRMED_PROCESS_EXIT' >>"$out/host-observation.txt"
printf '%s\n' 'QMP_R4_NATIVE_LIFECYCLE:PASS'
