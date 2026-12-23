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
    os.environ["CRE_SDIO"]=str(int(profile=="on"))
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
                exchange(tag+"enable",52,0x80000402,2)
                exchange(tag+"ready",52,3<<9,2)
            route()
            if profile=="on":
                select("first")
                send(52,0x1004<<9)
                check(sample("pending")[1:4]==[1,IRQ,1],"pending success")
            else:
                send(5)
                check(sample("pending")[1:3]==[ERR,IRQ],"pending error")
            put(0x1000000,0)
            qmp("cont")
            for _ in range(100):
                time.sleep(.025)
                check(qmp("query-status")["running"],"stopped")
                if resets and read(0x1000000)==2:break
            check(len(resets)==1 and resets[0]["guest"] and resets[0]["reason"]=="guest-reset" and read(0x1000000)==2,"guest reset")
            check(sample("reset")==[0]*6,"stale")
            enable()
            check(sample("ready")[1:3]==[0,0],"stale IRQ")
            send(0)
            clear()
            send(8,0x155)
            check(sample("fresh")[1:4]==[1,IRQ,0x155],"fresh CMD8")
            clear()
            check(sample("ack")[1:3]==[0,0],"ack")
            route()
            send(52,3<<9)
            check(sample("unselected")[1:3]==[ERR,IRQ],"stale selection")
            clear()
            if profile=="on":
                select("second")
                exchange("abort",52,0x80000c08,0)
                send(52,3<<9)
                check(sample("aborted")[1:3]==[ERR,IRQ],"stale after abort")
                clear()
                select("third")
            else:
                send(5)
                check(sample("absent")[1:3]==[ERR,IRQ],"phantom")
                clear()
            qmp("quit")
            record("exit",proc.wait(timeout=5))
            stream.close()
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()


errors=[]
for board in (("raspi3b",) if lane=="guest" else ("raspi2b","raspi3b")):
    for profile in ("off","on"):
        try:run(board,profile)
        except Exception as exc:
            errors.append((board,profile,repr(exc)))
check(not errors,errors)
