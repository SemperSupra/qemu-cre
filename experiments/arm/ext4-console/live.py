# SPDX-License-Identifier: MIT
"""Live SDIO function enable in one Pi Linux boot."""
from pathlib import Path
import os,sys,re
import json,time,subprocess,shutil
from boot import OUT,prepare,args_for,card_hash,run_capture,digest
from verify_sd import timeline,check

TIMED={"timed-early":3.2,"timed-mid":5.0,"timed-stuck":3.8}

def observe(d,record):
    cursors=[0,0]
    start=time.monotonic()
    armed=released=False
    arm_time=None
    while True:
        prompt=False
        for i in (0,1):
            b=(d/f"uart{i}").read_bytes()
            check(cursors[i]<=len(b)<=2**20,"bounds")
            if len(b)>cursors[i]:
                record("uart",dict(channel=i,start=cursors[i],end=len(b),sha256=digest(b)))
                cursors[i]=len(b)
            if i==1:
                if not armed and b"CRE_ARM" in b:
                    armed=True
                    arm_time=time.monotonic()
                    if mode!="normal":(d/"fault").touch()
                    record("arm",mode)
                if mode in TIMED and armed and not released and time.monotonic()-arm_time>=TIMED[mode]:
                    (d/"fault").unlink()
                    released=True
                    record("timed_release",dict(target=TIMED[mode],elapsed=time.monotonic()-arm_time))
                if not released and mode in ("return","stuck") and b"CRE_BACKOFF" in b:
                    (d/"fault").unlink()
                    released=True
                    record("release",mode)
                if not released and mode in ("late-ready","late-transport") and b"CRE_FIRST_UNBOUND" in b:
                    (d/"fault").unlink()
                    released=True
                    record("late_release",dict(elapsed=time.monotonic()-start))
                prompt=b"crearm login:" in b and b"CRE_FINISHED" in b
        if prompt or time.monotonic()-start>200:
            record("window",dict(complete=prompt,cursors=cursors))
            return
        time.sleep(.1)

