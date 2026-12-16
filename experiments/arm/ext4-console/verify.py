# SPDX-License-Identifier: MIT
"""Read only text evidence. No guest launch and no console input."""
import hashlib
import json
from pathlib import Path
import re
import sys

from boot import args_for, cases as case_order
from linux_sd import PINS, ROOT
from verify_sd import check, timeline


def irq_count(raw, board):
    # Only the identified secondary controller can be isolated from the
    # root observation. Its timeout still fails the combined experiment.
    timed = [l.strip() for l in raw.lower().splitlines() if b"timeout waiting for hardware interrupt" in l]
    check(not timed or (board == "raspi3b" and all(
        re.fullmatch(rb"\[ *[0-9]+\.[0-9]+\] mmc1: timeout waiting for hardware interrupt\.", l)
        for l in timed)), "root or unidentified IRQ timeout")
    check(b"ext4-fs error" not in raw.lower() and b"i/o error" not in raw.lower(), "root error")
    return len(timed)


def inspect(raw, aux, board, attached, original=False, early=True):
    check(raw.count(b"Linux version ") == 1 and not aux, "UART epochs")
    check(b"Kernel panic" not in raw and b"Oops:" not in raw, "kernel failure")
    model, suffix, console = (("2", "7", "ttyAMA0") if board == "raspi2b" else ("3", "8", "ttyAMA1"))
    for text in (f"Raspberry Pi {model} Model B", f"Linux version 6.18.66-v{suffix}+",
                 "smp: Brought up 1 node, 4 CPUs", f"console [{console}] enabled",
                 "sdhost-bcm2835 3f202000.mmc: loaded"):
        check(text.encode() in raw, "missing " + text)
    secondary = irq_count(raw, board)
    if not attached:
        check(b"Waiting for root device /dev/mmcblk0p2" in raw and not any(
            t in raw for t in (b"VFS: Mounted root", b"CRE_", b"running in system mode", b"systemd[1]", b"login:", b"mmcblk0: mmc")),
              "absent-card contradiction")
        return {"outcome": "ROOT_WAIT_NO_CARD", "mmc1_timeouts":secondary}
    check(b"mmcblk0: mmc0:4567 QEMU!" in raw and b" mmcblk0: p2" in raw and
          b"EXT4-fs (mmcblk0p2): mounted filesystem" in raw and
          b"VFS: Mounted root (ext4 filesystem) readonly on device 179:2." in raw, "root attribution")
    check(re.search(rb"systemd [0-9][^\r\n]+ running in system mode", raw), "systemd banner")
    check(b"ldconfig.service: Failed" not in raw, "ldconfig failed")
    check(raw.count(b"CRE_OBSERVED") == 1 and raw.count(b"CRE_ROOT") == 1, "observation count")
    wanted = ("CRE_UNIT serial-getty@" + console + ".service").encode()
    if original:
        check(b"login:" not in raw and b"CRE_UNIT " not in raw and
              b"serial serial0: tty port ttyAMA1 registered" in raw and
              b"CRE_CHILD /sys/bus/serial/devices/serial0-0/of_node/compatible brcm,bcm43438-bt" in raw and b"Startup finished in" in raw,
              "unmodified tree observations")
        tail = [b"CRE_TTY ttyAMA1 dev=0 sys=0", b"CRE_CHILD ", b"CRE_OBSERVED"]
    else:
        check(b"CRE_CHILD " not in raw and raw.count(wanted) == 1 and
              raw.count(b"crearm login:") == 1, "serial port ownership")
        tail = [f"CRE_TTY {console} dev=1 sys=1".encode(), wanted, b"CRE_OBSERVED",
                f"Debian GNU/Linux 13 crearm {console}".encode(), b"crearm login:"]
    generation = []
    if early:
        expected = 0 if original else 1
        check(raw.count(b"CRE_GEN_BEGIN") == raw.count(b"CRE_GEN_END") == 1 and
              raw.count(b"CRE_GEN_LINK") == expected, "generator invocation")
        generation = [b"CRE_GEN_BEGIN argc=3"]
        if expected:
            generation.append(wanted.replace(b"CRE_UNIT", b"CRE_GEN_LINK"))
        generation.append(f"CRE_GEN_END rc=0 links={expected}".encode())
        check(re.search(rb"CRE_MMC mmc0 [^\r\n]+/3f202000.mmc/mmc_host/mmc0",raw), "SDHOST path")
        if board == "raspi3b":
            check(re.search(rb"CRE_MMC mmc1 [^\r\n]+/3f300000.mmcnr/mmc_host/mmc1",raw), "MMC1 path")
    offsets = []
    for token in (b"mmcblk0: mmc", b"VFS: Mounted root (ext4 filesystem)",
                  b"Run /sbin/init as init process", b"running in system mode", *generation, b"CRE_ROOT id=debian version=13",
                  f"CRE_ACTIVE {console}".encode(), *tail):
        pos = raw.find(token)
        check(pos >= 0 and (not offsets or offsets[-1] < pos), "missing or unordered " + repr(token))
        offsets.append(pos)
    return {"mmc1_timeouts":secondary, "generator_observed":early,
            "outcome": "SERDEV_NO_TTY" if original else "PRE_INPUT_PROMPT", "offsets": offsets, "console": console}


