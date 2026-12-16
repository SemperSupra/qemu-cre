# SPDX-License-Identifier: MIT
"""Replay downloaded observations without starting QEMU or accessing media."""
import hashlib
import json
from pathlib import Path
import re
import sys
import zlib


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def expected_reads():
    records = []
    for lba, sectors in ((32, 1), (256, 64), (512, 64)):
        buf = b"".join(hashlib.sha256(n.to_bytes(4, "little") + j.to_bytes(4, "little")).digest()
                       for n in range(lba, lba + sectors) for j in range(16))
        records.append(f"READ {lba} {len(buf)} {zlib.crc32(buf):08x}")
    return records


def guest(raw, other, board, attached):
    check(raw.count(b"Linux version ") == 1 and b"CRE_SD " not in other, "epoch/channel")
    check(b"Kernel panic" not in raw and b"hardware interrupt timeout" not in raw.lower(), "kernel error")
    if attached:
        check(b"timeout waiting for hardware interrupt" not in raw.lower(), "IRQ timeout")
    lines = [s[7:].rstrip(b"\r").decode("ascii") for s in raw.split(b"\n")[:-1]
             if s.startswith(b"CRE_SD ")]
    check(raw.count(b"CRE_SD ") == len(lines), "partial or mixed record")
    check(len(lines) == (11 if attached else 5), "guest report length")
    model, release = (("2", "7") if board == "raspi2b" else ("3", "8"))
    check(lines[0] == "INIT" and lines[1].startswith(f"MODEL Raspberry Pi {model} Model B")
          and lines[2] == f"RELEASE 6.18.66-v{release}+"
          and lines[3] == "DRIVER sdhost-bcm2835 3f202000.mmc", "Linux identity")
    if not attached:
        check(lines[-1] == "END ABSENT", "unexpected media")
        return {"absent": True}
    check(re.fullmatch("DEVICE mmcblk[0-9]+", lines[4]) and lines[-1] == "END READ", "device")
    check(lines[6:9] == expected_reads(), "read content")
    counters = []
    for index, tag in [(5, "BEFORE"), (9, "AFTER")]:
        m = re.fullmatch(tag + r" ([0-9]+) ([0-9]+)", lines[index])
        check(m, "counter shape")
        counters.append(tuple(map(int, m.groups())))
    reads, sectors = [y - x for x, y in zip(*counters)]
    check(reads >= 3 and sectors >= 129, "insufficient block accounting")
    return {"read_delta": reads, "sector_delta": sectors, "records": lines[6:9]}


def timeline(rows, files, *, require_complete=True):
    def position(key):
        indexes = [i for i, row in enumerate(rows) if key in row]
        check(len(indexes) == 1, "unique " + key)
        return indexes[0]
    check("QMP" in rows[0]["rx"] and all(type(r["ns"]) is int and len(r) == 2 for r in rows)
          and all(a["ns"] < b["ns"] for a, b in zip(rows, rows[1:])), "clock")
    tx = [r["tx"] for r in rows if "tx" in r]
    check(tx == [{"execute": name, "id": i} for i, name in enumerate(
        ("qmp_capabilities", "query-status", "cont", "query-status", "quit"), 1)], "commands")
    responses = []
    events = []
    cursors = [0, 0]
    win = position("window")
    before = position("before_bytes")
    seq = []
    for i, row in enumerate(rows[1:], 1):
        if "tx" in row:
            check(type(row["tx"]["id"]) is int, "tx id")
            seq.append(("tx", row["tx"]["id"]))
        elif "rx" in row:
            frame = row["rx"]
            if "event" in frame:
                check(not set(frame).intersection(("return", "error", "id")), "mixed event")
                events.append((frame["event"], i))
                if frame["event"] == "SHUTDOWN":
                    check(frame["data"]["guest"] is False
                          and frame["data"]["reason"] == "host-qmp-quit", "shutdown")
            else:
                check(set(frame) == {"return", "id"} and type(frame["id"]) is int, "response")
                responses.append(frame["return"])
                seq.append(("rx", frame["id"]))
        elif "uart" in row:
            u = row["uart"]
            c, n = u["channel"], u["end"]
            check(before < i < win and len(seq) == 6 and type(c) is int and c in (0, 1)
                  and type(n) is int and cursors[c] == u["start"] < n <= len(files[c]), "window")
            check(hashlib.sha256(files[c][:n]).hexdigest() == u["sha256"], "prefix mismatch")
            cursors[c] = n
        else:
            check(i in (before, win, len(rows)-1), "unclassified observation")
    check(seq == [(kind, i) for i in range(1, 6) for kind in ("tx", "rx")], "pair order")
    check(before == 5 and rows[before]["before_bytes"] == 0
          and rows[win+1].get("tx") == tx[3] and type(rows[win]["window"]["complete"]) is bool
          and (not require_complete or rows[win]["window"]["complete"])
          and rows[win]["window"]["cursors"] == cursors, "cursor window")
    check([k for k, i in events] == ["RESUME", "SHUTDOWN"]
          and before + 1 < events[0][1] < win and events[1][1] > win + 3, "lifecycle")
    check(responses[1]["running"] is False and responses[3]["running"] is True
          and type(rows[-1].get("exit")) is int and rows[-1]["exit"] == 0, "execution")
    return [f[:n] for f, n in zip(files, cursors)]


