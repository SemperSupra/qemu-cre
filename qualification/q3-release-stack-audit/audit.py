#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Read-only exact Git ancestry and source-blob audit of the stock graphics stack."""
import copy,json,pathlib,subprocess,sys
p=json.loads(pathlib.Path(__file__).with_name("pins.json").read_text())
def git(*args):
    r=subprocess.run(["git",*args],capture_output=True,text=True,timeout=60)
    if r.returncode:raise ValueError("git "+args[0]+": "+r.stderr.strip())
    return r.stdout.strip()
def require(ok,why):
    if not ok:raise ValueError(why)
def check(packet):
    by={x["pr"]:x for x in packet["stack"]}; rows=[]
    for x in packet["stack"]:
        require(git("rev-parse",x["head"]+"^{commit}")==x["head"],"head identity")
        require(git("merge-base",x["base"],x["head"])==x["base"],"parent ancestry")
        changed=git("diff","--name-only",x["base"],x["head"]).splitlines()
        require(sorted(changed)==sorted(x["paths"]),"path set mismatch")
        rows.append(dict(pr=x["pr"],changed_paths=len(changed),head=x["head"],base=x["base"]))
    chain=[38,57,59,76,79,85,90]
    require(all(by[a]["head"]==by[b]["base"] for a,b in zip(chain,chain[1:])),"chain")
    require(git("merge-base",by[88]["head"],by[90]["head"])==by[85]["head"],"sibling base")
    require(by[89]["base"]==by[38]["base"],"consumer root")
    require(git("merge-base",by[89]["head"],by[90]["head"])==by[89]["base"],"consumer disjoint")
    blobs=[]
    for x in packet["same_blobs"]:
        for n in (88,90):require(git("rev-parse",by[n]["head"]+":"+x["path"])==x["sha"],"blob identity")
        blobs.append(x)
    sibling_diff=git("diff","--name-only",by[88]["head"],by[90]["head"]).splitlines()
    require(bool(sibling_diff),"sibling distinction")
    return dict(rows=rows,identical_sibling_source_blobs=blobs,sibling_diff=sibling_diff)
observed=check(p); negatives=[]
for name,mutate in [
    ("wrong_parent",lambda d:d["stack"][0].update(base=d["stack"][-1]["head"])),
    ("wrong_path",lambda d:d["stack"][0]["paths"].append("nonexistent.txt")),
    ("incorrect_blob",lambda d:d["same_blobs"][0].update(sha="0"*40)),
    ("wrong_sibling",lambda d:next(x for x in d["stack"] if x["pr"]==88).update(head=next(x for x in d["stack"] if x["pr"]==90)["head"]))
]:
    bad=copy.deepcopy(p);mutate(bad)
    try:check(bad)
    except ValueError:negatives.append(name)
    else:raise SystemExit(f"negative accepted: {name}")
print(json.dumps(dict(scope=p["scope"],result=observed,negative_refusals=negatives,release_authorized=False),sort_keys=True))
