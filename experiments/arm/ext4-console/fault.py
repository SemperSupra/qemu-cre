# SPDX-License-Identifier: MIT
"""Observe masked and unacknowledged controller transitions on paused Pi boards."""
import json
from pathlib import Path
import socket
import subprocess
import time

import sys,os
lane=sys.argv[1]
OUT=Path("work/evidence")
H,I,G=0x3f300000,0x3f00b200,0x3f200000
IRQ=1<<30
ERR=0x18001

def check(ok,why):
    if not ok: raise ValueError(why)

def run(board,profile):
    os.environ.update(CRE_SDIO="1",CRE_FAULT=profile)
    fault=Path("work/fault")
    fault.unlink(missing_ok=True)
    d=OUT/(board+"-"+profile)
    d.mkdir()
    with Path("work/card.raw").open("wb") as disk:
        disk.truncate(8<<20)
    resets=[]
    cmd=["bin/fixed/qemu-system-aarch64","-machine",board,"-S","-nic","none",
         "-serial","none","-monitor","none","-display","none","-qtest","stdio",
         "-qmp","unix:work/test.sock,server=on,wait=off","-drive","file=work/card.raw,if=sd,id=card,format=raw"]
    if lane=="guest":cmd+=["-kernel","work/watch.bin"]
    for event in ("sdhci_send_command","sdhci_response4","sdhci_set_inserted","sdhci_error","bcm2835_ic_set_gpu_irq"):
        cmd+=["-trace","enable="+event]
    (d/"argv.json").write_text(json.dumps(cmd))
    with socket.socket(socket.AF_UNIX) as q, (d/"events.jsonl").open("w") as log, (d/"stderr").open("wb") as err:
        proc=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=err,text=True)
        def record(key,value):
            print(json.dumps({"ns":time.monotonic_ns(),key:value}),file=log,flush=True)
        def io(op,a,v=None):
            line=f"{op} {a:#x}"+("" if v is None else f" {v:#x}")
            record("send",line)
            print(line,file=proc.stdin,flush=True)
            out=proc.stdout.readline().strip()
            record("recv",out)
            check(out.startswith("OK"),out)
            if v is None:return int(out.split()[1],16)
        def put(a,v):io("writel",a,v)
        def read(a):return io("readl",a)
        def rx():
            msg=json.loads(stream.readline())
            record("rx",msg)
            return msg
        def qmp(op,**args):
            msg=dict(execute=op,id=op,arguments=args)
            record("tx",msg)
            q.sendall(json.dumps(msg).encode()+b"\n")
            reply=None
            event=True
            while reply is None or not event:
                r=rx()
                if "event" in r:
                    if r["event"]=="RESET": resets.append(r["data"])
                else:
                    check(r["id"]==op and "return" in r,r)
                    reply=r["return"]
            return reply
        def sample(label):
            row=[read(a) for a in (H+0x2c,H+0x30,I+8,H+0x10,G+16,G+20)]
            record("sample",[label,row])
            return row
        def enable():
            put(I+0x14,IRQ)
            put(H+0x2c,5)
            put(H+0x34,0x10001)
            put(H+0x38,0x10001)
            clear()
        def clear():put(H+0x30,0xffffffff)
        def send(op,arg=0):
            put(H+8,arg)
            put(H+12,((op<<8)|(2 if op else 0))<<16)
        def route():
            put(G+16,(4<<24)|(4<<27))
            put(G+20,4*585)
        try:
            q.settimeout(8)
            for _ in range(250):
                try:
                    q.connect("work/test.sock")
                    break
                except (ConnectionRefusedError,FileNotFoundError):
                    if proc.poll() is not None:raise RuntimeError("launch")
                    time.sleep(.02)
            stream=q.makefile("rb")
            check("QMP" in rx(),"greeting")
            qmp("qmp_capabilities")
            check(qmp("query-status")["running"] is False,"paused")
            enable()
            send(0)
            clear()
            send(8,0x1aa)
            check(sample("before")[1:4]==[1,IRQ,0x1aa],"initial CMD8")
            clear()
            def exchange(label,op,arg,value):
                send(op,arg)
                row=sample(label)
                check(row[1:4]==[1,IRQ,value],label)
                clear()
                check(read(I+8)==0,"clear")
            def select(tag):
                exchange(tag+"ocr",5,0,0x10ff8000)
                exchange(tag+"power",5,0x300000,0x90ff8000)
                exchange(tag+"rca",3,0,0x12340000)
                exchange(tag+"select",7,0x12340000,0x900)
                exchange(tag+"disabled",52,3<<9,0)
                exchange(tag+"vendor",52,0x1002<<9,254)
            route()
            select("pre")
            exchange("enabled",52,0x80000402,2)
            exchange("known_good",52,3<<9,2)
            exchange("disable",52,0x80000400,0)
            exchange("not_ready",52,3<<9,0)
            if profile!="silence":fault.touch()
            exchange("retry_enable",52,0x80000402,2)
            fault.touch()
            record("fault",profile)
            outcome="budget"
            for i in range(8):
                send(52,3<<9)
                r=sample("poll"+str(i))
                clear()
                check(read(I+8)==0 and read(H+0x30)==0,"ack")
                if r[1:3]==[ERR,IRQ]:continue
                check(r[1:3]==[1,IRQ] and r[3] in (0,2),"poll")
                if r[3]==2:
                    outcome="ready"
                    break
            record("outcome",outcome)
            if profile=="silence":
                for op,arg in [(52,0x80000c08),(5,0)]:
                    send(op,arg)
                    check(sample("held"+str(op))[1:3]==[ERR,IRQ],"false recovery")
                    clear()
            if outcome=="budget":
                put(H+0x2c,0)
                check(sample("quiesced")[:3]==[0,0,0],"quiesce")
                put(H+0x2c,5)
            fault.unlink()
            record("released",True)
            exchange("reset",52,0x80000c08,0)
            send(52,3<<9)
            check(sample("stale")[1:3]==[ERR,IRQ],"stale")
            clear()
            select("post")
            exchange("fresh_enable",52,0x80000402,2)
            exchange("fresh_ready",52,3<<9,2)
            exchange("fresh_id",52,0x1004<<9,1)
            qmp("quit")
            record("exit",proc.wait(timeout=5))
            stream.close()
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()

for mode in (("normal","delay","stuck") if lane=="readiness" else ("silence",)):
    run("raspi3b",mode)
    rows=list(map(json.loads,(OUT/("raspi3b-"+mode)/"events.jsonl").read_text().splitlines()))
    polls=[v[1][1:4] for r in rows if (v:=r.get("sample")) and v[0].startswith("poll")]
    expected={"normal":[2],"delay":[0,0,0,2],"stuck":[0]*8}
    if mode=="silence":check(len(polls)==8 and all(p[:2]==[ERR,IRQ] for p in polls),"silence")
    else:check(polls==[[1,IRQ,v] for v in expected[mode]],mode)
    print(mode,polls)
