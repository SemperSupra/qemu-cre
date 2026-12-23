# SPDX-License-Identifier: MIT
"""Original tree controls and explicit firmware-like mini UART inputs."""
from pathlib import Path
import os,sys,re
import json,time,subprocess,shutil
from boot import OUT,prepare,args_for,card_hash,run_capture,digest
from verify_sd import timeline,check

def observe(d,record):
    cursors=[0,0]
    start=time.monotonic()
    while True:
        prompt=False
        for i in (0,1):
            b=(d/f"uart{i}").read_bytes()
            check(cursors[i]<=len(b)<=2**20,"bounds")
            if len(b)>cursors[i]:
                record("uart",dict(channel=i,start=cursors[i],end=len(b),sha256=digest(b)))
                cursors[i]=len(b)
            prompt |= b"crearm login:" in b
        if prompt or time.monotonic()-start>180:
            record("window",dict(complete=prompt,cursors=cursors))
            return
        time.sleep(.1)

board="raspi3b"
card=prepare(board)
orig=digest(Path("board.dtb").read_bytes())
check(orig=="f8c5188a8e16ed64455491898fc9292f5a95e849e7e9909856c4198ff1b38a01","base")
result={}
for mode in (("off","on") if sys.argv[1]=="forward" else ("on","off")):
    os.environ["CRE_SDIO"]="1" if mode=="on" else "0"
    d=OUT/mode
    cmd=args_for(board,"original")
    cmd[0]=str(Path("../bin/fixed",cmd[0]).resolve())
    i=cmd.index("-append")+1
    cmd[i]=cmd[i].replace("ttyAMA1","ttyS0")+" 8250.nr_uarts=1"
    tree=Path(cmd[cmd.index("-dtb")+1]).name
    for event in ("sdhci_send_command","sdhci_error","sdhci_set_inserted","sdhci_access","bcm2835_ic_set_gpu_irq"):
        cmd+=["-trace","enable="+event]
    run_capture(cmd,d,lambda record,size:observe(d,record),cpu_inventory=True)
    check(card_hash()==card and digest(Path("board.dtb").read_bytes())==orig,"input drift")
    (d/"after.sha256").write_text(card)
    log=d/"stderr"
    log.write_bytes(b"".join(l for l in log.read_bytes().splitlines(True) if l.startswith(b"sdhci_") or b"GPU irq #62 " in l))
    rows=list(map(json.loads,(d/"qmp.jsonl").read_text().splitlines()))
    ports=timeline(rows[:5]+rows[7:],[(d/f"uart{i}").read_bytes() for i in range(2)],require_complete=False)
    b=b"".join(ports)
    result[mode]=dict(tree=digest(Path(tree).read_bytes()),size=list(map(len,ports)),invalid=b"unable to register 8250 port" in b,
        tty=b"console [ttyS0] enabled" in b,root=b"VFS: Mounted root" in b,prompt=b"crearm login:" in ports[1],
        waits=b.lower().count(b"timeout waiting for hardware interrupt"))
    fn=[x.decode() for x in ports[1].splitlines() if x.startswith(b"CRE_FN ")]
    result[mode]["fn"]=fn
    result[mode]["identity"]=(len(fn)==1 and fn[0].lower().startswith("cre_fn mmc1:1234:1 0x00 0xfffe 0x0001 sdio:c00vfffed0001 ") and b"CRE_FUNCTIONS 1" in b and b"new SDIO card at address 1234" in b) if mode=="on" else (not fn and b"CRE_FUNCTIONS 0" in b and b"new SDIO card" not in b)
    result[mode]["preserved"]=all(x in ports[1] for x in (b"CRE_MMC mmc0 ",b"CRE_MMC mmc1 ",b"brcm,bcm43438-bt",b"CRE_ACTIVE ttyS0",b"CRE_UNIT serial-getty@ttyS0.service",b" r/w."))
    print(mode,result[mode])
    (OUT/"results.json").write_text(json.dumps(result,indent=2))
check(all(r["root"] and not r["waits"] for r in result.values()),"root or wait")
check(all(r["prompt"] and r["tty"] for r in result.values()),"no mini UART")
check(all(r["identity"] and r["preserved"] for r in result.values()),"identity or preservation")
