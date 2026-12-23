# SPDX-License-Identifier: MIT
"""Replay the synthetic ARM experiment without executing the producer or ELF."""
import hashlib
import json
from pathlib import Path
import re
import sys

BOARDS = {"raspi2b": (0x10000, b"2\n", "arm"), "raspi3b": (0x80000, b"3\n", "aarch64")}
TRACE = re.compile(r"^Trace 0: \S+ \[[0-9a-fA-F]+/([0-9a-fA-F]+)/")
SEQUENCE = ["qmp_capabilities", "query-status", "cont", "query-status", "quit"]


def require(ok, why):
    if not ok:
        raise ValueError(why)


def check_trace(raw, base, image):
    # This pinned QEMU build rewinds at MMIO stores. A translation is not
    # itself execution. Require both the CPU0 dispatches and the code bytes.
    entries = [base + n for n in (0, 12, 24, 28, 32, 36, 40, 44, 48, 52, 4)]
    stores = [base + n for n in (24, 32, 40, 48)]
    pcs, rewinds = [], []
    start, block = None, b""
    for line in raw.splitlines():
        if line.startswith("0x"):
            require(start is None, "undispatched translation")
            start = int(line.split(":")[0], 16)
        elif line.startswith("OBJD-T: "):
            require(start is not None, "orphan translation")
            block += bytes.fromhex(line[8:])
        elif line.startswith("Trace "):
            m = TRACE.match(line)
            require(m is not None and int(m[1], 16) == start, "unbound CPU0 trace")
            offset = start - base
            require(0 <= offset < len(image) and len(block) >= 4
                    and block == image[offset:offset+len(block)], "translated bytes")
            if start == base + 12:
                require(block == image[12:], "incomplete writer")
            pcs.append(start)
            start, block = None, b""
        elif line.startswith("cpu_io_recompile: rewound execution of TB to "):
            rewinds.append(int(line.split()[-1], 16))
    require(start is None and pcs == entries and rewinds == stores, "block or I/O order")
    return [hex(pc) for pc in pcs]


def check_run(records, raw, uart, base, marker, image):
    require(records and all(a["ns"] <= b["ns"] for a, b in zip(records, records[1:])), "clock")
    require("QMP" in records[0]["rx"], "greeting")
    actions = []
    replies = []
    events = []
    for row in records[1:]:
        require(len(row) == 2, "record shape")
        if "tx" in row:
            n = len(replies) + 1
            require(1 <= n <= 5 and type(row["tx"]["id"]) is int and row["tx"] == {"execute": SEQUENCE[n-1], "id": n}, "command")
            actions.append("tx")
        elif "rx" in row:
            frame = row["rx"]
            if "event" in frame:
                kind = frame["event"]
                require(kind not in events and not {"id", "return", "error"} & frame.keys(), "mixed or duplicate event")
                if kind == "RESUME":
                    require(2 <= len(replies) <= 3 and actions.count("tx") >= 3, "early resume")
                elif kind == "SHUTDOWN":
                    require(actions.count("tx") == 5 and frame["data"]["guest"] is False
                            and frame["data"]["reason"] == "host-qmp-quit", "nonhost shutdown")
                else:
                    raise ValueError("unexpected event " + kind)
                events.append(kind)
            else:
                require(set(frame) == {"id", "return"} and type(frame["id"]) is int
                        and frame["id"] == len(replies) + 1, "reply")
                replies.append(frame["return"])
                actions.append("rx")
        else:
            actions.append(next(k for k in row if k != "ns"))
    require(actions == ["tx", "rx"] * 2 + ["before_bytes", "tx", "rx", "after_bytes"]
            + ["tx", "rx"] * 2 + ["exit"], "transaction order")
    require(events == ["RESUME", "SHUTDOWN"] and replies[1]["running"] is False
            and replies[1]["status"] in ("paused", "prelaunch")
            and replies[3]["running"] is True and replies[3]["status"] == "running", "run state")
    require([r["before_bytes"] for r in records if "before_bytes" in r] == [0]
            and [r["after_bytes"] for r in records if "after_bytes" in r] == [2]
            and type(records[-1]["exit"]) is int and records[-1]["exit"] == 0, "capture or exit")
    require(uart == marker, "UART mismatch")
    return check_trace(raw, base, image)


