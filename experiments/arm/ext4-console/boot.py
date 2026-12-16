# SPDX-License-Identifier: MIT
"""Two fresh ext4 launches with an intervening no-card boot. No serial input."""
from pathlib import Path
import hashlib
import json
import struct
import sys
import time
from tree_case import create

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "linux-sd-read"))
from linux_sd import load_assets, run_capture, launch_args, OUT, digest


def card_hash():
    with Path("card.raw").open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def prepare(board):
    assets = load_assets(board)
    with Path("card.raw").open("r+b") as f:
        if f.seek(0, 2) != 512 * 1024**2:
            raise ValueError("wrong image size")
        f.seek(4194304 + 1080)
        if f.read(2) != b"\x53\xef":
            raise ValueError("ext4 superblock")
        # Single populated partition, number 2. No firmware or bootloader.
        f.seek(462)
        f.write(struct.pack("<B3sB3sII", 0, bytes(3), 0x83, bytes(3), 8192, 1048576-8192))
        f.seek(510)
        f.write(b"\x55\xaa")
    sha = card_hash()
    pins = dict(board=board, generator_observer=True, assets=assets, card=sha, userland="Debian trixie armhf",
                packages=digest((OUT / "packages.sha256").read_bytes()))
    if board == "raspi3b":
        pins["derived"] = create()
    (OUT / "inputs.json").write_text(json.dumps(pins, indent=2))
    return sha


def cases(board):
    return (("original",) if board == "raspi3b" else ()) + ("data1", "absent", "data2")


def args_for(board, case):
    attached = case != "absent"
    args = launch_args(board)
    pos = args.index("-initrd")
    del args[pos:pos+2]
    args[args.index("-accel")+1] = "tcg,thread=multi"
    args[-1] = args[-1].split(" rdinit=")[0] + (
        " root=/dev/mmcblk0p2 rootfstype=ext4 rootwait ro loglevel=7"
        " panic=0 systemd.log_target=console systemd.show_status=no dwc_otg.fiq_fsm_enable=0")
    if board == "raspi3b" and case != "original":
        args[args.index("-dtb")+1] = "../../pl011.dtb"
    if attached:
        args += ["-drive", "file=../../card.raw,if=sd,format=raw,snapshot=on"]
    return args


def sample(dest, record, case):
    deadline = time.monotonic() + {"absent":20, "original":90}.get(case,130)
    offsets = [0, 0]
    while True:
        prompt = False
        for chan in (0, 1):
            path = dest / f"uart{chan}"
            if path.stat().st_size > 2**20:
                raise ValueError("UART cap")
            buf = path.read_bytes()
            if len(buf) < offsets[chan]:
                raise ValueError("shorter stream")
            if len(buf) > offsets[chan]:
                record("uart", dict(channel=chan, start=offsets[chan], end=len(buf), sha256=digest(buf)))
                offsets[chan] = len(buf)
            if chan == 0:
                prompt = b"crearm login:" in buf
        if prompt or time.monotonic() >= deadline:
            record("window", dict(complete=prompt, cursors=offsets))
            return
        time.sleep(0.10)


def run(board):
    identity = prepare(board)
    for case in cases(board):
        dest = OUT / case
        run_capture(args_for(board, case), dest,
                    lambda record, size: sample(dest, record, case), cpu_inventory=True)
        after = card_hash()
        (dest / "after.sha256").write_text(after + "\n")
        if after != identity:
            raise ValueError("disposable image changed")
        raw = (dest / "uart0").read_bytes()
        print(case, len(raw), raw[-1400:])



if __name__ == "__main__":
    run(sys.argv[1])
