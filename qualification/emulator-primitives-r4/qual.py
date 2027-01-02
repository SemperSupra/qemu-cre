#!/usr/bin/env python3
"""Original, public synthetic qualification fixture; no target firmware or third-party code."""
import argparse, hashlib, json, os, random, shutil, socket, subprocess, tempfile, time
from pathlib import Path

def require(cond, msg):
    if not cond:
        raise ValueError(msg)

def digest(b):
    return hashlib.sha256(b).hexdigest()

def canonical(o):
    return json.dumps(o, sort_keys=True, separators=(",", ":")).encode()

def case(name, fn, negative=False):
    try:
        detail = fn()
    except ValueError as exc:
        if negative:
            return {"case": name, "expected": "reject", "observed": "reject", "reason": str(exc)}
        raise
    require(not negative, "unexpected acceptance: " + name)
    return {"case": name, "expected": "pass", "observed": "pass", "detail": detail}

def capsule(init, ops):
    data = {"schema": 1, "initial": init.hex(), "operations": ops}
    return {"subject": data, "sha256": digest(canonical(data))}

def replay(doc):
    s = doc["subject"]
    require(doc["sha256"] == digest(canonical(s)), "manifest digest")
    require(s["schema"] == 1, "schema")
    mem = bytearray.fromhex(s["initial"])
    require(len(mem) == 16, "initial size")
    outputs = []
    for i, op in enumerate(s["operations"]):
        require(op["seq"] == i, "sequence")
        at, n = op["offset"], op["size"]
        require(type(at) is int and type(n) is int and 0 <= at and 0 < n <= len(mem)-at, "range")
        if op["op"] == "write":
            data = bytes.fromhex(op["data"])
            require(len(data) == n and digest(data) == op["sha256"], "dependency data")
            mem[at:at+n] = data
        elif op["op"] == "read":
            outputs.append(bytes(mem[at:at+n]).hex())
        else:
            raise ValueError("unknown operation")
    return outputs, bytes(mem)

def write(seq, offset, data):
    return {"seq":seq,"op":"write","offset":offset,"size":len(data),"data":data.hex(),"sha256":digest(data)}

def read(seq, offset, size):
    return {"seq":seq,"op":"read","offset":offset,"size":size}

def causal():
    ops = [write(0,2,b"abcd"), read(1,2,4), write(2,4,b"XY"), read(3,2,4)]
    cap = capsule(bytes(16), ops)
    def check(c):
        out, end = replay(c)
        require(out == ["61626364","61625859"] and end == b"\0\0abXY"+bytes(10), "independent expected output")
        return {"reads":out,"final":end.hex(),"capsule_sha256":c["sha256"]}
    results=[case("causal-overlap-and-read",lambda:check(cap))]
    results.append(case("changed-envelope",lambda:check({"subject":cap["subject"],"sha256":"0"*64}),True))
    results.append(case("dropped-dependency-resealed",lambda:check(capsule(bytes(16),[dict(v,seq=i) for i,v in enumerate(ops[1:])])),True))
    results.append(case("out-of-order-resealed",lambda:check(capsule(bytes(16),[ops[1],ops[0],*ops[2:]])),True))
    results.append(case("out-of-range",lambda:replay(capsule(bytes(16),[write(0,15,b"xx")])),True))
    results.append(case("dependency-digest",lambda:replay(capsule(bytes(16),[dict(ops[0],sha256="0"*64)])),True))
    return results