board="raspi3b"
card=prepare(board)
candidate=Path("candidate-kernel")
check(candidate.is_file(),"candidate built kernel")
shutil.copyfile(candidate,"kernel")
pins=json.loads((OUT/"inputs.json").read_text())
pins["runtime_kernel"]=dict(sha256=digest(Path("kernel").read_bytes()),release=(OUT/"release").read_text().strip(),patch_sha256=digest((OUT/"kernel-candidate.patch").read_bytes()))
(OUT/"inputs.json").write_text(json.dumps(pins,indent=2))
orig=digest(Path("board.dtb").read_bytes())
check(orig=="f8c5188a8e16ed64455491898fc9292f5a95e849e7e9909856c4198ff1b38a01","base")
result={}
for mode in [sys.argv[1]]:
    fault="stuck" if mode in ("timed-stuck","never-stuck","late-ready","late-permanent") else ("silence" if mode in ("return","never","late-transport","timed-early","timed-mid") else mode)
    os.environ.update(CRE_SDIO="1",CRE_FAULT=fault)
    d=OUT/mode
    cmd=args_for(board,"original")
    cmd[0]=str(Path("../bin/fixed",cmd[0]).resolve())
    i=cmd.index("-append")+1
    cmd[i]=cmd[i].replace("ttyAMA1","ttyS0")+" 8250.nr_uarts=1"
    if mode.startswith("late-"):cmd[i]+=" crelate"
    tree=Path(cmd[cmd.index("-dtb")+1]).name
    for event in ("sdhci_response4","sdhci_send_command","sdhci_error","sdhci_set_inserted","sdhci_access","bcm2835_ic_set_gpu_irq"):
        cmd+=["-trace","enable="+event]
    run_capture(cmd,d,lambda record,size:observe(d,record),cpu_inventory=True)
    check(card_hash()==card and digest(Path("board.dtb").read_bytes())==orig,"input drift")
    (d/"after.sha256").write_text(card)
    log=d/"stderr"
    log.write_bytes(b"".join(l for l in log.read_bytes().splitlines(True) if l.startswith(b"sdhci_") or b"GPU irq #62 " in l))
    rows=list(map(json.loads,(d/"qmp.jsonl").read_text().splitlines()))
    b=(d/"uart1").read_bytes()
    checks=re.findall(rb"CRE_TRY (\d+) rc=(-?\d+) ready=(-?\d+) id=([-0-9,]+)",b)
    print(checks)
    print([x for x in b.splitlines() if b"CRE_" in x or b"insmod" in x or b"version" in x][-25:])
    check(not any(r.get("rx",{}).get("event")=="RESET" for r in rows),"reset")
    ids=re.findall(rb"CRE_(?:BOOT|AFTER) ([0-9a-f-]{36})",b)
    check(len(ids)==2 and len(set(ids))==1 and b"crearm login:" in b and b"CRE_FINISHED" in b,"boot")
    check(("CRE_KERNEL "+pins["runtime_kernel"]["release"]).encode() in b,"built kernel runtime identity")
    polls=re.findall(rb"CRE_POLL count=(\d+) exhausted=(\d+) rc=(-?\d+)",b)
    check(len(polls)==len(checks) and all(0<=int(x[0])<=32 for x in polls),"strict readiness-read cap")
    check(all(int(p[2])==int(q[1]) for p,q in zip(polls,checks)),"poll outcome correlation")
    count=len(re.findall(rb"(?m)^sdhci_send_command CMD52 ARG\[",log.read_bytes()))
    print("POLL_CAP_RESULT",json.dumps(dict(mode=mode,readiness_cap=32,attempts=len(checks)-1,polls=[list(map(int,p)) for p in polls],cmd52_total=count,observed_budget=1500)))
    check(0<count<=1500,"observed command-budget gate")
    if mode in ("timed-stuck","never-stuck"):
        check(any(int(p[0])==32 and p[1]==b"1" and int(p[2])<0 for p in polls),"explicit count exhaustion")
    if mode in TIMED:
        releases=[r["timed_release"] for r in rows if "timed_release" in r]
        check(len(releases)==1 and releases[0]["target"]==TIMED[mode] and TIMED[mode]<=releases[0]["elapsed"]<=TIMED[mode]+1.0,"timing window")
        check(3<=len(checks)<=7,"bounded attempts with observed failure")
        for idx,(index,rc,ready,identity) in enumerate(checks):
            check(int(index)==idx,"attempt order")
            if idx not in (0,len(checks)-1):check(int(rc)<0 and ready==b"-1","intermediate failure")
            else:check((rc,ready,identity)==(b"0",b"2",b"254,255,1"),"fresh identity")
        check(b"CRE_BOUND /sys/bus/sdio/drivers/cre_live" in b and re.findall(rb"CRE_FINAL rc=(-?\d+)",b)==[b"0"],"binding/final")
        count=len(re.findall(rb"(?m)^sdhci_send_command CMD52 ARG\[",log.read_bytes()))
        print("TIMED_RESULT",json.dumps(dict(mode=mode,release=releases[0],attempts=len(checks)-1,cmd52_total=count,observed_budget=1500)))
        check(0<count<=1500,"observed command-budget gate")
        continue
    roots=re.findall(rb"CRE_ROOT_(?:BEFORE|AFTER) ([^\r\n]+)",b)
    check(len(roots)==2 and roots[0]==roots[1] and b"ext4" in roots[0],"root witness")
    if mode.startswith("late-"):
        check(b.count(b"CRE_FIRST_UNBOUND")==1 and b.count(b"CRE_REPROBE")==1,"one local reprobe")
        check(len(checks)==(8 if mode=="late-permanent" else 9),"bounded two-probe attempt count")
        for idx,(index,rc,ready,identity) in enumerate(checks):
            check(int(index)==(idx if idx<=6 else idx-7),"probe attempt order")
            if 1<=idx<=6 or (mode=="late-permanent" and idx==7):
                check(int(rc)<0 and ready==b"-1","false success")
                if mode=="late-transport":
                    check(int(rc)!=-62,"transport failure distinct from readiness timeout")
                else:
                    check(int(rc)==-62 and int(polls[idx][0])==32 and polls[idx][1]==b"1","strict count exhaustion")
            else:check((rc,ready,identity)==(b"0",b"2",b"254,255,1"),"fresh identity")
        finals=re.findall(rb"CRE_FINAL rc=(-?\d+)",b)
        check(len(finals)==2 and int(finals[0])<0,"first isolated terminal")
        if mode=="late-permanent":
            check(int(finals[1])<0 and b"CRE_UNBOUND" in b and b"CRE_BOUND " not in b,"persistent isolation")
            check(not any("late_release" in r for r in rows),"unexpected release")
        else:
            check(finals[1]==b"0" and b"CRE_BOUND /sys/bus/sdio/drivers/cre_live" in b,"fresh recovered binding")
            check(len([r for r in rows if "late_release" in r])==1,"one host release")
        print("LOCAL_REPROBE_RESULT",json.dumps(dict(mode=mode,attempts=len(checks),finals=[int(x) for x in finals],cmd52_total=count)))
        continue
    if mode=="normal": check(b"CRE_REPROBE" not in b and b"CRE_FIRST_UNBOUND" not in b,"normal no-op")
    failures={"normal":0,"delay":0,"stuck":3,"return":3,"never":6,"never-stuck":6}[mode]
    check(len(checks)==1+failures+int(mode not in ("never","never-stuck")),"attempt count")
    for n,(index,rc,ready,identity) in enumerate(checks):
        check(int(index)==n,"order")
        if 1<=n<=failures:check(int(rc)<0 and ready==b"-1","false success")
        else:check((rc,ready,identity)==(b"0",b"2",b"254,255,1"),"fresh identity")
    check((b"CRE_UNBOUND" in b) if mode in ("never","never-stuck") else (b"CRE_BOUND /sys/bus/sdio/drivers/cre_live" in b),"binding")
