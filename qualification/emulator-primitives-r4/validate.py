#!/usr/bin/env python3
"""Independent receipt oracle: explicit expected case names and semantic results."""
import json,sys,hashlib,os
from pathlib import Path
def check(c,m):
    if not c: raise SystemExit(m)
p=Path(sys.argv[1]); d=json.loads(p.read_bytes()); cell=d["cell"]
source=Path(__file__).with_name("qual.py")
check(d["schema"]==1 and d["scope"]=="synthetic-generic-only","scope")
check(d["source_sha256"]==hashlib.sha256(source.read_bytes()).hexdigest(),"source identity")
check(d["head"]==os.environ.get("GITHUB_SHA","local"),"head identity")
rows=d["cases"]; cases={r["case"]:r for r in rows};check(len(rows)==len(cases),"duplicate")
expected={
"causal": {"causal-overlap-and-read":"pass","changed-envelope":"reject","dropped-dependency-resealed":"reject","out-of-order-resealed":"reject","out-of-range":"reject","dependency-digest":"reject"},
"timing": {**{k:"pass" for k in ["single-slice","partitioned","snapshot-observer"]+[f"partition-seed-{i}" for i in range(8)]},"unknown-event":"reject","negative-time":"reject"},
"ranges": {**{f"range-{a}-{b}":"pass" for a,b in [(0,1),(7,8),(8,9),(15,16),(16,24),(23,25),(24,25),(32,64)]},"exhaustive-byte-oracle":"pass","empty":"reject","overflow":"reject"},
"native":{"fresh-qemu-0":"pass","fresh-qemu-1":"pass"}}[cell]
check(set(cases)==set(expected),"coverage")
for k,v in expected.items(): check(cases[k]["expected"]==cases[k]["observed"]==v,"disposition "+k)
if cell=="causal":
    check(cases["causal-overlap-and-read"]["detail"]["reads"]==["61626364","61625859"],"reads")
    reasons={"changed-envelope":"manifest digest","dropped-dependency-resealed":"independent expected output","out-of-order-resealed":"sequence","out-of-range":"range","dependency-digest":"dependency data"}
    for k,v in reasons.items(): check(cases[k]["reason"]==v,"wrong rejection "+k)
elif cell=="timing":
    events=[[3,0,"a"],[3,1,"b"],[5,2,"rearm"],[5,4,"child"],[9,3,"z"]]
    for k,v in expected.items():
        if v=="pass": check(cases[k]["detail"]=={"now":10,"events":events},"event chronology "+k)
    check(cases["unknown-event"]["reason"]=="unknown event","unknown rejection")
    check(cases["negative-time"]["reason"]=="negative delta","time rejection")
elif cell=="ranges":
    oracle=[["A","alias"],["A","alias"],["A","B","alias"],["A","B","alias"],["B"],["B","C"],["C"],[]]
    names=[f"range-{a}-{b}" for a,b in [(0,1),(7,8),(8,9),(15,16),(16,24),(23,25),(24,25),(32,64)]]
    for k,v in zip(names,oracle): check(cases[k]["detail"]["affected"]==v,"alias set "+k)
    check(cases["exhaustive-byte-oracle"]["detail"]["intervals"]==2080,"interval census")
else:
    for r in rows: check(r["detail"]["qtest"]==[86,52] and r["detail"]["qmp_bytes"]=="5634" and r["detail"]["retired"] is True,"native result")
print("VALIDATED",cell,len(rows),hashlib.sha256(p.read_bytes()).hexdigest())
