#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Grouped stock guest functional replication; each block owns one build."""
import hashlib,json,os,pathlib,shutil,subprocess,sys,tempfile
base=pathlib.Path.cwd().resolve()
evidence=base/"evidence"
runner=base/"qualification/open-linux-graphics-whole-frame/run.py"
block=int(sys.argv[1])
if block not in (1,2,3,4):raise SystemExit("invalid fixed block")
order=["baseline","no-cursor"] if block in (1,4) else ["no-cursor","baseline"]
report={"block":block,"order":order,"result":"INCOMPLETE","runs":[],"hardware_qualified":False}
def require(val,msg):
    if not val:raise ValueError(msg)
def sha(path):
    h=hashlib.sha256()
    with open(path,"rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
    return h.hexdigest()
def identity():
    q=shutil.which("qemu-system-x86_64")
    require(q is not None,"QEMU binary absent")
    return {"qemu":sha(pathlib.Path(q).resolve()),"kernel":sha(base/"kernel"),"initramfs":sha(base/"guest.cpio.gz")}
def read_small(path):
    try:return pathlib.Path(path).read_text().strip()[:4096]
    except OSError:return None
def census():
    cpu=read_small("/proc/cpuinfo") or ""
    first=cpu.split("\n\n")[0]
    return {"uname":list(os.uname()),"cpu_first":first,"logical_cpu_count":os.cpu_count(),
            "affinity":sorted(os.sched_getaffinity(0)) if hasattr(os,"sched_getaffinity") else None,
            "cpu_max":read_small("/sys/fs/cgroup/cpu.max"),"memory_max":read_small("/sys/fs/cgroup/memory.max"),
            "host_render_nodes":len(list(pathlib.Path("/dev/dri").glob("renderD*"))),
            "scope":"runner-visible only; not physical host identification"}
def main():
    report["census"]=census()
    report["identity_before"]=identity()
    for cell in order:
        dest=evidence/cell;dest.mkdir()
        one={"cell":cell,"before":identity()};report["runs"].append(one)
        require(one["before"]==report["identity_before"],"identity changed before boot")
        with tempfile.TemporaryDirectory(prefix="ordinary-guest-") as tmp:
            t=pathlib.Path(tmp)
            for name in ("kernel","guest.cpio.gz"): (t/name).symlink_to(base/name)
            (t/"evidence").symlink_to(dest,target_is_directory=True)
            with (dest/"wrapper.txt").open("wb") as w:
                proc=subprocess.run([sys.executable,str(runner),cell],cwd=t,stdout=w,stderr=subprocess.STDOUT,timeout=240)
            one["exit"]=proc.returncode
        one["after"]=identity()
        require(one["after"]==report["identity_before"],"identity changed after boot")
        r=json.loads((dest/"result.json").read_text())
        require(r["cell"]==cell and r["hardware_qualified"] is False and r.get("guest_fixture_exit")==0,"guest missing/failed")
        require(len(r.get("frames",[]))==4,"incomplete capture")
        require(("vt.global_cursor_default=0" in r["guest_cmdline"].split())==(cell=="no-cursor"),"wrong condition")
        verdict="PASS" if all(x["mismatch_pixels"]==0 for x in r["frames"]) else "FAIL"
        require(r["result"]==verdict and proc.returncode==(0 if verdict=="PASS" else 1),"inconsistent verdict")
        one.update({"complete":True,"frame_result":verdict,"mismatches":[x["mismatch_pixels"] for x in r["frames"]]})
    report["identity_after"]=identity()
    require(report["identity_after"]==report["identity_before"],"identity changed at completion")
    report["result"]="PASS_SCOPED" if next(x for x in report["runs"] if x["cell"]=="no-cursor")["frame_result"]=="PASS" else "FAIL"
if __name__=="__main__":
    try:main()
    except Exception as e:report["reason"]=str(e)
    finally:(evidence/"group.json").write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
    sys.exit(0 if report["result"]=="PASS_SCOPED" else 1)
