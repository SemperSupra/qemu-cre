# SPDX-License-Identifier: MIT
"""Same backing, same exposed PL011. Change only the secondary host's status."""
import json
import subprocess
from pathlib import Path
import shutil
import difflib
from boot import prepare, args_for, run_capture, sample, OUT, card_hash, digest
from verify_sd import timeline, check

board = "raspi3b"
node = "/soc/mmcnr@7e300000"
base, off = "pl011.dtb", "isolated.dtb"
identity = prepare(board)
shutil.copyfile(base,off)
subprocess.run(["fdtput","-t","s",off,node,"status","disabled"],check=True)
trees = [subprocess.check_output(["dtc","-qqq","-s","-I","dtb","-O","dts",x],text=True).splitlines() for x in (base,off)]
delta = list(difflib.unified_diff(*trees,lineterm=""))
check([s[1:].strip() for s in delta[2:] if s.startswith(("+","-"))] ==
      ['status = "okay";','status = "disabled";'], "tree delta")
check(subprocess.check_output(["fdtget",off,node,"status"]).strip()==b"disabled","status")
results = {}
for case in ("before","isolated","after"):
    d = OUT/case
    args = args_for(board,"data1")
    if case=="isolated":
        args[args.index("-dtb")+1]="../../"+off
    run_capture(args,d,lambda record,size: sample(d,record,"data1"),cpu_inventory=True)
    check(card_hash()==identity,"backing")
    rows = [json.loads(x) for x in (d/"qmp.jsonl").read_text().splitlines()]
    check(rows[5]["tx"]=={"execute":"query-cpus-fast","id":6} and rows[6]["rx"]["id"]==6 and
          len({x["thread-id"] for x in rows[6]["rx"]["return"]})==4,"cpu")
    raw,aux = timeline(rows[:5]+rows[7:],[(d/n).read_bytes() for n in ("uart0","uart1")])
    check(not aux and raw.count(b"Linux version ")==1 and raw.count(b"crearm login:")==1 and
          b"VFS: Mounted root (ext4 filesystem) readonly on device 179:2." in raw and
          b"CRE_GEN_LINK serial-getty@ttyAMA1.service" in raw and
          b"3f202000.mmc/mmc_host/mmc0" in raw, "boot")
    check(b"mmc0: timeout" not in raw.lower() and b"EXT4-fs error" not in raw,"root error")
    host = b"3f300000.mmcnr/mmc_host/mmc1" in raw
    check(host == (case!="isolated"),"controller")
    warnings=[x.decode().strip() for x in raw.splitlines() if b"mmc1:" in x]
    check(host or not warnings,"unexpected secondary traffic")
    results[case]=dict(secondary=host,timeouts=raw.lower().count(b"mmc1: timeout waiting for hardware interrupt"),messages=warnings,card=identity)
    print(case,results[case])
(OUT/"comparison.json").write_text(json.dumps(dict(delta=delta,isolated=digest(Path(off).read_bytes()),
    cases=results,qualification="secondary unqualified"),indent=2))
