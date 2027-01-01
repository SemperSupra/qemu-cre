#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Independent review via real isolated child processes and synthetic receipts only."""
import hashlib,json,os,pathlib,subprocess,sys,tempfile
SOURCE=pathlib.Path(sys.argv[1]).resolve()
CASES=("valid","wrong_2d_cell","wrong_virgl_cell","missing_2d_cell","missing_virgl_cell",
       "wrong_geometry","mixed_geometry","conflicting_cursor","duplicate_exit","duplicate_hardware",
       "boolean_exit","negative_mismatch","missing_result","nonzero_child")
STUB='''import json,os,pathlib,sys
case=os.environ["REVIEW_CASE"]; two=sys.argv[1]=="no-cursor"
r={"cell":"no-cursor" if two else "virgl","result":"PASS","guest_fixture_exit":0,"hardware_qualified":False}
if two:
    r.update(guest_cmdline="quiet vt.global_cursor_default=0",frames=[
        dict(file=f"screen-{i}.ppm",width=1280,height=800,checked_pixels=1024000,
             mismatch_pixels=0,mismatch_bbox=None,sha256="a"*64) for i in range(4)])
    if case=="wrong_2d_cell":r["cell"]="virgl"
    if case=="missing_2d_cell":r.pop("cell")
    if case=="wrong_geometry":
        for f in r["frames"]:f.update(width=64,height=64,checked_pixels=4096)
    if case=="mixed_geometry":r["frames"][1].update(width=64,height=64,checked_pixels=4096)
    if case=="conflicting_cursor":r["guest_cmdline"]="quiet vt.global_cursor_default=0 vt.global_cursor_default=1"
    if case=="boolean_exit":r["guest_fixture_exit"]=False
    if case=="negative_mismatch":r["frames"][0]["mismatch_pixels"]=1
else:
    r.update(actual_bytes=1024,expected_pixels=256,byte_exact=True)
    if case=="wrong_virgl_cell":r["cell"]="no-cursor"
    if case=="missing_virgl_cell":r.pop("cell")
if not (two and case=="missing_result"):
    s=json.dumps(r)
    if two and case=="duplicate_exit": s='{"guest_fixture_exit":1,'+s[1:]
    if two and case=="duplicate_hardware": s='{"hardware_qualified":true,'+s[1:]
    pathlib.Path("evidence/result.json").write_text(s)
sys.exit(1 if two and case=="nonzero_child" else 0)
'''
PREP='#!/bin/sh\nset -eu\nprintf "%s" "synthetic kernel" > kernel\nprintf "%s" "synthetic initramfs" > guest.cpio.gz\n'
def run(block,case):
    with tempfile.TemporaryDirectory(prefix="q3-review-shape-") as tmp:
        root=pathlib.Path(tmp)
        (root/"evidence").mkdir(); (root/"bin").mkdir()
        q=root/"bin/qemu-system-x86_64";q.write_text("#!/bin/sh\nexit 99\n");q.chmod(0o700)
        for p in ("qualification/open-linux-graphics","qualification/open-linux-graphics-whole-frame","qualification/open-linux-graphics-quadrants"):(root/p).mkdir(parents=True)
        (root/"qualification/open-linux-graphics/prepare.sh").write_text(PREP)
        for p in ("qualification/open-linux-graphics-whole-frame/run.py","qualification/open-linux-graphics-quadrants/run.py"):(root/p).write_text(STUB)
        env=os.environ.copy();env["PATH"]=str(root/"bin")+os.pathsep+env["PATH"];env["REVIEW_CASE"]=case
        args=[sys.executable]+(["-O"] if sys.flags.optimize else [])+[str(SOURCE),str(block)]
        proc=subprocess.run(args,cwd=root,env=env,capture_output=True,timeout=30)
        r=json.loads((root/"evidence/group.json").read_text())
        return {"block":block,"case":case,"result":r["result"],"exit":proc.returncode,"accepted":r["result"]=="PASS_SCOPED" and proc.returncode==0,
                "complete":[[x.get("cell"),x.get("complete")] for x in r["runs"]],"reason":r.get("reason")}
rows=[run(block,case) for block in (1,2) for case in CASES]
out={"scope":"actual local child-process doubles, no QEMU or native graphics; only receipt shape/identity", "source_sha256":hashlib.sha256(SOURCE.read_bytes()).hexdigest(),"cases":rows,
     "positives":[r for r in rows if r["case"]=="valid"],"false_accepts":[r for r in rows if r["case"]!="valid" and r["accepted"]],
     "negative_refusals":sum(r["case"]!="valid" and not r["accepted"] for r in rows)}
print(json.dumps(out,sort_keys=True))
if len(out["positives"])!=2 or not all(r["accepted"] for r in out["positives"]) or out["false_accepts"] or out["negative_refusals"]!=26:
    raise SystemExit("real subprocess receipt contract failed")
