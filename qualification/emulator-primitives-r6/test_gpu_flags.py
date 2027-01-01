# SPDX-License-Identifier: MIT
"""Receipt replay against a previously checked pair. No GPU or QEMU launch."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

def main():
    stock, candidate = [Path(p).resolve() for p in sys.argv[1:]]
    doc = json.loads(candidate.read_bytes())
    if doc["cell"] != "gpu-backing":
        raise ValueError("GPU pair required")
    with tempfile.TemporaryDirectory() as work:
        changed = Path(work) / "changed.json"
        command = [sys.executable] + (["-O"] if sys.flags.optimize else [])
        command.extend([str(Path(__file__).with_name("validate.py")), str(stock), str(changed),
                        "--upstream-pin","88504569ca0b866453260fbc01f7990bbbf40b47"])
        for flags in (1, -1, 3, 4294967297, 0, True):
            doc["subject"]["commands"][0]["flags"] = flags
            changed.write_text(json.dumps(doc))
            p = subprocess.run(command, env=dict(os.environ,GITHUB_SHA=doc["head"]),
                               capture_output=True,text=True,timeout=10)
            valid = type(flags) is int and flags == 1
            if (p.returncode == 0) != valid or (not valid and
                    not any(s in p.stderr for s in ("fence/readback","command field type"))):
                raise ValueError((flags,p.returncode,p.stderr))
    print("original accepted and five altered flag values refused")


if __name__=="__main__":
    main()
