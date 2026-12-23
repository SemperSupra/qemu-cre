# SPDX-License-Identifier: MIT
"""Fixed public GPL kernel and DTB, original init, disposable synthetic SD."""
import gzip
import hashlib
import json
import os
from pathlib import Path
import stat
import struct
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "uart-witness"))
from capture import EMULATORS, run_capture

ROOT = "https://raw.githubusercontent.com/raspberrypi/firmware/d38af811ee125d19492fc0666a29477619b2bc07/"
PINS = {
    "raspi2b": [("boot/kernel7.img", "2700ab58d71e2f30d80c64a577d396a59f925d0b", "kernel"),
                ("boot/bcm2709-rpi-2-b.dtb", "df725c4527476153c27011acb36cfaffe0051e5c", "board.dtb")],
    "raspi3b": [("boot/kernel8.img", "c5a54f6c0fb2939497ca2089bdc80c5a7cb0ea9d", "kernel"),
                ("boot/bcm2710-rpi-3-b.dtb", "ccd93cb4e2411fdb4978598c909c53278674b5db", "board.dtb")],
}
OUT = Path("evidence")


def digest(buf):
    return hashlib.sha256(buf).hexdigest()


def load_assets(board):
    assets = {}
    for rel, blob, name in PINS[board] + [
            ("extra/git_hash", "9a84ac68d1dbb1d039299137b4e038a4500d5d3a", "source"),
            ("boot/COPYING.linux", "ca442d313d86dc67e0a2e5d584b465bd382cbf5c", "license")]:
        subprocess.run(["curl", "-fsSL", "--max-time", "50", "--retry", "1",
                        ROOT + rel, "-o", name], check=True)
        data = Path(name).read_bytes()
        if hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest() != blob:
            raise ValueError("unmatched input " + rel)
        assets[name] = dict(url=ROOT + rel, git_blob=blob, sha256=digest(data))
    if Path("source").read_text().strip() != "c9052a63bb0e133439573d6eb78cfa98c36f19bf":
        raise ValueError("Linux source mismatch")
    return assets


def prepare(board):
    assets = load_assets(board)
    init = Path("init").read_bytes()
    archive = bytearray()

    def add(name, mode, body=b"", major=0, minor=0):
        label = name.encode() + b"\0"
        fields = (len(archive)+1, mode, 0, 0, 1, 0, len(body), 0, 0, major, minor, len(label), 0)
        archive.extend(b"070701" + b"".join(b"%08x" % v for v in fields) + label)
        archive.extend(bytes(-len(archive) % 4))
        archive.extend(body)
        archive.extend(bytes(-len(archive) % 4))

    for directory in ("dev", "proc", "sys"):
        add(directory, stat.S_IFDIR | 0o755)
    add("dev/console", stat.S_IFCHR | 0o600, major=5, minor=1)
    add("dev/null", stat.S_IFCHR | 0o666, major=1, minor=3)
    add("init", stat.S_IFREG | 0o755, init)
    add("TRAILER!!!", 0)
    image = gzip.compress(archive, mtime=0)
    Path("initrd").write_bytes(image)
    with Path("card.raw").open("xb") as card:
        card.write(bytes(512))
        for sector in range(1, 16384):
            for chunk in range(16):
                card.write(hashlib.sha256(struct.pack("<II", sector, chunk)).digest())
    identity = digest(Path("card.raw").read_bytes())
    pins = dict(board=board, assets=assets, init=digest(init), initrd=digest(image), card=identity)
    (OUT / "inputs.json").write_text(json.dumps(pins, indent=2))
    return identity


def sample(dest, record, seconds=120):
    deadline = time.monotonic() + seconds
    cursors = [0, 0]
    while True:
        complete = False
        for chan in (0, 1):
            path = dest / ("uart%d" % chan)
            if path.stat().st_size > 2**20:
                raise ValueError("UART cap")
            buf = path.read_bytes()
            if len(buf) < cursors[chan]:
                raise ValueError("truncated capture")
            if len(buf) > cursors[chan]:
                record("uart", dict(channel=chan, start=cursors[chan], end=len(buf), sha256=digest(buf)))
                cursors[chan] = len(buf)
            if any(line.startswith(b"CRE_SD END ") for line in buf.split(b"\n")[:-1]):
                complete = True
        if complete or time.monotonic() >= deadline:
            record("window", dict(complete=complete, cursors=cursors))
            return complete
        time.sleep(0.05)


def launch_args(board):
    tty = "ttyAMA0" if board == "raspi2b" else "ttyAMA1"
    return [EMULATORS[board], "-machine", board, "-m", "1G", "-accel", "tcg,thread=single",
                "-S", "-display", "none", "-nic", "none", "-monitor", "none", "-qmp", "stdio",
                "-serial", "file:uart0", "-serial", "file:uart1", "-kernel", "../../kernel",
                "-dtb", "../../board.dtb", "-initrd", "../../initrd", "-append",
                "earlycon=pl011,mmio32,0x3f201000 console=" + tty +
                ",115200 rdinit=/init loglevel=7 panic=0 dwc_otg.fiq_fsm_enable=0"]


def run(board):
    mode = os.environ.get("SD_TRIAL", "single")
    if mode not in ("single", "multi", "onecpu"):
        raise ValueError("unrecognized trial")
    (OUT / "trial.txt").write_text(mode + "\n")
    identity = prepare(board)
    for case in ("data1", "absent", "data2"):
        dest = OUT / case
        args = launch_args(board)
        if mode == "multi":
            args[args.index("tcg,thread=single")] = "tcg,thread=multi"
        if mode == "onecpu":
            args[-1] += " maxcpus=1"
        if case != "absent":
            args += ["-drive", "file=../../card.raw,if=sd,format=raw,snapshot=on"]
        observed = []
        run_capture(args, dest, lambda record, size: observed.append(sample(dest, record)))
        after = digest(Path("card.raw").read_bytes())
        (dest / "after.sha256").write_text(after + "\n")
        if after != identity:
            raise ValueError("backing changed")
        print(case, [line for n in ("uart0", "uart1") for line in (dest / n).read_bytes().splitlines()
                     if line.startswith(b"CRE_SD") or b"timeout" in line.lower()][:16])
        if observed != [True]:
            raise TimeoutError("no complete serial result before quit")


if __name__ == "__main__":
    run(sys.argv[1])
