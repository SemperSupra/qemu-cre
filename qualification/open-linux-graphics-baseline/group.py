#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""One bounded stock-only virtual graphics baseline, two distinct positive lanes."""
import hashlib,json,os,pathlib,shutil,subprocess,sys,tempfile
base=pathlib.Path.cwd().resolve()
evidence=base/"evidence"
block=int(sys.argv[1])
if block not in (1,2):raise SystemExit("invalid fixed block")
order=["2d","virgl"] if block==1 else ["virgl","2d"]
report={"block":block,"order":order,"result":"INCOMPLETE","runs":[],"hardware_qualified":False}
def require(val,msg):
    if not val:raise ValueError(msg)
def unique_object(pairs):
    obj={}
    for key,value in pairs:
        require(key not in obj,"duplicate receipt key: "+key)
        obj[key]=value
    return obj
def sha(path):
    h=hashlib.sha256()
    with open(path,"rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
    return h.hexdigest()
def qemu_sha():
    q=shutil.which("qemu-system-x86_64");require(q is not None,"QEMU binary absent")
    return sha(pathlib.Path(q).resolve())
def small(path):
    try:return pathlib.Path(path).read_text().strip()[:4096]
    except OSError:return None
def census():
    return {"uname":list(os.uname()),"cpu_first":(small("/proc/cpuinfo") or "").split("\n\n")[0],"logical_cpu_count":os.cpu_count(),
            "affinity":sorted(os.sched_getaffinity(0)) if hasattr(os,"sched_getaffinity") else None,
            "cpu_max":small("/sys/fs/cgroup/cpu.max"),"memory_max":small("/sys/fs/cgroup/memory.max"),
            "host_render_nodes":len(list(pathlib.Path("/dev/dri").glob("renderD*"))),
            "scope":"runner-visible only; not physical host identification"}
def identity(path):
    return {"qemu":qemu_sha(),"kernel":sha(path/"kernel"),"initramfs":sha(path/"guest.cpio.gz")}
def main():
    report["census"]=census();report["qemu_before"]=qemu_sha()
    for cell in order:
        dest=evidence/cell;dest.mkdir()
        one={"cell":cell,"complete":False};report["runs"].append(one)
        # Each lane owns its own disposable build; shared package set and QEMU binary.
        with tempfile.TemporaryDirectory(prefix="ordinary-baseline-") as tmp:
            t=pathlib.Path(tmp)
            (t/"qualification").symlink_to(base/"qualification",target_is_directory=True)
            (t/"evidence").symlink_to(dest,target_is_directory=True)
            with (dest/"prepare.txt").open("wb") as w:
                proc=subprocess.run(["bash","qualification/open-linux-graphics/prepare.sh",cell],cwd=t,stdout=w,stderr=subprocess.STDOUT,timeout=240)
            one["prepare_exit"]=proc.returncode
            if proc.returncode!=0:continue
            one["before"]=identity(t)
            require(one["before"]["qemu"]==report["qemu_before"],"QEMU binary changed")
            runner=base/("qualification/open-linux-graphics-whole-frame/run.py" if cell=="2d" else "qualification/open-linux-graphics-quadrants/run.py")
            arg="no-cursor" if cell=="2d" else "virgl"
            with (dest/"wrapper.txt").open("wb") as w:
                proc=subprocess.run([sys.executable,str(runner),arg],cwd=t,stdout=w,stderr=subprocess.STDOUT,timeout=240)
            one["exit"]=proc.returncode;one["after"]=identity(t)
            require(one["before"]==one["after"],"lane build identity changed")
            result=dest/"result.json"
            if not result.exists():continue
            r=json.loads(result.read_text(),object_pairs_hook=unique_object)
            require(isinstance(r,dict) and r.get("cell")==arg,"wrong or missing child receipt cell")
            one["result"]=r.get("result")
            one["complete"]=type(r.get("guest_fixture_exit")) is int and r["guest_fixture_exit"]==0 and r.get("hardware_qualified") is False
            if cell=="2d":
                frames=r.get("frames")
                valid=isinstance(frames,list) and len(frames)==4
                if valid:
                    valid=all(isinstance(f,dict) and f.get("file")==f"screen-{i}.ppm"
                              and type(f.get("width")) is int and type(f.get("height")) is int
                              and f["width"]==1280 and f["height"]==800
                              and type(f.get("checked_pixels")) is int and f["checked_pixels"]==f["width"]*f["height"]
                              and type(f.get("mismatch_pixels")) is int and f["mismatch_pixels"]==0
                              and "mismatch_bbox" in f and f["mismatch_bbox"] is None
                              and isinstance(f.get("sha256"),str) and len(f["sha256"])==64
                              and all(c in "0123456789abcdef" for c in f["sha256"])
                              for i,f in enumerate(frames))
                cmd=r.get("guest_cmdline")
                one["complete"]=one["complete"] and valid and isinstance(cmd,str) and [token for token in cmd.split() if token.startswith("vt.global_cursor_default=")]==["vt.global_cursor_default=0"]
            else:one["complete"]=one["complete"] and type(r.get("actual_bytes")) is int and r["actual_bytes"]==1024 and type(r.get("expected_pixels")) is int and r["expected_pixels"]==256 and r.get("byte_exact") is True
    report["qemu_after"]=qemu_sha()
    require(report["qemu_before"]==report["qemu_after"],"QEMU binary changed")
    if len(report["runs"])==2 and all(r["complete"] and r.get("exit")==0 and r.get("result")=="PASS" for r in report["runs"]):
        report["result"]="PASS_SCOPED"
    elif len(report["runs"])==2:report["result"]="FAIL"
if __name__=="__main__":
    try:main()
    except Exception as e:report["reason"]=str(e)
    finally:(evidence/"group.json").write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
    sys.exit(0 if report["result"]=="PASS_SCOPED" else 1)
