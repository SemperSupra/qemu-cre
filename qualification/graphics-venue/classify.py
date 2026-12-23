# SPDX-License-Identifier: MIT
"""Classify a Vulkan summary conservatively; never grant hardware qualification."""
import json
import re
import sys
from pathlib import Path
KEYS = {"deviceType", "deviceName", "driverName"}
CPU = "PHYSICAL_DEVICE_TYPE_CPU"
SOFTWARE = ("llvmpipe", "lavapipe", "swiftshader", "software rasterizer")

def classify(text):
    section=False
    devices={}
    current=None
    bad=False
    for line in text.splitlines():
        # Restrict parsing to the actual Devices section of vulkaninfo --summary.
        if line.strip()=="Devices:":
            if section:
                bad=True
            section=True
            current=None
            continue
        if not section:
            continue
        header=re.fullmatch(r"\s*GPU(\d+)\s*:\s*",line)
        if header:
            current=header.group(1)
            if current in devices:
                bad=True
            devices.setdefault(current,{})
            continue
        field=re.fullmatch(r"\s*(deviceType|deviceName|driverName)\s*=\s*(.*?)\s*",line)
        if field:
            if current is None:
                bad=True
                continue
            key,value=field.groups()
            if key in devices[current] or not value:
                bad=True
            devices[current][key]=value
    ordered=[devices[k] for k in sorted(devices,key=int)]
    complete=section and bool(ordered) and not bad and all(set(x)==KEYS for x in ordered)
    if not complete:
        state="UNKNOWN_INCOMPLETE"
    else:
        classifications=[]
        for d in ordered:
            text_identity=(d["deviceName"]+" "+d["driverName"]).lower()
            known_sw=any(x in text_identity for x in SOFTWARE)
            if d["deviceType"]==CPU or known_sw:
                classifications.append("SOFTWARE")
            else:
                classifications.append("UNVERIFIED")
        if all(x=="SOFTWARE" for x in classifications):
            state="SOFTWARE_ONLY"
        elif "SOFTWARE" in classifications:
            state="MIXED_UNVERIFIED"
        else:
            state="HARDWARE_LOOKING_UNVERIFIED"
    return {"classification":state,"device_count":len(ordered),
            "devices":ordered,"hardware_qualified":False,
            "scope":"API enumeration; advertised fields are not rendering or hardware-use proof"}

if __name__=="__main__":
    if len(sys.argv)!=3:
        sys.exit("usage: classify.py SUMMARY RESULT_JSON")
    result=classify(Path(sys.argv[1]).read_text())
    Path(sys.argv[2]).write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
    print(json.dumps(result,sort_keys=True))
    # Software reference gate, not hardware acceptance.
    sys.exit(0 if result["classification"]=="SOFTWARE_ONLY" else 2)