def check_export(export, entry):
    require(export["schema"] == "ghidra-function-ranges/v1"
            and "ELF" in export["executable_format"], "static format")
    rows = [f for f in export["functions"] if f["name"] == "write_marker"]
    require(len(rows) == 1 and int(rows[0]["entry"]) == entry, "static entry")
    require(any(int(r["start"]) == entry and int(r["end_exclusive"]) == entry + 44
                for r in rows[0]["ranges"]), "static interval")


def verify(board, static):
    base, marker, arch = BOARDS[board]
    symbols = Path("symbols.txt").read_text()
    for name, addr, size in (("uart_boot", base, 12), ("write_marker", base + 12, 44)):
        rows = [line.split() for line in symbols.splitlines() if line.endswith(" T " + name)]
        require(len(rows) == 1 and [int(x, 16) for x in rows[0][:2]] == [addr, size], name)
    elf = Path("guest.elf").read_bytes()
    binary = Path("guest.bin").read_bytes()
    require(len(binary) == 56 and elf.count(binary) == 1, "ELF text")
    expected = {"raspi2b": "2bbf34003008f9fc6cd87d8df6267250c6758adcbde7de63c263e286278a71dd",
                "raspi3b": "f83dc22888ee6fed11f05ac168da51f7b39f66c5fa36731f5476263011009523"}
    require(hashlib.sha256(binary).hexdigest() == expected[board], "fixture identity")
    if static:
        export = json.loads(Path("ghidra.json").read_text())
        check_export(export, base + 12)
    runs = []
    refused = 0
    for d in (Path("first"), Path("second")):
        argv = json.loads((d / "argv.json").read_text())
        require(argv[:3] == ["qemu-system-" + arch, "-machine", board]
                and argv[argv.index("-kernel")+1] == "../guest.bin", "profile")
        require((d / "uart1").read_bytes() == b"", "unexpected UART1")
        tape = [json.loads(x) for x in (d / "qmp.jsonl").read_text().splitlines()]
        trace = (d / "tcg.log").read_text()
        uart = (d / "uart0").read_bytes()
        runs.append(check_run(tape, trace, uart, base, marker, binary))
        changed = trace.replace("OBJD-T: ", "OBJD-T: ff", 1)
        for t, log, payload in [(tape, changed, uart),
                                (tape, trace.replace("cpu_io_recompile:", "lost:", 1), uart),
                                (tape, trace.replace("Trace 0:", "Trace 1:", 1), uart),
                                (tape, trace, b"?\n"), (tape, "", uart),
                                (tape, trace.replace("Trace 0:", "IN:"), uart),
                                (tape[:-1], trace, uart),
                                (tape[:1]+[{"ns": tape[0]["ns"], "rx": {"event":"RESET"}}]+tape[1:], trace, uart)]:
            try:
                check_run(t, log, payload, base, marker, binary)
            except ValueError:
                refused += 1
            else:
                raise ValueError("accepted adverse control")
    if static:
        try:
            check_export(export, base + 12 + 4)
        except ValueError:
            refused += 1
        else:
            raise ValueError("accepted wrong Ghidra entry")
    digests = {str(f): hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(Path(".").rglob("*"))
               if f.is_file() and f.name not in ("native.json", "correlated.json")}
    receipt = {"schema": "cre.arm.uart-witness/1", "source": Path("source.txt").read_text().strip(),
               "board": board, "cpu0_tb_entries": runs, "uart_hex": marker.hex(),
               "controls_refused": refused, "ghidra_interval_checked": static,
               "scope": "synthetic raw kernel only", "sha256": digests}
    print(json.dumps(receipt, sort_keys=True))
    Path("correlated.json" if static else "native.json").write_text(json.dumps(receipt, indent=2)+"\n")


if __name__ == "__main__":
    require(sys.argv[2] in ("native", "correlated"), "mode")
    verify(sys.argv[1], sys.argv[2] == "correlated")
