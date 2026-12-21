# SPDX-License-Identifier: MIT
"""Device-only QTest regression over disposable, single-function SDIO fixture.
No guest, production SD card or host block device; no claim of Linux recovery.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

def require(condition,label):
    if not condition:
        raise ValueError(label)

def run(binary, output, mode, pace):
    output.mkdir(parents=True,exist_ok=False)
    with tempfile.TemporaryDirectory() as work:
        work = Path(work)
        with (work/"card.raw").open("wb") as disk:
            disk.truncate(8<<20)
        (work/"fault").touch()
        env = dict(os.environ,CRE_SDIO="1",CRE_FAULT=mode)
        argv = [binary,"-machine","raspi3b","-accel","qtest","-S","-display","none",
                "-serial","none","-monitor","none","-nic","none","-qtest","stdio",
                "-drive","file=card.raw,if=sd,format=raw,snapshot=on"]
        (output/"argv.json").write_text(json.dumps(argv))
        with (output/"stderr").open("w") as err, (output/"qtest.txt").open("w") as tape:
            proc = subprocess.Popen(argv,cwd=work,env=env,stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE,stderr=err,text=True)
            def txn(command):
                proc.stdin.write(command+"\n")
                proc.stdin.flush()
                reply=proc.stdout.readline().strip()
                tape.write(command+" => "+reply+"\n")
                tape.flush()
                require(reply.startswith("OK"),"QTest reply "+repr(reply))
                return reply
            def put(addr,value):
                txn("writel %#x %#x"%(addr,value))
            def read(addr):
                return int(txn("readl %#x"%addr).split()[1],16)
            base=0x3f300000
            counts={"cmd52":0,"acks":0}
            def command(op,arg):
                if op==52: counts["cmd52"]+=1
                put(base+0x30,0xffffffff)
                put(base+8,arg)
                put(base+0xc,((op<<8)|2)<<16)
                status=read(base+0x30)
                require(status&1 and not status&0x8000,"command status %d %#x"%(op,status))
                response=read(base+0x10)
                put(base+0x30,0xffffffff)
                require(not read(base+0x30)&1,"completion still pending")
                counts["acks"]+=1
                return response
            def rw(address,value=None):
                arg=address<<9
                if value is not None:
                    arg|=(1<<31)|value
                return command(52,arg)&255
            def init():
                require(command(5,0)==0x10ff8000,"OCR")
                require(command(5,0xff8000)==0x90ff8000,"OCR ready")
                require(command(3,0)==0x12340000,"RCA")
                require(command(7,0x12340000)==0x900,"selection")
            try:
                put(base+0x2c,0xfa07)
                put(base+0x34,0x10001)
                put(0x3f200010,(4<<24)|(4<<27))
                put(0x3f200014,4*585)
                require(read(base+0x2c)&4,"clock lost on route")
                init()
                require(rw(2)==0,"initial enable")
                rw(2,2)
                series=[]
                elapsed=[]
                previous_clock=None
                for index in range(32):
                    if index and pace:
                        clock=int(txn("clock_step %d"%(pace*1000000)).split()[1],0)
                        if previous_clock is not None:
                            require(clock-previous_clock==pace*1000000,"virtual clock step")
                        previous_clock=clock
                    elapsed.append(index*pace)
                    value=rw(3)
                    series.append(value)
                    if value==2:
                        break
                require(len(series)<=32,"cap exceeded")
                if mode.startswith("time"):
                    expected=next((i+1 for i,t in enumerate(elapsed) if t>=int(mode[4:])),None)
                elif mode.startswith("read"):
                    n=int(mode[4:])
                    expected=n if n<=32 else None
                else:
                    expected=None
                require(series==([0]*(expected-1)+[2] if expected else [0]*32),"readiness oracle")
                # Local fixture reset, not controller/guest reset.
                rw(6,8)
                init()
                require(rw(2)==0 and rw(3)==0,"stale readiness after local reset")
                if (work/"fault").exists():
                    (work/"fault").unlink()
                rw(2,2)
                require(rw(3)==2,"fresh enable not ready")
                require(counts["cmd52"]<=1500,"total CMD52")
                result={"scope":"QTest device-only","mode":mode,"pace_ms":pace,"series":series,
                        "elapsed_ms":elapsed, "cmd52":counts["cmd52"],"completion_acks":counts["acks"],
                        "local_reset_fresh_enable":True}
                (output/"result.json").write_text(json.dumps(result,sort_keys=True))
                print(json.dumps(result,sort_keys=True))
            finally:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)

if __name__ == "__main__":
    binary=str(Path(sys.argv[1]).resolve())
    for mode in ("read31","read32","read33","time30","time31","time32","stuck"):
        for pace in (0,1,2):
            run(binary,Path(sys.argv[2])/f"{mode}-pace{pace}",mode,pace)