class TimeModel:
    def __init__(self):
        self.now=0
        self.pending=[]
        self.sequence=0
        self.done=[]
    def add(self, tick, name):
        require(tick>=self.now,"past deadline")
        self.pending.append((tick,self.sequence,name))
        self.sequence+=1
    def advance(self, ticks):
        require(ticks>=0,"negative delta")
        end=self.now+ticks
        while self.pending and min(self.pending)[0]<=end:
            event=min(self.pending)
            self.pending.remove(event)
            self.now=event[0]
            self.done.append(event)
            if event[2]=="rearm":
                self.add(self.now,"child")
        self.now=end
    def save(self):
        return canonical({"now":self.now,"pending":self.pending,"sequence":self.sequence,"done":self.done})
    @classmethod
    def restore(cls, blob):
        s=json.loads(blob)
        m=cls()
        m.now=s["now"];m.sequence=s["sequence"]
        m.pending=[tuple(x) for x in s["pending"]]
        m.done=[tuple(x) for x in s["done"]]
        all_events=m.pending+m.done
        require(all(e[2] in ("a","b","rearm","child","z") for e in all_events),"unknown event")
        require(len({e[1] for e in all_events})==len(all_events) and all(0<=e[1]<m.sequence for e in all_events),"event identity")
        require(all(e[0]>=m.now for e in m.pending),"past pending event")
        return m

def initial():
    m=TimeModel()
    for t,n in [(3,"a"),(3,"b"),(5,"rearm"),(9,"z")]:
        m.add(t,n)
    return m

def timing():
    expected=[(3,0,"a"),(3,1,"b"),(5,2,"rearm"),(5,4,"child"),(9,3,"z")]
    def experiment(parts, snapshot=False, observe=False):
        m=initial()
        for dt in parts:
            m.advance(dt)
            if observe:
                before=m.save()
                # observational view of pending deadlines, not a mutable device read
                tuple(sorted(m.pending))
                require(before==m.save(),"observer mutated state")
            if snapshot:
                m=TimeModel.restore(m.save())
        require(m.now==10 and m.done==expected and not m.pending,"deadline oracle")
        return {"now":m.now,"events":m.done}
    results=[case("single-slice",lambda:experiment([10])),case("partitioned",lambda:experiment([1,2,2,4,1])),
             case("snapshot-observer",lambda:experiment([1,2,2,4,1],True,True))]
    for seed in range(8):
        def randomized(seed=seed):
            rng=random.Random(seed)
            cuts=sorted(rng.sample(range(1,10),4))
            boundaries=[0]+cuts+[10]
            return experiment([b-a for a,b in zip(boundaries,boundaries[1:])],True,True)
        results.append(case("partition-seed-"+str(seed),randomized))
    def unknown():
        s=json.loads(initial().save());s["pending"][0][2]="unregistered"
        return TimeModel.restore(canonical(s))
    results.append(case("unknown-event",unknown,True))
    results.append(case("negative-time",lambda:initial().advance(-1),True))
    return results

def affected(start,end,views):
    require(type(start) is int and type(end) is int and 0<=start<end<=64,"invalid write interval")
    return sorted(name for name,lo,hi in views if start<hi and lo<end)

def ranges():
    views=[("A",0,16),("B",8,24),("C",24,32),("alias",0,16)]
    results=[]
    def compare(lo,hi):
        got=affected(lo,hi,views)
        # independent byte-level oracle; does not use interval comparison
        expected=sorted(name for name,a,b in views if set(range(lo,hi)) & set(range(a,b)))
        require(got==expected,"alias invalidation mismatch")
        return {"write":[lo,hi],"affected":got}
    for lo,hi in [(0,1),(7,8),(8,9),(15,16),(16,24),(23,25),(24,25),(32,64)]:
        results.append(case("range-%d-%d"%(lo,hi),lambda lo=lo,hi=hi:compare(lo,hi)))
    def exhaustive():
        for lo in range(64):
            for hi in range(lo+1,65):
                compare(lo,hi)
        return {"intervals":2080}
    results.append(case("exhaustive-byte-oracle",exhaustive))
    results.append(case("empty",lambda:affected(8,8,views),True))
    results.append(case("overflow",lambda:affected(63,65,views),True))
    return results

