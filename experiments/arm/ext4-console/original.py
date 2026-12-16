# SPDX-License-Identifier: MIT
import json
from pathlib import Path
from boot import OUT,prepare,args_for,sample,card_hash,run_capture
from verify_sd import timeline,check

board="raspi3b"
card=prepare(board)
results={}
for name in ("control1","fixed1","fixed2","control2"):
    dest=OUT/name
    cmd=args_for(board,"original")
    cmd[cmd.index("-append")+1]=cmd[cmd.index("-append")+1].replace("ttyAMA1","ttyS0")
    cmd[0]=str(Path("../bin",name[:-1],cmd[0]).resolve())
    for event in ("sdhci_send_command","sdhci_error","sdhci_set_inserted","sdhci_access","bcm2835_ic_set_gpu_irq"):
        cmd+=["-trace","enable="+event]
    run_capture(cmd,dest,lambda record,size:sample(dest,record,"original"),cpu_inventory=True)
    after=card_hash()
    (dest/"after.sha256").write_text(after+"\n")
    check(after==card,"backing")
    log=dest/"stderr"
    with log.open("rb") as f:
        filtered=b"".join(l for l in f if l.startswith(b"sdhci_") or b"GPU irq #62 " in l)
    log.write_bytes(filtered)
    rows=[json.loads(x) for x in (dest/"qmp.jsonl").read_text().splitlines()]
    check(rows[5]["tx"]["execute"]=="query-cpus-fast" and len({c["thread-id"] for c in rows[6]["rx"]["return"]})==4,"cpu")
    raw,aux=timeline(rows[:5]+rows[7:],[(dest/f).read_bytes() for f in ("uart0","uart1")],require_complete=False)
    required=[b"VFS: Mounted root (ext4 filesystem) readonly on device 179:2.",b"CRE_GEN_LINK serial-getty@ttyS0.service",
              b"3f202000.mmc/mmc_host/mmc0",b"3f300000.mmcnr/mmc_host/mmc1",b"Debian GNU/Linux 13 crearm ttyS0",b"crearm login:"]
    result=dict(prompt=all(t in raw+aux for t in required) and (raw+aux).count(b"Linux version ")==1,
                waits=(raw+aux).lower().count(b"timeout waiting for hardware interrupt"),
                cmd5=filtered.count(b"sdhci_send_command CMD05"),failed_init=b"mmc1: Failed to initialize" in raw)
    results[name]=result
    print(name,result)
    (OUT/"results.json").write_text(json.dumps(results,indent=2))
for name,r in results.items():
    check(r["prompt"] and r["cmd5"]>0 and (name.startswith("control") or not r["waits"]),name)
