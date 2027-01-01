# SPDX-License-Identifier: MIT
"""Observe read-window interrupt associations on the pinned Pi 3B Linux fixture."""
from pathlib import Path
import json
import re
import sys


def require(ok, label):
    if not ok:
        raise ValueError(label)


def analyze(text, baseline=False):
    irq_ids = {"50":"60:", "52":"62:", "88":"98:"}
    before = [] if baseline else list(irq_ids)
    expected = ([("BEFORE", k) for k in before] +
                [("BEFORE","disk"), ("AFTER","disk")] +
                [("AFTER", k) for k in before])
    runs = []
    active = None
    for line in text.splitlines():
        if line.startswith("CRE_READ_BEGIN "):
            require(active is None, "overlap")
            active = line.split()[1].split("=")[1]
            require(active == ("direct" if len(runs)%2 else "warm"), "order")
            data = {}
        elif line.startswith(("CRE_READ_DISK_", "CRE_R5_IRQ_")):
            tokens = line.split()
            require(active and tokens[1] == "kind="+active, "unbound sample")
            side = tokens[0].split("_")[-1]
            require(side in ("BEFORE", "AFTER"), "phase")
            if tokens[0].startswith("CRE_READ_DISK"):
                require(tokens[2:5] == ["179","0","mmcblk0"], "disk")
                label = "disk"
                vals = [int(tokens[i]) for i in (5,7,9,11)]
            else:
                require(tokens[7]=="ARMCTRL-level" and tokens[9]=="Edge", "controller")
                label = tokens[8]
                require((label, " ".join(tokens[10:])) in
                        {("50","DMA IRQ"),("52","DMA IRQ"),("88","mmc0")}, "line")
                require(tokens[2] == irq_ids[label], "IRQ identity")
                vals = list(map(int,tokens[3:7]))
            key = (side,label)
            require(key not in data and min(vals)>=0, "duplicate or invalid")
            data[key] = vals
        elif line.startswith("CRE_READ_END "):
            require(active and line.split()[1]=="kind="+active, "end")
            require(list(data) == expected, "sample chronology")
            result = {"kind":active}
            for label in (["disk"] if baseline else ["disk","50","52","88"]):
                require(all((side,label) in data for side in ("BEFORE","AFTER")), "missing")
                delta = [y-x for x,y in zip(data["BEFORE",label],data["AFTER",label])]
                require(min(delta)>=0, "counter regression")
                result[label] = delta if label=="disk" else sum(delta)
            runs.append(result)
            active = None
    require(active is None and len(runs)>=6 and len(runs)%2==0, "incomplete pairs")
    pairs = list(zip(runs[::2],runs[1::2]))
    matched = [(a,b) for a,b in pairs if a["disk"][:2]==[0,0] and b["disk"][:2]==[64,8192]]
    doc = dict(pairs=len(pairs),matched=len(matched),windows=runs,
               scope="observational only, writes and background activity included")
    if not baseline:
        doc["direct_higher"] = {k:sum(b[k]>a[k] for a,b in matched) for k in ("50","52","88")}
    return doc


if __name__=="__main__":
    report=analyze(Path(sys.argv[1]).read_text(errors="replace"))
    print(json.dumps(report,sort_keys=True))
    require(report["matched"]>=3, "too few matched windows")
