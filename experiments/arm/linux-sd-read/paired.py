# SPDX-License-Identifier: MIT
"""Same-host, same-input comparison. A bounded miss is not a storage error."""
import json
from pathlib import Path
import sys

from linux_sd import OUT, digest, launch_args, prepare, run_capture, sample
from verify_sd import check, guest, timeline

TRIALS = ("default1", "single", "multi", "default2")


def command(mode):
    cmd = launch_args("raspi2b")
    pos = cmd.index("-accel")
    if mode.startswith("default"):
        del cmd[pos:pos+2]
    else:
        cmd[pos+1] = "tcg,thread=" + mode
    return cmd + ["-drive", "file=../../card.raw,if=sd,format=raw,snapshot=on"]


def run():
    identity = prepare("raspi2b")
    for mode in TRIALS:
        case = OUT / mode
        run_capture(command(mode), case,
                    lambda record, size: sample(case, record, 48), cpu_inventory=True)
        after = digest(Path("card.raw").read_bytes())
        (case / "after.sha256").write_text(after + "\n")
        check(identity == after, "card identity")
        print(mode, (case / "uart0").read_bytes()[-480:])


def replay(root):
    pins = json.loads((root / "inputs.json").read_text())
    check(pins["board"] == "raspi2b", "profile")
    out = {}
    for mode in TRIALS:
        case = root / mode
        check(json.loads((case / "argv.json").read_text()) == command(mode), "guest command")
        check((case / "after.sha256").read_text().strip() == pins["card"], "backing changed")
        rows = [json.loads(s) for s in (case / "qmp.jsonl").read_text().splitlines()]
        check(type(rows[5]["tx"]["id"]) is int and rows[5]["tx"] == {"execute": "query-cpus-fast", "id": 6}
              and type(rows[6]["rx"]["id"]) is int and rows[6]["rx"]["id"] == 6 and all(a["ns"] < b["ns"]
              for a, b in zip(rows, rows[1:])), "inventory order")
        cpus = rows[6]["rx"]["return"]
        check(sorted(c["cpu-index"] for c in cpus) == list(range(4)) and
              all(type(c["thread-id"]) is int and c["thread-id"] > 0 for c in cpus), "CPU identity")
        threads = len({c["thread-id"] for c in cpus})
        check(threads in (1, 4), "unclassified TCG thread count")
        if mode in ("single", "multi"):
            check(threads == (1 if mode == "single" else 4), "unrealized explicit mode")
        # Validate and remove only the extra paused inventory pair.
        core = rows[:5] + rows[7:]
        window = next(r for r in core if "window" in r)
        files = [(case / name).read_bytes() for name in ("uart0", "uart1")]
        main, aux = timeline(core, files, require_complete=False)
        seconds = (window["ns"] - next(r["ns"] for r in core if r.get("rx", {}).get("id") == 3)) / 1e9
        check(b"smp: Brought up 1 node, 4 CPUs" in main, "guest SMP")
        if window["window"]["complete"]:
            record = guest(main, aux, "raspi2b", True)
            check(record == guest(*files, "raspi2b", True), "late change")
            verdict = "READ"
        else:
            check(seconds >= 48 and b"CRE_SD END " not in main and b"CRE_SD " not in aux
                  and main.count(b"Linux version ") == 1, "unexplained cutoff")
            verdict, record = "NO_COMPLETE_REPORT", {}
        out[mode] = dict(threads=threads, observed=verdict, elapsed_s=round(seconds, 3),
                         uart0_bytes=len(main), **record)
    return {"schema": "cre.linux.sd-paired/1", "trials": out}


if __name__ == "__main__":
    if sys.argv[1] == "run":
        run()
        root = OUT
    else:
        root = Path(sys.argv[1])
    result = replay(root)
    print(json.dumps(result, indent=2))
    (root / "paired.json").write_text(json.dumps(result, indent=2) + "\n")
    if not all(row["observed"] == "READ" for row in result["trials"].values()):
        sys.exit(2)
