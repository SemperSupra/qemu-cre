#!/usr/bin/env python3
"""Original native QEMU consumer workcell. Public synthetic inputs only."""
import argparse, hashlib, json, os, shutil, socket, struct, subprocess, tempfile, time
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'emulator-primitives-r4'))
from qual import TimeModel, canonical, digest

def need(v, msg):
    if not v: raise RuntimeError(msg)
def sha(b): return hashlib.sha256(b).hexdigest()
class Native:
    def __init__(self, machine, accel, extra=()):
        self.machine=machine; self.accel=accel; self.extra=extra; self.events=[]
    def __enter__(self):
        self.tmp=tempfile.TemporaryDirectory(); self.path=Path(self.tmp.name)
        self.log=open(self.path/"qemu.log","wb"); self.socks=[]; self.files=[]
        binary=os.environ.get("EM_QEMU_BIN") or shutil.which("qemu-system-arm" if self.machine=="raspi2b" else "qemu-system-aarch64")
        need(binary,"QEMU package missing")
        self.binary_sha=sha(Path(binary).read_bytes())
        self.proc=subprocess.Popen([binary,* (["-L",os.environ["EM_QEMU_BIOS"]] if "EM_QEMU_BIOS" in os.environ else []),"-machine",self.machine+",accel="+self.accel,*(["-S"] if self.accel=="tcg" else []),"-nodefaults","-display","none","-monitor","none","-serial","none","-qtest","unix:"+str(self.path/"test")+",server=on,wait=off","-qmp","unix:"+str(self.path/"qmp")+",server=on,wait=off",*self.extra],stdout=self.log,stderr=self.log)
        try:
            self.t=self.connect("test"); self.m=self.connect("qmp")
            need("QMP" in json.loads(self.m.readline()),"QMP greeting")
            self.qmp("qmp_capabilities")
            self.version=self.qmp("query-version")
            return self
        except BaseException:
            self.__exit__(None,None,None); raise
    def connect(self,name):
        deadline=time.monotonic()+12
        while time.monotonic()<deadline:
            s=socket.socket(socket.AF_UNIX); s.settimeout(4)
            try:
                s.connect(str(self.path/name)); self.socks.append(s)
                f=s.makefile("rwb",buffering=0); self.files.append(f); return f
            except OSError:
                s.close()
                if self.proc.poll() is not None: raise RuntimeError("QEMU exit: "+(self.path/"qemu.log").read_text(errors="replace")[-2000:])
                time.sleep(.05)
        raise TimeoutError(name)
    def qmp(self,cmd,args=None):
        self.m.write(json.dumps({"execute":cmd,"arguments":args or {}}).encode()+b"\n")
        while True:
            d=json.loads(self.m.readline())
            if "event" in d: self.events.append(d["event"]); continue
            need("return" in d,"QMP "+str(d)); return d["return"]
    def reset(self):
        self.events.clear(); self.qmp("system_reset")
        deadline=time.monotonic()+4
        while "RESET" not in self.events:
            need(time.monotonic()<deadline,"missing RESET")
            self.qmp("query-status"); time.sleep(.02)
    def cmd(self,cmd):
        self.t.write(cmd.encode()+b"\n")
        while True:
            ln=self.t.readline().decode().strip()
            if ln.startswith("IRQ "): continue
            need(ln.startswith("OK"),cmd+": "+ln); return ln
    def w(self,a,v): self.cmd("writel 0x%x 0x%x"%(a,v))
    def r(self,a): return int(self.cmd("readl 0x%x"%a).split()[1],16)
    def step(self,ns): return int(self.cmd("clock_step %d"%ns).split()[1])
    def put(self,a,b): self.cmd("write 0x%x %d 0x%s"%(a,len(b),b.hex()))
    def get(self,a,n): return bytes.fromhex(self.cmd("read 0x%x %d"%(a,n)).split()[1][2:])
    def dump(self,a,n):
        out=self.path/"dump.bin"; self.qmp("pmemsave",{"val":a,"size":n,"filename":str(out)}); return out.read_bytes()
    def __exit__(self,*_):
        if hasattr(self,"m"):
            try: self.qmp("quit")
            except Exception: pass
        for f in self.files: f.close()
        for s in self.socks: s.close()
        if self.proc.poll() is None: self.proc.terminate()
        try: self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired: self.proc.kill();self.proc.wait(timeout=5)
        self.retired=self.proc.poll() is not None
        self.log.close()
        self.log_tail=(self.path/"qemu.log").read_text(errors="replace")[-1000:]
        self.tmp.cleanup()

def timer(board):
    def run(parts,observe):
        with Native(board,"qtest",["-m","1G"]) as q:
            b=0x3f003000
            start=q.r(b+4); running=q.qmp("query-status")["running"]; q.w(b+0x10,(start+10)&0xffffffff); q.w(b+0x14,(start+20)&0xffffffff); compare_readback=[(q.r(b+0x10)-start)&0xffffffff,(q.r(b+0x14)-start)&0xffffffff]
            rows=[]; elapsed=0; oracle=TimeModel(); oracle.add(10,"a"); oracle.add(20,"b")
            for n in parts:
                q.step(n*1000);elapsed+=n;oracle.advance(n);oracle=TimeModel.restore(oracle.save())
                if observe or elapsed in (9,10,19,20):
                    rows.append([elapsed,(q.r(b+4)-start)&0xffffffff,q.r(b)&6, sum(2 if e[2]=="a" else 4 for e in oracle.done)])
            q.w(b,2); ack1=q.r(b)&6
            q.w(b,4); ack2=q.r(b)&6
            # Arm an event, reset before deadline, then cross old deadline.
            now=q.r(b+4); q.w(b+0x10,(now+10)&0xffffffff); q.step(4000)
            q.reset(); clear=q.r(b)&6
            q.step(12000); after=q.r(b)&6
            result={"samples":rows,"ack":[ack1,ack2],"reset_clear":clear,"post_reset_old_deadline":after,"running":running,"compare_readback":compare_readback,"version":q.version,"binary_sha256":q.binary_sha}
        result["retired"]=q.retired;return result
    return {"board":board,"coarse":run([9,1,9,1],False),"fine":run([3,3,3,1,2,3,4,1],True)}

