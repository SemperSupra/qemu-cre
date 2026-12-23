"""Fixed, local, ordinary application fixtures. No remote execution or input commands."""
import argparse, datetime, hashlib, json, os, platform, shutil, subprocess, sys, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
APP=ROOT/"qualification/notebook-app-fixture/fixture.py"
SELF=Path(__file__).resolve().parent

def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def require(ok,msg):
    if not ok: raise ValueError(msg)

class Batch:
    def __init__(self,out,mode):
        self.out=out;out.mkdir(parents=True,exist_ok=False)
        self.start=time.monotonic()
        self.r={"mode":mode,"started_at":now(),"os":platform.system(),"arch":platform.machine(),
                "python":platform.python_version(),"cases":[]}
    def save(self):
        self.r["elapsed_s"]=round(time.monotonic()-self.start,3)
        p=self.out/"batch.tmp";p.write_text(json.dumps(self.r,indent=2)+"\n");p.replace(self.out/"batch.json")
    def case(self,name,fn):
        case=self.out/name;case.mkdir()
        t=time.monotonic()
        try:
            status=fn(case) or "PASS"
        except (RuntimeError,ValueError,OSError) as exc:
            status="FAIL"
            (case/"failure.txt").write_text(type(exc).__name__+": "+str(exc)+"\n")
        receipt={"name":name,"status":status,"elapsed_s":round(time.monotonic()-t,3),"files":dict((str(p.relative_to(case)),sha(p)) for p in sorted(case.rglob("*")) if p.is_file())}
        self.r["cases"].append(receipt);self.save();print("BATCH_CASE",json.dumps(receipt),flush=True)
        return status
    def run(self,case,label,args,limit,allowed=(0,)):
        p=case/(label+".log")
        try:
            with p.open("wb") as f: r=subprocess.run(args,stdout=f,stderr=subprocess.STDOUT,timeout=limit,check=False)
        except subprocess.TimeoutExpired as e:
            raise RuntimeError(label+" timed out") from e
        if r.returncode not in allowed:raise RuntimeError(label+f" exit {r.returncode}")
        return r.returncode
    def finish(self):
        self.r["completed_at"]=now();self.save()
        return int(any(c["status"]=="FAIL" for c in self.r["cases"]))

def linux(b,group):
    venv=b.out.parent/("venv-"+b.out.name)
    py=venv/"bin/python"
    def setup(c):
        b.run(c,"venv",[sys.executable,"-m","venv",str(venv)],60)
        b.run(c,"pip",[str(py),"-m","pip","install","--only-binary=:all:","playwright==1.66.1"],180)
        b.run(c,"versions",[str(py),"-m","pip","freeze"],30)
        b.run(c,"install-browser",[str(py),"-m","playwright","install","chromium"],300)
    ready=b.case("browser-setup",setup)=="PASS"
    def browser(c,mode):
        if not ready:return "BLOCKED_SETUP"
        cmd=[str(py),str(APP),"browser","--mode",mode,"--out",str(c/"output")]
        if mode=="virtual-headed":cmd=["xvfb-run","-a"]+cmd
        b.run(c,"render",cmd,120)
        b.run(c,"verify",[str(py),"-O",str(APP),"verify","--out",str(c/"output")],30)
    b.case("headless",lambda c:browser(c,"headless"))
    if not group:return
    b.case("virtual-headed",lambda c:browser(c,"virtual-headed"))
    def compute(c):
        out=c/"output"
        b.run(c,"compute",[sys.executable,str(APP),"compute","--backend","python","--out",str(out)],60)
        b.run(c,"verify",[sys.executable,"-O",str(APP),"verify","--out",str(out)],30)
    b.case("cpu",compute)
    def cuda(c):
        out=c/"output"
        rc=b.run(c,"compute",[sys.executable,str(APP),"compute","--backend","cuda","--out",str(out)],60,(0,2))
        cmd=[sys.executable,"-O",str(APP),"verify","--out",str(out)]
        if rc==2:cmd.append("--allow-unavailable")
        b.run(c,"verify",cmd,30)
        return "UNAVAILABLE" if rc==2 else "PASS"
    b.case("cuda-control",cuda)

def mac(b):
    def metal(c):
        exe=c/"metal"
        b.run(c,"compile",["xcrun","swiftc",str(SELF/"metal.swift"),"-framework","Metal","-o",str(exe)],120)
        b.run(c,"render",[str(exe),str(c)],120)
        for name,value in [("fs_red",bytes([255,0,0,255])),("fs_green",bytes([0,255,0,255]))]:
            require((c/(name+".rgba")).read_bytes()==value*256,name+" raw pixel mismatch")
        exe.unlink()
    b.case("native-metal",metal)
    def cpu(c):
        exe=c/"cpu"
        b.run(c,"compile",["cc","-O2","-Wall","-Wextra",str(SELF/"cpu.c"),"-framework","Accelerate","-o",str(exe)],90)
        b.run(c,"compute",[str(exe)],30)
        require("CPU_ORACLE Accelerate_vDSP PASS lanes=16 mismatches=0" in (c/"compute.log").read_text(),"missing vDSP")
        exe.unlink()
    b.case("cpu-vector",cpu)
    def vulkan(c):
        exe=shutil.which("vulkaninfo")
        if not exe:return "UNAVAILABLE"
        b.run(c,"enumerate",[exe,"--summary"],60)
        return "OBSERVED_ONLY"
    b.case("installed-vulkan",vulkan)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--mode",choices=["linux-group","linux-headless-control","mac-intel-group"],required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    b=Batch(a.out,a.mode)
    if a.mode=="mac-intel-group":mac(b)
    else:linux(b,a.mode=="linux-group")
    sys.exit(b.finish())
