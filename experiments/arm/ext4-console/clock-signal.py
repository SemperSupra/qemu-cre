# SPDX-License-Identifier: MIT
import json
from pathlib import Path
for profile in ("control","fixed"):
    for mode in ("empty","route"):
        d=Path("evidence",profile+"-"+mode)
        states=json.loads((d/"states.json").read_text())
        print(profile,mode,states)
        event=[0x18001,1<<30]
        for k,expected in [("gated",event if profile=="fixed" else [0,0]),("rearmed",event),
                           ("gated_clear",[0,0]),("rearmed_clear",[0,0]),("cmd5_masked",[0x18001,0]),
                           ("ic_mask",[0x18001,0]),("restore",event),("ack",[0,0])]:
            if states[k][:2]!=expected:
                raise ValueError(k)
        if mode=="route" and [states[k+"8"][0] for k in ("attached","moved","returned")]!=[1,0x18001,1]:
            raise ValueError("card")
    d=Path("evidence",profile+"-both","guest")
    raw=(d/"uart0").read_bytes()
    print(profile,raw.count(b"mmc1: Timeout waiting"))
    if b"mmc_request_start: mmc1:" not in raw or (profile=="fixed" and b"mmc1: Timeout waiting" in raw):
        raise ValueError("guest")
