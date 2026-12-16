# SPDX-License-Identifier: MIT
"""Observe masked and unacknowledged controller transitions on paused Pi boards."""
import json
from pathlib import Path
import socket
import subprocess
import time

import sys
lane="pi4"
OUT=Path("work/evidence")
H,I,G=0xfe300000,0xfe340000,0xfe200000
IRQ=1<<30
ERR=0x18001

def check(ok,why):
    if not ok: raise ValueError(why)

def run(board,profile):
    d=OUT/(board+"-"+profile)
    d.mkdir()
    with Path("work/card.raw").open("wb") as disk:
        disk.truncate(8<<20)
    resets=[]
    cmd=["bin/"+profile+"/qemu-system-aarch64","-machine",board,"-S","-nic","none",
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
            row=[read(a) for a in (H+0x2c,H+0x30,I+0x2c,H+0x10,G+16,G+20)]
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
            put(H+0x2c,5)
            put(I+0x2c,5)
            sample("initial")
            route()
            sample("moved")
            put(G+16,0)
            put(G+20,0)
            sample("back")
            qmp("system_reset")
            time.sleep(.1)
            qmp("query-status")
            check(len(resets)==1,"reset")
            sample("reset")
            qmp("quit")
            record("exit",proc.wait(timeout=5))
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()

results=[]
for profile in ("control","fixed"):
    run("raspi4b",profile)
    rows=[json.loads(x) for x in (OUT/("raspi4b-"+profile)/"events.jsonl").read_text().splitlines()]
    samples=dict(r["sample"] for r in rows if "sample" in r)
    print(samples)
    results.append(samples)
check(results[0]==results[1],"regression")
check(samples["initial"][:3]==[7,0,7] and samples["moved"][0]==3 and samples["moved"][2]==7 and samples["reset"]==[0]*6,"clocks")
