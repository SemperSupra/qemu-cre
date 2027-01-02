# SPDX-License-Identifier: MIT
"""Synthetic counterexamples; no provider/driver identity is assumed trustworthy."""
from classify import classify
import json
from pathlib import Path
import sys
def fixture(device_type, name, driver, index=0):
    return f"GPU{index}:\n deviceType = {device_type}\n deviceName = {name}\n driverName = {driver}\n"
CPU="PHYSICAL_DEVICE_TYPE_CPU"
GPU="PHYSICAL_DEVICE_TYPE_DISCRETE_GPU"
VIRTUAL="PHYSICAL_DEVICE_TYPE_VIRTUAL_GPU"
sw=fixture(CPU,"llvmpipe example","llvmpipe")
hw=fixture(GPU,"Example card","Example driver")
cases=[
 ("cpu", "Devices:\n"+sw, "SOFTWARE_ONLY"),
 ("software_name", "Devices:\n"+fixture(GPU,"SwiftShader example","example"), "SOFTWARE_ONLY"),
 ("cpu_unspecified_driver", "Devices:\n"+fixture(CPU,"Example","Example driver"), "SOFTWARE_ONLY"),
 ("hardware_advertised", "Devices:\n"+hw, "HARDWARE_LOOKING_UNVERIFIED"),
 ("virtual_advertised", "Devices:\n"+fixture(VIRTUAL,"Generic adapter","Example"), "HARDWARE_LOOKING_UNVERIFIED"),
 ("mixed", "Devices:\n"+sw+fixture(GPU,"Example card","Example",1), "MIXED_UNVERIFIED"),
 ("no_section", sw, "UNKNOWN_INCOMPLETE"),
 ("empty", "Devices:\n", "UNKNOWN_INCOMPLETE"),
 ("missing_driver", "Devices:\n"+sw.replace(" driverName = llvmpipe\n",""), "UNKNOWN_INCOMPLETE"),
 ("duplicate_key", "Devices:\n"+sw+" driverName = another\n", "UNKNOWN_INCOMPLETE"),
 ("duplicate_device", "Devices:\n"+sw+hw, "UNKNOWN_INCOMPLETE"),
 ("missing_value", "Devices:\n"+fixture(CPU,"","llvmpipe"), "UNKNOWN_INCOMPLETE"),
 ("second_section", "Devices:\n"+sw+"Devices:\n"+hw, "UNKNOWN_INCOMPLETE"),
 ("orphan", "Devices:\n deviceType = "+CPU+"\n"+sw, "UNKNOWN_INCOMPLETE"),
]
results=[]
for name,summary,expected in cases:
    result=classify(summary)
    if result["classification"]!=expected or result["hardware_qualified"] is not False:
        raise RuntimeError(f"case {name}: {result}")
    results.append({"case":name,"classification":expected,"hardware_qualified":False})
verdict={"verdict":"PASS","cases":results,"count":len(results),"scope":"synthetic classification only"}
Path(sys.argv[1]).write_text(json.dumps(verdict,indent=2,sort_keys=True)+"\n")
print(json.dumps(verdict,sort_keys=True))
