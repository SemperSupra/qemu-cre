#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Offline candidate handoff tests using the existing real crectl executable."""
import copy, hashlib, json, pathlib, subprocess, sys, tempfile
base=pathlib.Path(sys.argv[1]).resolve()
binary=pathlib.Path(sys.argv[2]).resolve()
def unique(pairs):
    out={}
    for k,v in pairs:
        if k in out: raise ValueError("duplicate key")
        out[k]=v
    return out
def local_pin(raw):
    try:
        m=json.loads(raw,object_pairs_hook=unique)
        return (isinstance(m,dict) and set(m)=={"schema","id","workstream","product","kind","interface","availability","qualification","classification","description","scope","sources","evidence"} and
                m.get("id")=="cre.evidence.stock-virtual-graphics" and
                m.get("availability")=="not-connected" and m.get("qualification")=="candidate" and
                m.get("classification")=="public-synthetic" and
                m.get("sources")==[{"repository":"SemperSupra/qemu-cre","commit":"145b79bccce7eff85dee287c271db1c7ff872103","pull_request":90}] and
                [e["url"] for e in m["evidence"]]==["https://github.com/SemperSupra/qemu-cre/actions/runs/51253067894","https://github.com/SemperSupra/qemu-cre/pull/90"])
    except (ValueError,TypeError,KeyError,AttributeError): return False
raw=base.read_text(); original=json.loads(raw)
cases=[("candidate",raw,True,True)]
def change(name,mutate,cre_expected):
    m=copy.deepcopy(original); mutate(m); cases.append((name,json.dumps(m),cre_expected,False))
change("connected",lambda m:m.update(availability="connected"),False)
change("hardware_qualified",lambda m:m.update(qualification="hardware-qualified"),False)
change("private",lambda m:m.update(classification="private"),False)
change("unknown",lambda m:m.update(effect_authorized=True),False)
change("foreign_pin",lambda m:m["sources"][0].update(commit="a"*40),True)
change("wrong_evidence",lambda m:m["evidence"][0].update(url="https://github.com/SemperSupra/qemu-cre/actions/runs/1"),True)
change("evidence_missing",lambda m:m.update(evidence=[]),True)
cases.append(("duplicate",raw.replace('"availability":','"availability":"connected","availability":',1),True,False))
cases.append(("trailing",raw+"{}",False,False))
rows=[]
with tempfile.TemporaryDirectory() as d:
    p=pathlib.Path(d)/"candidate.json"
    for name,value,expected_cre,expected_pin in cases:
        p.write_text(value)
        result=subprocess.run([str(binary),"validate",str(p)],capture_output=True,text=True,timeout=10)
        state=result.returncode==0
        pin=local_pin(value)
        if state!=expected_cre or pin!=expected_pin:
            raise SystemExit(f"{name}: actual crectl={state}, local pin={pin}")
        rows.append(dict(case=name,crectl=state,pin=pin,connected=False,accepted=state and pin))
print(json.dumps(dict(scope="offline metadata candidate projection only; not live runtime or release admission",source_sha256=hashlib.sha256(raw.encode()).hexdigest(),cases=rows),sort_keys=True))
