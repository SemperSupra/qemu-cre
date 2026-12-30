#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Disposable stock graphics + offline registry source-union rehearsal.
No actual branch merge, QEMU/guest runtime, venue, or release authority."""
import argparse,copy,hashlib,json,os,pathlib,re,subprocess,sys,tempfile
from collections import Counter
BASE="ff9e6e451a631acca62b525b8cbdfa4ed885b1d7"
PRODUCER="145b79bccce7eff85dee287c271db1c7ff872103"
CONSUMER="f05f4cf3a459a47f7a58ddb45ad3be40e570c9f6"
LEGACY="fa87f7e11b1cf9eca4f70b47566f4536a91e4c81"
def require(ok,why):
    if not ok:raise ValueError(why)
def sha(b):return hashlib.sha256(b).hexdigest()
def gitblob(b):return hashlib.sha1(("blob "+str(len(b))+"\0").encode()+b).hexdigest()
def read_json(path):
    def unique(pairs):
        d={}
        for k,v in pairs:
            require(k not in d,"duplicate manifest key");d[k]=v
        return d
    return json.loads(path.read_bytes(),object_pairs_hook=unique)
def validate(m):
    require(m["schema"]=="q3-disposable-source-union/v1" and (m["base"],m["producer"],m["consumer"],m["legacy_consumer"])==(BASE,PRODUCER,CONSUMER,LEGACY),"exact source refs")
    rows=m["files"];paths=[x["path"] for x in rows]
    require(len(paths)==len(set(paths))==27,"distinct 27 paths")
    require(Counter(x["head"] for x in rows)=={PRODUCER:23,CONSUMER:4},"fixed source path counts")
    for x in rows:
        path=x["path"];p=pathlib.PurePosixPath(path)
        require(not p.is_absolute() and ".." not in p.parts and "\\" not in path,"local path shape")
        require(path.startswith((".github/workflows/","qualification/open-linux-graphics","qualification/q3-release-consumer/","registry/capabilities/")),"stock/consumer scope")
        require(re.fullmatch(r"[a-f0-9]{40}",x["blob"]) and re.fullmatch(r"[a-f0-9]{64}",x["sha256"]),"hash syntax")
        require(type(x["bytes"]) is int and 0<x["bytes"]<100000,"text size")
        require(x["license_evidence"] in ("MIT_SPDX","MIT_NOTICE","NO_INDIVIDUAL_MARKING_OBSERVED"),"license evidence")
    return rows
def check_bytes(x,b):
    require(len(b)==x["bytes"] and sha(b)==x["sha256"] and gitblob(b)==x["blob"],"source identity "+x["path"])
    mark="MIT_SPDX" if b"SPDX-License-Identifier: MIT" in b else "MIT_NOTICE" if x["path"].endswith("/LICENSE") else "NO_INDIVIDUAL_MARKING_OBSERVED"
    require(mark==x["license_evidence"],"license evidence mismatch")
def selftest(m):
    rows=validate(m);bad=[]
    def reject(name,fn):
        c=copy.deepcopy(m);fn(c)
        try:validate(c)
        except (ValueError,KeyError,TypeError):bad.append(name)
        else:raise ValueError("unexpected accepted mutation: "+name)
    reject("duplicate_path",lambda c:c["files"][-1].update(path=c["files"][0]["path"]))
    reject("wrong_consumer_ref",lambda c:c.update(consumer="0"*40))
    reject("missing_source",lambda c:c["files"].pop())
    reject("out_of_scope_path",lambda c:c["files"][0].update(path="other.txt"))
    reject("invalid_blob",lambda c:c["files"][0].update(blob="invalid"))
    try:check_bytes(rows[0],b"modified source")
    except ValueError:bad.append("modified_source_bytes")
    else:raise ValueError("source mutation accepted")
    return bad
def git(*args):
    return subprocess.run(["git",*args],check=True,capture_output=True,timeout=90).stdout
def execute(args,cwd,env,log,timeout=180):
    p=subprocess.run(args,cwd=cwd,env=env,capture_output=True,timeout=timeout)
    log.write_bytes(p.stdout+p.stderr)
    require(p.returncode==0,"command failed: "+str(args[0])+" "+log.name)
    return p.stdout
# Independent case inventories for the pinned suites. Counts alone miss
# a repeated block, or a negative substituted for another negative.
CASES = {
    "group": """valid_shape null_frames string_frames short_frames boolean_exit
        nonzero_mismatch boolean_mismatch bad_digest wrong_file wrong_pixel_count
        hardware_flag missing_cursor float_bytes float_pixels false_byte_exact
        numeric_byte_exact missing_result child_error""".split(),
    "review": """valid wrong_2d_cell wrong_virgl_cell missing_2d_cell missing_virgl_cell
        wrong_geometry mixed_geometry conflicting_cursor duplicate_exit duplicate_hardware
        boolean_exit negative_mismatch missing_result nonzero_child""".split(),
    "consumer": """exact formatting schema id workstream product kind interface availability
        qualification classification description scope source_repository source_commit
        source_pr source_extra source_missing evidence_url0 evidence_url1 claim0 claim1
        evidence_extra evidence_missing evidence_reordered unknown duplicate_top
        duplicate_nested trailing nonfinite""".split(),
}

def result_counts(doc,kind):
    rows=doc["cases"]
    require(type(rows) is list and kind in CASES, "known suite and array")
    if kind == "consumer":
        require(Counter(x["case"] for x in rows)==Counter(CASES[kind]), "consumer inventory")
        for x in rows:
            expected=x["case"] in ("exact","formatting")
            require(x["accepted"] is expected and x["expected"] is expected, "consumer verdict")
    else:
        require(all(type(x["block"]) is int for x in rows), "integer block")
        required=Counter((b,name) for b in (1,2) for name in CASES[kind])
        require(Counter((x["block"],x["case"]) for x in rows)==required, "producer inventory")
        if kind=="review":
            require(all(x["accepted"] is (x["case"]=="valid") for x in rows), "review verdict")
    if kind=="consumer":
        require(len(rows)==30 and sum(x["accepted"] is True for x in rows)==2 and all(x["accepted"]==x["expected"] and x["connected"] is False for x in rows),"offline consumer result")
        return {"cases":30,"positives":2,"negatives":28,"not_connected":True}
    n=36 if kind=="group" else 28
    require(len(rows)==n and sum(x["result"]=="PASS_SCOPED" for x in rows)==2,"producer shape result")
    require(all(x["result"]=="PASS_SCOPED" if x["case"] in ("valid_shape","valid") else x["result"] in ("FAIL","INCOMPLETE") for x in rows),"producer disposition")
    if kind=="review":require(doc["negative_refusals"]==26 and doc["false_accepts"]==[],"producer subprocess result")
    return {"cases":n,"positives":2,"negatives":n-2}
NOTICE_REF="40931bac327d521fef3617765b65e704d0eec8f0"
NOTICE_PATH="docs/stock-graphics/LICENSE.md"
NOTICE_SHA="b75b9323d51cbeda377da0c233842a73f1de8ae4ae32fc6c41ce8149b18010f9"

def check_notice(rows, data):
    require(sha(data)==NOTICE_SHA, "exact scoped notice")
    recorded=re.findall(r"^(90|92) ([0-9a-f]{64}) (\S+)$",data.decode(),re.M)
    expected=[("90" if x["head"]==PRODUCER else "92",x["sha256"],x["path"])
              for x in rows if x["license_evidence"]=="NO_INDIVIDUAL_MARKING_OBSERVED"]
    require(len(expected)==14 and recorded==expected, "uncovered or additional path")
    return len(expected)

INTEGRATION_BASE="933abd21bd0e686af32e4639321b8d087b0b38f4"

def rehearse(m,out):
    rows=validate(m);controls=selftest(m)
    require(git("merge-base",PRODUCER,CONSUMER).decode().strip()==BASE,"source root mismatch")
    for h in (PRODUCER,CONSUMER):
        require(git("merge-base",BASE,h).decode().strip()==BASE,"base ancestry")
        changes=git("diff","--name-status",BASE,h).decode().splitlines()
        expected={x["path"] for x in rows if x["head"]==h}
        require(len(changes)==len(expected) and all(line.startswith("A\t") for line in changes) and {line[2:] for line in changes}==expected,"add-only source inventory")
    require(git("merge-base",BASE,INTEGRATION_BASE).decode().strip()==BASE,"main ancestry")
    require(git("rev-parse",NOTICE_REF+"^").decode().strip()==INTEGRATION_BASE,"notice parent")
    require(set(git("diff","--name-only",INTEGRATION_BASE,NOTICE_REF).decode().splitlines())==
            {NOTICE_PATH,"docs/stock-graphics/verify_notice.py"},"unexpected notice additions")
    notice=git("show",NOTICE_REF+":"+NOTICE_PATH)
    covered=check_notice(rows,notice)
    for reason,items,data in [("changed_notice",rows,notice+b" "),("changed_scope",rows[1:],notice)]:
        try:check_notice(items,data)
        except ValueError:controls.append(reason)
        else:raise ValueError("unexpected notice acceptance")
    (out/"LICENSE.md").write_bytes(notice)
    mode="optimized" if sys.flags.optimize else "normal"
    with tempfile.TemporaryDirectory(prefix="q3-union-") as tmp:
        tmp=pathlib.Path(tmp);tree=tmp/"tree";tree.mkdir()
        archive=tmp/"base.tar"
        with archive.open("wb") as w:
            subprocess.run(["git","archive",NOTICE_REF],stdout=w,check=True,timeout=90)
        subprocess.run(["tar","-xf",str(archive),"-C",str(tree)],check=True,timeout=90)
        for x in rows:
            require(git("rev-parse",x["head"]+":"+x["path"]).decode().strip()==x["blob"],"Git blob identity")
            b=git("show",x["head"]+":"+x["path"]);check_bytes(x,b)
            target=tree/x["path"];require(not target.exists(),"overlapping base path")
            target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(b)
        for x in sorted(rows,key=lambda y:y["path"]):
            check_bytes(x,(tree/x["path"]).read_bytes())
        scoped=tree/NOTICE_PATH
        require(scoped.is_file() and not scoped.is_symlink(),"missing integrated notice")
        check_notice(rows,scoped.read_bytes())
        root_notices=[n for n in ("LICENSE","LICENSE.md","LICENSE.txt","COPYING","COPYING.LIB","NOTICE") if (tree/n).exists()]
        old=tmp/"old-check.py";old.write_bytes(git("show",LEGACY+":qualification/q3-release-consumer/check.py"))
        require(sha(old.read_bytes())==m["old_check_sha256"],"legacy consumer source")
        env=os.environ.copy();env.update(GOTOOLCHAIN="local",GOPROXY="off",GOSUMDB="off",CGO_ENABLED="0")
        execute(["go","test","-count=1","./..."],tree,env,out/"go-test.txt")
        binary=tmp/"crectl";execute(["go","build","-o",str(binary),"./cmd/crectl"],tree,env,out/"go-build.txt")
        registry=execute([str(binary),"validate","registry/capabilities"],tree,env,out/"registry.txt")
        require(b"syntactically valid: 3" in registry and b"offline metadata only" in registry,"combined offline registry scope")
        pfx=[sys.executable]+(["-O"] if sys.flags.optimize else [])
        base="qualification/open-linux-graphics-baseline/"
        args=[
            ("group",pfx+[base+"test_group.py"]),
            ("review",pfx+[base+"test_review.py",base+"group.py"]),
            ("consumer",pfx+["qualification/q3-release-consumer/check.py","registry/capabilities/stock-virtual-graphics.json",str(binary),str(old)])
        ]
        counts={}
        for name,cmd in args:
            raw=execute(cmd,tree,env,out/(name+".json"))
            counts[name]=result_counts(json.loads(raw),name)
        disposition={"scope":m["scope"],"mode":mode,"base":BASE,"integration_base":INTEGRATION_BASE,"assembled_from":NOTICE_REF,"producer":PRODUCER,"consumer":CONSUMER,"verified_paths":len(rows),"overlap":0,"license_evidence":dict(Counter(x["license_evidence"] for x in rows)),"root_notice_names_observed":root_notices,"source_rights":"MIT_ORIGINAL_CONTRIBUTIONS_ONLY","notice_ref":NOTICE_REF,"notice_sha256":NOTICE_SHA,"scoped_files":covered,"upstream_terms_preserved":True,"go_test":"PASS","go_build":"PASS","registry":"PASS_OFFLINE_ONLY","suites":counts,"negative_controls":controls,"workspace":"NOT_CONNECTED","release_authorized":False,"physical_qualified":False}
        (out/"receipt.json").write_text(json.dumps(disposition,sort_keys=True)+"\n")
        print(json.dumps(disposition,sort_keys=True))
def main():
    parser=argparse.ArgumentParser();parser.add_argument("--selftest-only",action="store_true");parser.add_argument("--out",type=pathlib.Path,default=pathlib.Path("evidence"))
    args=parser.parse_args();m=read_json(pathlib.Path(__file__).with_name("pins.json"))
    if args.selftest_only:
        print(json.dumps({"scope":"local manifest structure and digest mutation controls only","negative_refusals":selftest(m)},sort_keys=True));return
    out=args.out.resolve();out.mkdir(parents=True,exist_ok=True);rehearse(m,out)
if __name__=="__main__":main()