def replay(board, root):
    pins = json.loads((root / "inputs.json").read_text())
    check(pins["board"] == board, "profile")
    mode = (root / "trial.txt").read_text().strip() if (root / "trial.txt").is_file() else "single"
    check(mode in ("single", "multi", "onecpu"), "trial")
    result = {}
    refused = 0
    for case in ("data1", "absent", "data2"):
        d = root / case
        attached = case != "absent"
        argv = json.loads((d / "argv.json").read_text())
        check(argv[1:3] == ["-machine", board] and argv.count("-drive") == int(attached)
              and (not attached or argv[-1] == "file=../../card.raw,if=sd,format=raw,snapshot=on")
              and (d / "after.sha256").read_text().strip() == pins["card"], "card")
        accel = "tcg,thread=multi" if mode == "multi" else "tcg,thread=single"
        check(argv[argv.index("-accel")+1] == accel and
              ("maxcpus=1" in argv[argv.index("-append")+1].split()) == (mode == "onecpu"), "variant")
        rows = [json.loads(s) for s in (d / "qmp.jsonl").read_text().splitlines()]
        files = [(d / name).read_bytes() for name in ("uart0", "uart1")]
        main, aux = timeline(rows, files)
        count = 1 if mode == "onecpu" else 4
        check(f"smp: Brought up 1 node, {count} CPU".encode() in main, "online CPU count")
        result[case] = guest(main, aux, board, attached)
        result[case]["warnings"] = [s.decode("ascii", "replace").strip() for s in main.splitlines()
                                    if b"WARNING:" in s or b"timeout" in s.lower()][:16]
        check(guest(main, aux, board, attached) == guest(*files, board, attached), "changed after cutoff")
        for a, b, media in [(main, aux, not attached), (main + main, aux, attached),
                            (main.split(b"CRE_SD END")[0], aux, attached),
                            (main, main, attached), (main.replace(b"READ 32 ", b"READ 31 ")
                             if attached else main.replace(b"END ABSENT", b"END READ"), aux, attached)]:
            try:
                guest(a, b, board, media)
            except ValueError:
                refused += 1
            else:
                raise ValueError("adverse guest accepted")
        for tape, logs in ((rows[:-1], files), (rows, [b"!" + files[0], files[1]]),
                           ([row for row in rows if "uart" not in row], files)):
            try:
                timeline(tape, logs)
            except ValueError:
                refused += 1
            else:
                raise ValueError("adverse timeline accepted")
    return {"schema": "cre.linux.sd-read/1", "board": board, "cases": result,
            "trial": mode, "controls_refused": refused}


if __name__ == "__main__":
    path = Path(sys.argv[2])
    report = replay(sys.argv[1], path)
    print(json.dumps(report, sort_keys=True))
    (path / "result.json").write_text(json.dumps(report, indent=2)+"\n")