class Qemu:
    def __enter__(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=Path(self.tmp.name)
        self.log=open(self.path/"qemu.log","wb")
        qemu=shutil.which("qemu-system-aarch64")
        require(qemu is not None,"missing QEMU")
        self.proc=subprocess.Popen([qemu,"-machine","virt","-cpu","cortex-a57","-m","128M","-S","-nodefaults","-display","none","-serial","none","-monitor","none","-qtest","unix:"+str(self.path/"test")+",server=on,wait=off","-qmp","unix:"+str(self.path/"qmp")+",server=on,wait=off"],stdout=self.log,stderr=self.log)
        try:
            self.sockets=[]
            self.qtest=self.connect("test")
            self.qmp=self.connect("qmp")
            require("QMP" in json.loads(self.qmp.readline()),"QMP greeting")
            self.qmp_call("qmp_capabilities")
            return self
        except BaseException:
            self.__exit__(None,None,None)
            raise
    def connect(self,name):
        deadline=time.monotonic()+10
        while time.monotonic()<deadline:
            s=socket.socket(socket.AF_UNIX)
            s.settimeout(4)
            try:
                s.connect(str(self.path/name)); self.sockets.append(s)
                return s.makefile("rwb",buffering=0)
            except OSError:
                s.close()
                if self.proc.poll() is not None:
                    raise RuntimeError("QEMU exited during connect")
                time.sleep(.05)
        raise TimeoutError(name)
    def qmp_call(self, cmd, args=None):
        self.qmp.write(canonical({"execute":cmd,"arguments":args or {}})+b"\n")
        while True:
            raw=self.qmp.readline()
            if not raw:
                raise RuntimeError("QMP EOF")
            data=json.loads(raw)
            if "error" in data:
                raise RuntimeError(str(data["error"]))
            if "return" in data:
                return data["return"]
    def cmd(self, line):
        self.qtest.write(line.encode()+b"\n")
        result=self.qtest.readline().decode().strip()
        require(result.startswith("OK"),"QTest: "+result)
        return result
    def __exit__(self,*_):
        if hasattr(self,"qmp"):
            try: self.qmp_call("quit")
            except Exception: pass
        for f in (getattr(self,"qmp",None),getattr(self,"qtest",None)):
            if f: f.close()
        for s in getattr(self,"sockets",[]): s.close()
        if self.proc.poll() is None:
            self.proc.terminate()
        try: self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.proc.kill();self.proc.wait(timeout=5)
        self.log.close()
        self.retired=self.proc.poll() is not None
        self.tmp.cleanup()

def native():
    addr=0x40000100
    ops=[(0,0x12),(1,0x34),(0,0x56)]
    def one():
        with Qemu() as q:
            version=q.qmp_call("query-version")
            for offset,val in ops:
                q.cmd("writeb 0x%x 0x%x"%(addr+offset,val))
            got=[int(q.cmd("readb 0x%x"%(addr+i)).split()[1],16) for i in range(2)]
            out=q.path/"mem.bin"
            q.qmp_call("pmemsave",{"val":addr,"size":2,"filename":str(out)})
            data=out.read_bytes()
            require(got==[0x56,0x34] and data==b"\x56\x34","native QMP/QTest oracle")
        require(q.retired,"retirement")
        return {"version":version,"qtest":got,"qmp_bytes":data.hex(),"retired":q.retired}
    # Independent fresh QEMU instances, same bounded public RAM operations
    return [case("fresh-qemu-"+str(i),one) for i in range(2)]

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("cell",choices=["causal","timing","ranges","native"])
    parser.add_argument("--out",required=True)
    arg=parser.parse_args()
    result=globals()[arg.cell]()
    receipt={"schema":1,"cell":arg.cell,"scope":"synthetic-generic-only","cases":result,
             "source_sha256":digest(Path(__file__).read_bytes()),"head":os.environ.get("GITHUB_SHA","local")}
    Path(arg.out).write_text(json.dumps(receipt,sort_keys=True,indent=2)+"\n")
    print(json.dumps(receipt,sort_keys=True))
if __name__=="__main__":
    main()
