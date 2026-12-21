# SPDX-License-Identifier: MIT
"""Guest storage, requested reboot and no reset controls."""
from pathlib import Path
import os,sys,re
import json,time,subprocess,shutil
from boot import OUT,prepare,args_for,card_hash,run_capture,digest
from verify_sd import timeline,check

def observe(d,record):
    cursors=[0,0]
    start=time.monotonic()
    ready_at=None
    while True:
        prompt=False
        for i in (0,1):
            b=(d/f"uart{i}").read_bytes()
            check(cursors[i]<=len(b)<=2**20,"bounds")
            if len(b)>cursors[i]:
                record("cursor",dict(stderr=(d/"stderr").stat().st_size,channel=i))
                record("uart",dict(channel=i,start=cursors[i],end=len(b),sha256=digest(b)))
                cursors[i]=len(b)
            if mode=="absent":
                prompt |= b"Waiting for root device" in b and time.monotonic()-start>20
            elif mode=="steady":
                prompt |= b"CRE_STEADY" in b and b"crearm login:" in b
            else:
                prompt |= b"CRE_RETURN " in b and b"crearm login:" in b.split(b"CRE_RETURN ")[-1]
        now=time.monotonic()
        if mode=="steady":
            if prompt and ready_at is None:
                ready_at=now
                record("steady_ready",dict(cursors=cursors.copy()))
            if ready_at is not None and now-ready_at>=30:
                record("steady_dwell",dict(seconds=now-ready_at,cursors=cursors.copy()))
                record("window",dict(complete=True,cursors=cursors.copy()))
                return
            if now-start>360:
                record("window",dict(complete=False,cursors=cursors.copy()))
                return
        elif prompt or now-start>(40 if mode=="absent" else 360):
            record("window",dict(complete=prompt,cursors=cursors))
            return
        time.sleep(.1)

lane=sys.argv[1]
board="raspi2b" if lane=="pi2" else "raspi3b"
card=prepare(board)
with open("card.raw","rb") as f:sector=digest(f.read(512))
(OUT/"sector").write_text(sector)
for mode in (["absent",lane] if lane=="pi2" else [lane]):
    d=OUT/mode
    cmd=args_for(board,"absent" if mode=="absent" else "original")
    cmd[0]=str(Path("../bin/fixed/qemu-system-aarch64").resolve())
    i=cmd.index("-append")+1
    if board=="raspi3b":cmd[i]=cmd[i].replace("ttyAMA1","ttyS0")+" 8250.nr_uarts=1"
    if mode=="steady":cmd[i]+=" cresteady"
    run_capture(cmd,d,lambda record,size:observe(d,record),cpu_inventory=True)
    check(card_hash()==card,"backing")
    (d/"after.sha256").write_text(card)
    rows=list(map(json.loads,(d/"qmp.jsonl").read_text().splitlines()))
    log=d/"stderr"
    import collections
    all_lines=pm_lines=log.read_bytes().splitlines(True)
    totals=collections.Counter()
    for line in all_lines:
        if line.startswith(b"SD_CMD "):totals[str(int(line.split()[1],16)&63)]+=1
    bounds=[r["cursor"]["stderr"] for r in rows if "cursor" in r]
    raw=log.read_bytes()
    import gzip
    (d/"sd.gz").write_bytes(gzip.compress(raw,mtime=0))
    windows=[raw[max(0,n-640):n].decode(errors="replace") for n in bounds]
    (d/"sd.json").write_text(json.dumps(dict(commands=totals,windows=windows,edges=raw.count(b"SD_EDGE "),failed=sum(bool(int(l.split()[1],16)&0x4000) for l in all_lines if l.startswith(b"SD_END ")),trace_sha=digest(raw))))
    log.write_bytes(b"".join(l for l in pm_lines if not l.startswith(b"SD_")))
    reset=[r["rx"]["data"] for r in rows if r.get("rx",{}).get("event")=="RESET"]
    b=(d/("uart0" if board=="raspi2b" else "uart1")).read_bytes()
    pm=(d/"stderr").read_bytes()
    ids=re.findall(rb"CRE_BOOT ([0-9a-f-]{36})",b)
    print(mode,ids,reset,pm.count(b"CRE_PM expired"))
    if mode=="absent":
        check(b"Waiting for root device" in b and b"VFS: Mounted root" not in b and not reset,"absence")
        continue
    if mode=="steady":
        dwell=[r["steady_dwell"] for r in rows if "steady_dwell" in r]
        windows=[r["window"] for r in rows if "window" in r]
        check(len(dwell)==1 and dwell[0]["seconds"]>=30 and len(windows)==1 and windows[0]["complete"],"steady dwell")
        check(b"CRE_STEADY" in b and b"CRE_REQUEST_REBOOT" not in b,"steady branch")
        print("STEADY_DWELL_SECONDS",dwell[0]["seconds"])
    n=1 if mode=="steady" else 2
    check(reset==[dict(guest=True,reason="guest-reset")]*(n-1),"origin")
    check(len(set(ids))==len(ids)==n and b.count(b"CRE_SECTOR "+sector.encode())==n,"storage")
    check(b"crearm login:" in b and (n==1 or b"CRE_RETURN "+ids[0] in b),"console")
    check(pm.count(b"CRE_PM expired")==n-1,"watchdog")
