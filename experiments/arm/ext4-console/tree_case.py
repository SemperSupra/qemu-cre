# SPDX-License-Identifier: MIT
"""Prepare a single property intervention in the public Pi 3B tree."""
import difflib
import hashlib
from pathlib import Path
import subprocess


def create():
    def read(*args):
        return subprocess.check_output(args, text=True).strip()

    stock = "board.dtb"
    derived = "pl011.dtb"
    port = "/soc/serial@7e201000"
    nodes = read("fdtget", "-l", stock, port).splitlines()
    print("PL011 children", nodes)
    bt, = [port + "/" + n for n in nodes if n.split("@")[0] == "bluetooth"]
    compat = read("fdtget", "-t", "s", stock, bt, "compatible")
    before = read("fdtget", "-t", "s", "-d", "absent", stock, bt, "status")
    if before not in ("okay", "ok", "absent") or "brcm," not in compat:
        raise ValueError((before, compat))
    Path(derived).write_bytes(Path(stock).read_bytes())
    subprocess.run(["fdtput", "-t", "s", derived, bt, "status", "disabled"], check=True)
    if read("fdtget", "-t", "s", derived, bt, "status") != "disabled":
        raise ValueError("DT readback")
    a,b = [read("dtc", "-qqq", "-s", "-I", "dtb", "-O", "dts", x).splitlines() for x in (stock, derived)]
    delta = list(difflib.unified_diff(a, b, lineterm=""))
    minus = [x[1:].strip() for x in delta[2:] if x.startswith("-")]
    plus = [x[1:].strip() for x in delta[2:] if x.startswith("+")]
    if plus != ['status = "disabled";'] or minus != ([] if before == "absent" else [f'status = "{before}";']):
        raise ValueError(delta[:20])
    return dict(node=bt, compatible=compat, before=before, after="disabled",
                dtc=read("dtc", "--version"), delta=delta,
                sha256=hashlib.sha256(Path(derived).read_bytes()).hexdigest())
