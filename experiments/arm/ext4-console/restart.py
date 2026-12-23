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
            prompt |= b"CRE_RETURN " in b and b"crearm login:" in b.split(b"CRE_RETURN ")[-1]
        if prompt or time.monotonic()-start>390:
            record("window",dict(complete=prompt,cursors=cursors))
            return
        time.sleep(.1)

board="raspi3b"
card=prepare(board)
orig=digest(Path("board.dtb").read_bytes())
check(orig=="f8c5188a8e16ed64455491898fc9292f5a95e849e7e9909856c4198ff1b38a01","base")
result={}
for mode in [sys.argv[1]]:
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
    reset=[r["rx"]["data"] for r in rows if r.get("rx",{}).get("event")=="RESET"]
    b=(d/"uart1").read_bytes()
    ids=re.findall(rb"CRE_BOOT ([0-9a-f-]{36})",b)
    print(ids,reset,b.count(b"CRE_FN "),b.count(b"CRE_OBSERVED"))
    check(reset==[dict(guest=True,reason="guest-reset")],"guest reboot")
    check(len(set(ids))==len(ids)==2 and b"CRE_RETURN "+ids[0] in b,"epochs")
    epochs=b.split(b"CRE_REQUEST_REBOOT")
    check(len(epochs)==2 and b"crearm login:" in epochs[1],"prompt")
    for e in epochs:
        for x in (b"CRE_ACTIVE ttyS0",b"CRE_MMC mmc0 ",b"CRE_MMC mmc1 ",b"CRE_OBSERVED",b"brcm,bcm43438-bt",b"VFS: Mounted root",b" r/w."):
            check(x in e,x)
        check(e.count(b"CRE_FN ")==int(mode=="on") and (b"sdio:c00vFFFEd0001" in e)==(mode=="on"),"identity")
