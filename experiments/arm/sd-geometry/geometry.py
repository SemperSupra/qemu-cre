# SPDX-License-Identifier: MIT
"""Observe direct reads independently of kernel splitting and card command logging."""
import hashlib
import json
from pathlib import Path
import re
import struct
import sys
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "linux-sd-read"))
from linux_sd import OUT, digest, launch_args, prepare, run_capture, sample
from verify_sd import check, timeline

READS = [(1024, 64), (4096, 200), (8192, 256)]
CASES = ("first", "second")


def arguments():
    args = launch_args("raspi2b")
    args[args.index("-accel") + 1] = "tcg,thread=multi"
    args += ["-drive", "file=../../card.raw,if=sd,format=raw,snapshot=on"]
    available = (OUT / "events.txt").read_text().split()
    for event in ("sdbus_command", "sdcard_normal_command", "sdcard_read_block"):
        if event in available:
            args += ["-trace", "enable=" + event]
    return args


def backing_digest():
    with Path("card.raw").open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run():
    prefix = prepare("raspi2b")
    with Path("card.raw").open("r+b") as stream:
        stream.truncate(4 << 30)
    card = backing_digest()
    path = OUT / "inputs.json"
    pins = json.loads(path.read_text())
    pins.update(card=card, prefix_sha256=prefix, card_bytes=4 << 30)
    path.write_text(json.dumps(pins, indent=2))
    for case in CASES:
        d = OUT / case
        run_capture(arguments(), d, lambda record, size: sample(d, record, 80), cpu_inventory=True)
        after = backing_digest()
        (d / "after.sha256").write_text(after + "\n")
        check(after == card, "backing changed")
        print(case, (d / "uart0").read_bytes()[-2000:])


def geometry(events, sector, count):
    # Exclude non-data MMC operations. Match completion bytes, operation and
    # contiguous card address for every observed read, including split reads.
    shape, pending, units = [], None, None
    for line in events:
        if not line.startswith("TRACE mmc_request_"):
            return None
        values = {k: int(v, 16 if "0x" in v else 10) for k, v in re.findall(r"\b(\w+)=(-?0x[\da-fA-F]+|-?\d+)\b", line)}
        op = values.get("cmd_opcode")
        if op is None:
            return None
        if op not in (17, 18):
            continue
        if line.startswith("TRACE mmc_request_start:"):
            arg, n = values.get("cmd_arg"), values.get("blocks", 0)
            lba = sector + sum(shape)
            if units is None:
                units = 1 if arg == lba else 512
            if (pending or arg != lba * units or not 0 < n <= count
                    or values.get("block_size") != 512 or (op == 17 and n != 1)):
                return None
            pending = op, n
        elif line.startswith("TRACE mmc_request_done:"):
            if (not pending or op != pending[0] or values.get("cmd_err") != 0
                    or values.get("data_err") != 0 or values.get("stop_err", 0) != 0
                    or values.get("bytes_xfered", values.get("bytes_xferred")) != pending[1] * 512):
                return None
            shape.append(pending[1])
            pending = None
        else:
            return None
    return shape if not pending and sum(shape) == count else None


def controls():
    def pair(lba, n):
        return [f"TRACE mmc_request_start: cmd_opcode=18 cmd_arg={lba} blocks={n} block_size=512",
                f"TRACE mmc_request_done: cmd_opcode=18 cmd_err=0 data_err=0 bytes_xfered={n*512}"]
    first = pair(1024, 64)
    check(geometry(first, 1024, 64) == [64], "single")
    check(geometry(first + pair(1088, 136), 1024, 200) == [64, 136], "split")
    for bad in ([], first[:1], first[::-1], first + first, pair(1025, 64), pair(1024, 63),
                [first[0], first[1].replace("data_err=0", "data_err=-5")],
                [first[0], first[1].replace("32768", "0")]):
        check(geometry(bad, 1024, 64) is None, "invalid geometry admitted")


def inspect(case, pins):
    d = OUT / case
    check(json.loads((d / "argv.json").read_text()) == arguments(), "launch")
    check((d / "after.sha256").read_text().strip() == pins["card"], "card")
    rows = [json.loads(x) for x in (d / "qmp.jsonl").read_text().splitlines()]
    tx, rx = rows[5]["tx"], rows[6]["rx"]
    check(tx == {"execute": "query-cpus-fast", "id": 6} and set(rx) == {"id", "return"}
          and type(tx["id"]) is type(rx["id"]) is int and rx["id"] == 6
          and all(type(r["ns"]) is int and len(r) == 2 for r in rows)
          and all(a["ns"] < b["ns"] for a, b in zip(rows, rows[1:])), "inventory order")
    cpus = rx["return"]
    tids = [c["thread-id"] for c in cpus]
    check(sorted(c["cpu-index"] for c in cpus) == list(range(4)) and
          all(type(c["cpu-index"]) is int and c["target"] == "arm" for c in cpus)
          and all(type(t) is int and t > 0 for t in tids) and len(set(tids)) == 4, "CPU threads")
    main, aux = timeline(rows[:5]+rows[7:], [(d / n).read_bytes() for n in ("uart0", "uart1")])
    check(not aux and main.count(b"Linux version 6.18.66-v7+") == 1
          and b"smp: Brought up 1 node, 4 CPU" in main and b"Kernel panic" not in main
          and b"timeout waiting for hardware interrupt" not in main.lower(), "kernel")
    lines = main.decode("ascii", "replace").splitlines()
    markers = [l for l in lines if l.startswith(("BEGIN ", "BEFORE ", "AFTER ", "TRACE ",
                                                "READ ", "SDHOST ", "CRE_SD "))]
    check(markers.pop(0) in ("SDHOST mmcblk0 trace=1", "SDHOST mmcblk0 trace=0"), "device")
    observations = []
    for lba, count in READS:
        check(markers.pop(0) == f"BEGIN {lba} {count}", "read order")
        tag, reads, sectors = markers.pop(0).split()
        check(tag == "BEFORE", tag)
        traces = []
        while markers[0].startswith("TRACE "):
            traces.append(markers.pop(0))
        tag, now, blocks = markers.pop(0).split()
        delta = [int(now)-int(reads), int(blocks)-int(sectors)]
        check(tag == "AFTER" and delta[0] >= 1 and delta[1] >= count, "accounting")
        data = b"".join(hashlib.sha256(struct.pack("<II", i, j)).digest()
                        for i in range(lba, lba+count) for j in range(16))
        crc = f"{zlib.crc32(data):08x}"
        check(markers.pop(0) == f"READ {count*512} {crc}", "read mismatch")
        shape = geometry(traces, lba, count)
        state = "unknown" if not shape else "single" if len(shape) == 1 else "split"
        observations.append(dict(lba=lba, sectors=count, crc32=crc, delta=delta,
                                 mmc_blocks=shape, observed=state, trace_lines=len(traces)))
    check(markers == ["CRE_SD END READ"], "completion")
    trace = (d / "stderr").read_bytes()
    return dict(threads=tids, reads=observations, bus_commands=trace.count(b"sdbus_command"),
                stderr_sha256=digest(trace), uart_prefix_sha256=digest(main))


if __name__ == "__main__":
    controls()
    if sys.argv[1:] == ["run"]:
        run()
    elif sys.argv[1:] == ["replay"]:
        pins = json.loads((OUT / "inputs.json").read_text())
        print(json.dumps({case: inspect(case, pins) for case in CASES}, sort_keys=True))
    else:
        raise SystemExit("geometry.py run|replay")
