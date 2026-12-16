# SPDX-License-Identifier: MIT
"""Read only text evidence. No guest launch and no console input."""
import hashlib
import json
from pathlib import Path
import re
import sys

from boot import args_for
from verify_sd import check, timeline


def inspect(raw, aux, board, attached):
    check(raw.count(b"Linux version ") == 1 and not aux, "UART epochs")
    check(b"Kernel panic" not in raw and b"Oops:" not in raw, "kernel failure")
    model, suffix, console = (("2", "7", "ttyAMA0") if board == "raspi2b" else ("3", "8", "ttyAMA1"))
    for text in (f"Raspberry Pi {model} Model B", f"Linux version 6.18.66-v{suffix}+",
                 "smp: Brought up 1 node, 4 CPUs", f"console [{console}] enabled",
                 "sdhost-bcm2835 3f202000.mmc: loaded"):
        check(text.encode() in raw, "missing " + text)
    if not attached:
        check(b"Waiting for root device /dev/mmcblk0p2" in raw and not any(
            t in raw for t in (b"VFS: Mounted root", b"CRE_ROOT", b"systemd[1]", b"login:", b"mmcblk0: mmc")),
              "absent-card contradiction")
        return {"outcome": "ROOT_WAIT_NO_CARD"}
    check(b"timeout waiting for hardware interrupt" not in raw.lower()
          and b"EXT4-fs error" not in raw, "guest I/O error")
    offsets = []
    for token in (b"mmcblk0: mmc", b"VFS: Mounted root (ext4 filesystem)",
                  b"systemd[1]: systemd ", b"running in system mode", b"CRE_ROOT id=debian version=13",
                  ("CRE_UNIT serial-getty@" + console + ".service").encode(), b"crearm login:"):
        pos = raw.find(token)
        check(pos >= 0 and (not offsets or offsets[-1] < pos), "missing or unordered " + repr(token))
        offsets.append(pos)
    check(raw.count(b"crearm login:") == 1, "prompt count")
    return {"outcome": "PRE_INPUT_PROMPT", "offsets": offsets, "console": console}


def replay(board, root):
    pins = json.loads((root / "inputs.json").read_text())
    check(pins["board"] == board and pins["packages"] == hashlib.sha256(
        (root / "packages.sha256").read_bytes()).hexdigest(), "input pins")
    cases = {}
    negative = 0
    for case in ("data1", "absent", "data2"):
        d = root / case
        attached = case != "absent"
        check(json.loads((d / "argv.json").read_text()) == args_for(board, attached)
              and (d / "after.sha256").read_text().strip() == pins["card"], "argv or card")
        rows = [json.loads(s) for s in (d / "qmp.jsonl").read_text().splitlines()]
        check(rows[5]["tx"] == {"execute": "query-cpus-fast", "id": 6}
              and rows[6]["rx"]["id"] == 6 and all(a["ns"] < b["ns"]
              for a,b in zip(rows, rows[1:])), "inventory")
        cpus = rows[6]["rx"]["return"]
        check(sorted(x["cpu-index"] for x in cpus) == list(range(4)) and
              len({x["thread-id"] for x in cpus}) == 4 and all(
                  type(x["thread-id"]) is int and x["thread-id"] > 0 for x in cpus), "CPU threads")
        data = [(d / n).read_bytes() for n in ("uart0", "uart1")]
        main, aux = timeline(rows[:5]+rows[7:], data, require_complete=attached)
        win = next(r for r in rows if "window" in r)
        start = next(r for r in rows if r.get("rx", {}).get("id") == 3)
        elapsed = (win["ns"] - start["ns"]) / 1e9
        check(win["window"]["complete"] is attached and (attached or elapsed >= 20), "time bound")
        result = inspect(main, aux, board, attached)
        check(result == inspect(*data, board, attached), "changed after cutoff")
        cases[case] = dict(**result, elapsed_s=round(elapsed, 3), uart0_bytes=len(main),
                           warnings=[l.decode("ascii","replace")[:200] for l in main.splitlines()
                                     if b"WARNING:" in l or b"timeout" in l.lower()][:12])
        for x,y,z in [(main,aux,not attached),(main,main,attached),(main+main,aux,attached),
                      (main.replace(b"crearm login:",b"") if attached else main+b"login:",aux,attached),
                      (main.replace(b"CRE_UNIT",b"?") if attached else main+b"CRE_ROOT",aux,attached)]:
            try:
                inspect(x,y,board,z)
            except ValueError:
                negative += 1
            else:
                raise ValueError("adverse report accepted")
    return {"schema":"cre.arm.ext4-console/1", "board":board, "cases":cases, "refusals":negative}


if __name__ == "__main__":
    folder = Path(sys.argv[2])
    report = replay(sys.argv[1], folder)
    print(json.dumps(report, indent=2))
    (folder / "result.json").write_text(json.dumps(report,indent=2)+"\n")
