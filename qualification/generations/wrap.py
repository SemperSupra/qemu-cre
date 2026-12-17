"""One real boot per panel. Exercise low-tag reuse without changing the prior ROM."""
import argparse
from collections import Counter
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "epochs"))
import epochs as host

ROM = {"tag": host.ROM, "generation": "08c5e9be52f6982f759d551b73f32760b1171d3ac586a6a869c802f02a2b650d"}
FRAME = struct.Struct("<5s11sQ")
COUNT = 532
FIELDS = {1: slice(0, 2), 2: slice(2, 3), 4: slice(3, 4)}
check = host.check


def plan(n, panel):
    # Shift the first operand by one per 256 samples in the changed panel.
    a = 211 + ((n - 1) // 256 if panel == "changed" else 0)
    mask = 128 if n == 531 else 0
    return bytes([a, 71, mask, mask, 0, 0])


def deliveries(n):
    for start, lag in ((257, 256), (512, 256), (521, 512)):
        if start <= n < start + 9:
            target = (1, 2, 4)[(n - start) // 3]
            order = (n - start) % 3
            normal = [(op, n) for op in FIELDS if op != target]
            return normal + [[(target, n-lag)], [(target, n-lag), (target, n)],
                             [(target, n), (target, n-lag)]][order]
    return [(op, n) for op in FIELDS]


def packet(op, origin, history):
    value = history[origin][FIELDS[op]].ljust(2, b"\0") if origin else bytes(2)
    return bytes([op, origin & 255, *value, origin >> 8])


def drive(fd, child, panel, dest):
    seq = 0
    history = {}
    with (dest / "frames.bin").open("wb") as stream, (dest / "raw.bin").open("wb") as raw:
        def send(op, origin):
            nonlocal seq
            seq = (seq + 1) & 255
            request = packet(op, origin, history)
            check(os.pwrite(fd, request, 0x611) == 5, "packet")
            check(os.pwrite(fd, bytes([seq]), 0x610) == 1, "commit")
            host.await_condition(lambda: os.pread(fd, 1, 0x510) == bytes([seq]), child)
            reply = os.pread(fd, 11, 0x510)
            stream.write(FRAME.pack(request, reply, time.monotonic_ns()))

        for n in range(1, COUNT + 1):
            operands = plan(n, panel)
            check(os.pwrite(fd, operands, 0x600) == 6, "operands")
            send(0, 0)
            history[n] = os.pread(fd, 5, 0x500)
            raw.write(history[n])
            for op, origin in deliveries(n):
                send(op, origin)
            send(8, 0)
            check(os.pread(fd, 6, 0x600) == operands, "changed plan")


def replay(frames, raw, port, variant, panel):
    check(len(raw) == COUNT * 5 and len(frames) == 2678 * FRAME.size, "record count")
    stream = bytearray([176])
    history = {}
    idx = last = 0
    counts = Counter()
    commits = []
    for n in range(1, COUNT + 1):
        a, b, x, y, z, w = plan(n, panel)
        total = (((a ^ x) + b) & 255) ^ y
        code = total ^ 90
        sample = bytes([a ^ x, b, total, code, code])
        check(raw[5*n-5:5*n] == sample, "sample")
        history[n] = sample
        mask = 0
        values = bytearray(4)
        generation = n >> 8 if variant == "generation" else 0
        for op, origin in [(0, 0), *deliveries(n), (8, 0)]:
            request, reply, stamp = FRAME.unpack_from(frames, idx * FRAME.size)
            idx += 1
            check(stamp > last and request == packet(op, origin, history), "order or source")
            last = stamp
            if op == 0:
                status = 0
            elif op == 8:
                status = 8
                if variant == "generation":
                    stream.append(generation)
                stream.extend([n & 255, code, mask])
                commits.append([n, mask, values.hex()])
            else:
                stale = origin != n
                if stale:
                    check(origin & 255 == n & 255 and n-origin in (256, 512), "wrong age")
                    equal = history[origin][FIELDS[op]] == sample[FIELDS[op]]
                    check(equal == (panel == "equal"), "collision class")
                    counts["delayed"] += 1
                if stale and variant == "generation":
                    status = 5
                    counts["generation_refusal"] += 1
                elif mask & op:
                    status = 3
                    counts["stale_duplicate" if stale else "fresh_blocked"] += 1
                else:
                    status = 1
                    mask |= op
                    values[FIELDS[op]] = history[origin][FIELDS[op]]
                    counts["stale_admitted" if stale else "fresh_admitted"] += 1
            expected = bytes([idx & 255, status, 1, n & 255, mask, *values, int(op == 8), generation])
            check(reply == expected, "acknowledgement or guest state")
        if n >= 530:
            check(mask == 7 and values == sample[:4], "recovery")
    check(port == bytes(stream), "port or boot drift")
    check(idx == 2678 and counts["delayed"] == 27 and
          counts["stale_admitted"] == (18 if variant == "tag" else 0), "matched controls")
    return dict(counts), commits


def audit(out, variant, panel, run, attempt, checkout):
    doc = host.load(out / "summary.json")
    check(doc["schema"] == "cre.generation/v1" and doc["run"] == run and doc["attempt"] == attempt
          and doc["checkout"] == checkout and doc["variant"] == variant and doc["panel"] == panel
          and doc["rom"] == host.digest(out / "stream.bin") == ROM[variant]
          and doc["workspace_connection"] == "NOT_CONNECTED"
          and doc["authorization"] == "NOT_ESTABLISHED", "identity")
    host.check_host(out, doc["binary"])
    counts, commits = replay(*(host.data(out / f) for f in ("frames.bin", "raw.bin", "port.bin")),
                             variant, panel)
    print("PASS", variant, panel, len(commits), counts)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--variant", choices=ROM, required=True)
    parser.add_argument("--panel", choices=("equal", "changed"), required=True)
    parser.add_argument("--probe", type=Path)
    parser.add_argument("--audit", nargs=3)
    args = parser.parse_args()
    out = args.out.resolve()
    if args.audit:
        audit(out, args.variant, args.panel, *args.audit)
        return
    probe = args.probe.resolve(strict=True)
    binary = Path(shutil.which("qemu-system-x86_64")).resolve(strict=True)
    source = host.HERE if args.variant == "tag" else HERE
    with tempfile.TemporaryDirectory() as tmp:
        rom = Path(tmp) / "stream.bin"
        obj = Path(tmp) / "stream.o"
        subprocess.run(["as", "--32", "-o", str(obj), str(source / "stream.S")], check=True)
        subprocess.run(["ld", "-m", "elf_i386", "-Ttext=0", "--oformat", "binary",
                        "-o", str(rom), str(obj)], check=True)
        check(host.digest(rom) == ROM[args.variant], "ROM drift")
        # Single-process launcher. Keep the parent transport and its source pin intact.
        previous = host.drive
        try:
            host.drive = drive
            host.guest(binary, rom, args.panel, out, probe)
        finally:
            host.drive = previous
        shutil.copyfile(rom, out / "stream.bin")
    host.record(out / "summary.json", dict(schema="cre.generation/v1", checkout=os.environ["GITHUB_SHA"],
                run=os.environ["GITHUB_RUN_ID"], attempt=os.environ["GITHUB_RUN_ATTEMPT"],
                variant=args.variant, panel=args.panel, rom=ROM[args.variant], binary=host.digest(binary),
                probe=host.digest(probe), authorization="NOT_ESTABLISHED", workspace_connection="NOT_CONNECTED"))


if __name__ == "__main__":
    main()