def gpio(board):
    def run(observe):
        with Native(board,"tcg",["-m","1G"]) as q:
            b=0x3f200000
            # Output pins 0 and 1; input pin 2 is not used as external GPIO witness.
            q.w(b,9); q.w(b+0x1c,3)
            if observe: needless=[q.r(b+0x34) for _ in range(7)]
            first=q.r(b+0x34);q.w(b+0x28,1);second=q.r(b+0x34)
            q.w(b+0x34,0xffffffff); readonly=q.r(b+0x34)
            q.w(b+0x20,1); bank1=q.r(b+0x38)
            q.w(b+0x2c,1); bank1clear=q.r(b+0x38)
            q.reset(); final=[q.r(b),q.r(b+0x34),q.r(b+0x38)]
            result={"fsel":9,"levels":[first,second,readonly,bank1,bank1clear],"reset":final,"version":q.version,"binary_sha256":q.binary_sha}
        result["retired"]=q.retired;return result
    return {"board":board,"quiet":run(False),"observed":run(True)}

def gpu():
    # A real VirtIO-GPU device-model control queue, not a graphics API or fake GPU.
    with Native("virt","tcg",["-cpu","cortex-a57","-m","128M","-global","virtio-mmio.force-legacy=false","-device","virtio-gpu-device"]) as q:
        regs=[a for a in range(0x0a000000,0x0a004000,0x200) if q.r(a)==0x74726976 and q.r(a+8)==16]
        need(len(regs)==1,"one virtio-gpu device"); b=regs[0]
        need(q.r(b+4)==2,"modern virtio")
        def w(o,v): q.w(b+o,v)
        def r(o): return q.r(b+o)
        w(0x70,0);w(0x70,1);w(0x70,3)
        w(0x14,1);need(r(0x10)&1,"VERSION_1 feature")
        w(0x24,0);w(0x20,0);w(0x24,1);w(0x20,1);w(0x70,11);need(r(0x70)&8,"feature accepted")
        desc,avail,used,request,response=[0x40010000+i*0x1000 for i in range(5)]
        w(0x30,0);need(r(0x34)>=8,"queue size");w(0x38,8)
        for off,addr in [(0x80,desc),(0x90,avail),(0xa0,used)]:w(off,addr);w(off+4,0)
        q.put(avail,bytes(64));q.put(used,bytes(80));w(0x44,1);w(0x70,15)
        result=[]
        for i,(op,rid) in enumerate([(0x101,7),(0x101,7),(0x102,8),(0x102,7),(0x102,7),(0x101,7),(0x102,7)]):
            fence=0x1200+i
            payload=struct.pack("<IIQII",op,1,fence,0,0)+ (struct.pack("<IIII",rid,1,16,16) if op==0x101 else struct.pack("<II",rid,0))
            q.put(request,payload);q.put(response,bytes(128))
            q.put(desc,struct.pack("<QIHHQIHH",request,len(payload),1,1,response,128,2,0))
            q.put(avail+4+2*(i%8),struct.pack("<H",0));q.put(avail+2,struct.pack("<H",i+1));w(0x50,0)
            deadline=time.monotonic()+3
            while struct.unpack("<H",q.get(used+2,2))[0]!=i+1:
                need(time.monotonic()<deadline,"GPU used ring timeout")
                time.sleep(.005)
            raw=q.get(response,24); independent=q.dump(response,24)
            rtype,flags,gotfence,ctx,pad=struct.unpack("<IIQII",raw)
            elemid,usedlen=struct.unpack("<II",q.get(used+4+8*(i%8),8))
            result.append({"op":op,"id":rid,"response":rtype,"flags":flags,"fence":gotfence,"used_id":elemid,"used_len":usedlen,"independent_equal":raw==independent,"used_index":i+1})
            w(0x64,1)
        w(0x70,0); status=r(0x70);q.reset()
        out={"queue_results":result,"status_after_reset":status,"version":q.version,"binary_sha256":q.binary_sha,"device_id":16}
    out["retired"]=q.retired;return out

def main():
    p=argparse.ArgumentParser();p.add_argument("cell",choices=["timer-pi2","timer-pi3","gpio-pi2","gpio-pi3","gpu"]);p.add_argument("--out",required=True);a=p.parse_args()
    board="raspi2b" if a.cell.endswith("pi2") else "raspi3b"
    subject=gpu() if a.cell=="gpu" else timer(board) if a.cell.startswith("timer") else gpio(board)
    receipt={"schema":1,"cell":a.cell,"scope":"stock-model-synthetic-only","head":os.environ.get("GITHUB_SHA","local"),"source_sha256":sha(Path(__file__).read_bytes()),"subject":subject,"subject_sha256":digest(canonical(subject))}
    Path(a.out).write_text(json.dumps(receipt,sort_keys=True,indent=2)+"\n")
    print(json.dumps(receipt,sort_keys=True))
if __name__=="__main__":main()
