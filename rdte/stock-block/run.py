"""Exercise ordinary stock QEMU storage with a disposable original guest."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

parser = argparse.ArgumentParser()
parser.add_argument("controller", choices=["ide", "virtio-blk"])
args = parser.parse_args()
out = Path("evidence")
out.mkdir(exist_ok=True)
boot = Path("boot.bin").read_bytes()
if len(boot) != 512 or boot[-2:] != b"\x55\xaa":
    raise RuntimeError("invalid boot fixture")
# Ensure the full image, including a distinct guard sector, stays unchanged
# except for the exact expected payload sector.
initial = boot + b"\xa5" * 512 + b"\x69" * 512 + bytes(2 * 1024 * 1024 - 1536)
expected = initial[:512] + b"\x5a" * 512 + initial[1024:]
image = Path("disk.img")
image.write_bytes(initial)
device = {"ide": "ide-hd", "virtio-blk": "virtio-blk-pci"}[args.controller]
cmd = ["qemu-system-x86_64", "-machine", "pc", "-accel", "tcg", "-m", "64",
       "-display", "none", "-monitor", "none", "-no-reboot", "-nic", "none",
       "-drive", "if=none,id=disk,file=disk.img,format=raw,cache=writeback",
       "-device", device + ",drive=disk,bootindex=1",
       "-device", "isa-debug-exit,iobase=0xf4,iosize=0x04"]
def sha(data):
    return hashlib.sha256(data).hexdigest()
report = {"controller": args.controller, "device": device,
          "qemu": subprocess.check_output(["qemu-system-x86_64", "--version"], text=True).strip(),
          "boot_sha256": sha(boot), "initial_sha256": sha(initial),
          "expected_sha256": sha(expected), "boot_results": []}
try:
    for stage, markers in [("write", ["INITIAL_READ_OK", "WRITE_READBACK_OK"]),
                           ("cold-read", ["PERSIST_READ_OK"])]:
        serial = out / (stage + ".serial.txt")
        completed = subprocess.run(cmd + ["-serial", "file:" + str(serial)],
                                   capture_output=True, timeout=60)
        (out / (stage + ".stderr.txt")).write_bytes(completed.stderr)
        observed = image.read_bytes()
        actual_markers = serial.read_text(errors="replace").splitlines()
        receipt = {"stage": stage, "exit": completed.returncode, "markers": actual_markers,
                   "image_sha256": sha(observed), "whole_image_match": observed == expected}
        report["boot_results"].append(receipt)
        if completed.returncode != 33 or actual_markers != markers or observed != expected:
            raise RuntimeError(f"stage {stage} failed: {receipt}")
    report["result"] = "PASS"
finally:
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n")