def replay(board, root, *, early=True):
    pins = json.loads((root / "inputs.json").read_text())
    check(pins.get("generator_observer", False) is early, "observer profile")
    check(board in PINS and re.fullmatch("[0-9a-f]{64}", pins["card"]), "board or backing")
    check(pins["board"] == board and pins["packages"] == hashlib.sha256(
        (root / "packages.sha256").read_bytes()).hexdigest(), "input pins")
    for rel, blob, name in PINS[board]:
        asset = pins["assets"][name]
        check(asset["git_blob"] == blob and asset["url"] == ROOT+rel and
              re.fullmatch("[0-9a-f]{64}", asset["sha256"]), "asset identity")
    if board == "raspi3b":
        dt = pins["derived"]
        check(dt["node"] == "/soc/serial@7e201000/bluetooth" and dt["compatible"] == "brcm,bcm43438-bt"
              and dt["before"] in ("ok","okay","absent") and dt["after"] == "disabled"
              and re.fullmatch("[0-9a-f]{64}", dt["sha256"]) and
              dt["sha256"] == "64d0599bb7293b7433d11f1894b7e53a69c9170a16537efa6f459dece69f7297"
              and pins["assets"]["board.dtb"]["sha256"] == "f8c5188a8e16ed64455491898fc9292f5a95e849e7e9909856c4198ff1b38a01", "intervention")
    cases = {}
    negative = 0
    for case in case_order(board):
        d = root / case
        attached = case != "absent"
        original = case == "original"
        positive = attached and not original
        check(json.loads((d / "argv.json").read_text()) == args_for(board, case)
              and (d / "after.sha256").read_text().strip() == pins["card"], "argv or card")
        rows = [json.loads(s) for s in (d / "qmp.jsonl").read_text().splitlines()]
        check(rows[5]["tx"] == {"execute": "query-cpus-fast", "id": 6}
              and set(rows[6]["rx"]) == {"return","id"} and rows[6]["rx"]["id"] == 6
              and all(type(r["ns"]) is int and len(r)==2 for r in rows) and all(a["ns"] < b["ns"]
              for a,b in zip(rows, rows[1:])), "inventory")
        cpus = rows[6]["rx"]["return"]
        check(sorted(x["cpu-index"] for x in cpus) == list(range(4)) and
              len({x["thread-id"] for x in cpus}) == 4 and all(
                  type(x["cpu-index"]) is int and type(x["thread-id"]) is int and x["thread-id"] > 0 for x in cpus), "CPU threads")
        data = [(d / n).read_bytes() for n in ("uart0", "uart1")]
        main, aux = timeline(rows[:5]+rows[7:], data, require_complete=positive)
        win = next(r for r in rows if "window" in r)
        start = next(r for r in rows if r.get("rx", {}).get("id") == 3)
        elapsed = (win["ns"] - start["ns"]) / 1e9
        check(win["window"]["complete"] is positive and (positive or elapsed >= (90 if original else 20)), "time bound")
        result = inspect(main, aux, board, attached, original, early)
        check(result == inspect(*data, board, attached, original, early), "changed after cutoff")
        cases[case] = dict(**result, elapsed_s=round(elapsed, 3), uart0_bytes=len(main),
                           warnings=[l.decode("ascii","replace")[:200] for l in main.splitlines()
                                     if b"WARNING:" in l or b"timeout" in l.lower()][:12])
        for x,y,z in [(main+b"\n[    9.120500] mmc0: Timeout waiting for hardware interrupt.\n",aux,attached),
                      (main,aux,not attached),(main,main,attached),(main+main,aux,attached),
                      (main.replace(b"crearm login:",b"") if positive else main+b"login:",aux,attached),
                      (main.replace(b"CRE_OBSERVED",b"?") if attached else main+b"CRE_ROOT",aux,attached)]:
            try:
                inspect(x,y,board,z,original,early)
            except ValueError:
                negative += 1
            else:
                raise ValueError("adverse report accepted")
    held = sum(r["mmc1_timeouts"] for r in cases.values())
    return {"schema":"cre.arm.ext4-console/2", "mmc1_timeouts":held,
            "result":"HOLD_MMC1" if held else "CONSOLE_CONTROL_COMPLETE", "board":board, "cases":cases, "refusals":negative}


if __name__ == "__main__":
    folder = Path(sys.argv[2])
    report = replay(sys.argv[1], folder)
    print(json.dumps(report, indent=2))
    (folder / "result.json").write_text(json.dumps(report,indent=2)+"\n")
    if report["mmc1_timeouts"]:
        sys.exit(2)
