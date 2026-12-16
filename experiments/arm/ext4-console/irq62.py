# SPDX-License-Identifier: MIT
"""Observe the Pi 3B secondary host on disposable QEMU machines."""
import json
from pathlib import Path
import subprocess
import sys
import time
from boot import OUT, args_for, load_assets, run_capture, digest

mode=sys.argv[1]
events=["sdhci_send_command","sdhci_response4","sdhci_response16","sdhci_error",
        "sdhci_access","sdhci_set_inserted","bcm2835_ic_set_gpu_irq"]
helptext=subprocess.run(["qemu-system-aarch64","-trace","help"],capture_output=True,text=True)
trace=[]
for event in events:
    if event not in (helptext.stdout+helptext.stderr).split():
        raise ValueError(event)
    trace.extend(["-trace","enable="+event])

def controller():
    cmd=["qemu-system-aarch64","-machine","raspi3b","-S","-display","none","-serial","none",
         "-monitor","none","-nic","none","-qtest","stdio"]+trace
    if mode=="route":
        with open("card.raw","xb") as f:
            f.truncate(8<<20)
        cmd+=["-drive","file=card.raw,if=sd,format=raw,snapshot=on"]
    (OUT/"argv.json").write_text(json.dumps(cmd))
    with (OUT/"stderr").open("wb") as err,(OUT/"tape").open("w") as tape:
        proc=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=err,text=True)
        def transact(q):
            proc.stdin.write(q+"\n")
            proc.stdin.flush()
            ans=proc.stdout.readline().strip()
            print(q,ans,file=tape,flush=True)
            if not ans.startswith("OK"):
                raise ValueError(ans)
            return int(ans.split()[1],16) if q.startswith("read") else None
        def put(a,v):
            transact(f"writel {a:#x} {v:#x}")
        def read(a):
            return transact(f"readl {a:#x}")
        try:
            h=0x3f300000
            ic=0x3f00b200
            bit=1<<30
            rows={}
            def sample(label):
                rows[label]=[read(h+0x30),read(ic+8),read(h+0x10)]
                (OUT/"states.json").write_text(json.dumps(rows,indent=2))
            put(ic+0x14,bit)
            put(h+0x2c,5)
            put(h+0x34,0x10001)
            put(h+0x38,0)
            put(h+0x30,0xffffffff)
            sample("idle")
            put(h+0xc,0x05020000)
            sample("cmd5_masked")
            put(h+0x38,0x10000)
            sample("error_only")
            put(ic+0x20,bit)
            sample("ic_mask")
            put(ic+0x14,bit)
            sample("restore")
            put(h+0x30,0xffffffff)
            sample("ack")
            put(h+0x38,1)
            put(h+0xc,0)
            sample("cmd0")
            put(h+0x30,0xffffffff)
            sample("final")
            if mode in ("route","empty"):
                put(h+0x38,0x10001)
                put(h+0x2c,0xfa07)
                put(h+8,0xc00)
                put(h+0xc,0x341a0000)
                sample("prior")
                put(0x3f200010,(4<<24)|(4<<27))
                put(0x3f200014,4*585)
                sample("ejection")
                put(h+0x30,0xffffffff)
                for label in ["gated","rearmed"]:
                    if label=="rearmed":
                        put(h+0x2c,0xfa07)
                    read(h+0x2c)
                    put(h+8,0x80000c08)
                    put(h+0xc,0x341a0000)
                    sample(label)
                    put(h+0x30,0xffffffff)
                    sample(label+"_clear")
                put(0x3f200010,0)
                put(0x3f200014,0)
            if mode=="route":
                put(h+0x38,0x10001)
                for name,setting in [("attached",0),("moved",4),("returned",0)]:
                    put(0x3f200010,(setting<<24)|(setting<<27))
                    put(0x3f200014,setting*585)
                    put(h+0x30,0xffffffff)
                    put(h+0x2c,0xfa07)
                    put(h+8,0)
                    put(h+0xc,0)
                    put(h+0x30,0xffffffff)
                    for op,arg in [(8,0x1aa),(5,0)]:
                        put(h+8,arg)
                        put(h+0xc,((op<<8)|2)<<16)
                        sample(name+str(op))
                        put(h+0x30,0xffffffff)
                        sample(name+str(op)+"_ack")
            print(rows)
        finally:
            proc.terminate()
            proc.wait(timeout=5)

def observe(record,size):
    pos=[0,0]
    start=time.monotonic()
    while time.monotonic()-start<32:
        for i in range(2):
            raw=(OUT/"guest"/f"uart{i}").read_bytes()
            if len(raw)>3000000:
                raise ValueError("UART cap")
            if len(raw)>pos[i]:
                record("uart",dict(channel=i,start=pos[i],end=len(raw),sha256=digest(raw)))
                pos[i]=len(raw)
        time.sleep(.1)
    record("window",dict(complete=True,cursors=pos))

if mode in ("controller","route","empty"):
    controller()
else:
    pins=load_assets("raspi3b")
    (OUT/"assets.json").write_text(json.dumps(pins))
    if mode=="blank":
        with open("card.raw","xb") as f:
            f.truncate(8<<20)
    args=args_for("raspi3b","original" if mode=="blank" else "absent")
    args[args.index("-dtb")+1]="../../board.dtb"
    if mode=="secondary":
        import shutil,difflib
        shutil.copyfile("board.dtb","one.dtb")
        subprocess.run(["fdtput","-t","s","one.dtb","/soc/mmc@7e202000","status","disabled"],check=True)
        a,b=[subprocess.check_output(["dtc","-qqq","-I","dtb","-O","dts","-s",f],text=True).splitlines() for f in ("board.dtb","one.dtb")]
        delta=list(difflib.unified_diff(a,b,lineterm=""))
        if [x[1:].strip() for x in delta[2:] if x.startswith(("+","-"))]!=['status = "okay";','status = "disabled";']:
            raise ValueError(delta[:20])
        (OUT/"change.json").write_text(json.dumps(dict(delta=delta,sha256=digest(Path("one.dtb").read_bytes()))))
        args[args.index("-dtb")+1]="../../one.dtb"
    args[args.index("-append")+1]+=" trace_event=mmc:mmc_request_start,mmc:mmc_request_done tp_printk"
    run_capture(args+trace,OUT/"guest",observe,cpu_inventory=True)
