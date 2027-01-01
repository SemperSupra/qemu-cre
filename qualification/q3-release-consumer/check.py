#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Exact reviewed declaration pin, tested through the actual existing crectl."""
import ast,copy,hashlib,json,pathlib,subprocess,sys,tempfile
base=pathlib.Path(sys.argv[1]).resolve(); binary=pathlib.Path(sys.argv[2]).resolve(); old=pathlib.Path(sys.argv[3]).resolve()
PIN="c6b474c1b42f6cc50d5681b533777b6b540c100ed6e14bf779e8ab0a9cbfc6fc"
def unique(pairs):
    out={}
    for k,v in pairs:
        if k in out: raise ValueError("duplicate key")
        out[k]=v
    return out
def invalid_constant(v): raise ValueError("nonfinite JSON")
def local_pin(raw):
    try:
        m=json.loads(raw,object_pairs_hook=unique,parse_constant=invalid_constant)
        canonical=json.dumps(m,sort_keys=True,separators=(",",":"),ensure_ascii=True,allow_nan=False).encode()
        return hashlib.sha256(canonical).hexdigest()==PIN
    except (ValueError,TypeError,AttributeError): return False
oldbytes=old.read_bytes()
if hashlib.sha256(oldbytes).hexdigest()!="5cec2dcca8ec7ac05398a527ab713fb8e9a7cf92709cc8c6c0a7d7d54812cc1c":raise SystemExit("wrong old #89 exact source")
tree=ast.parse(oldbytes); selected=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in ("unique","local_pin")]
if len(selected)!=2:raise SystemExit("old function extraction failed")
ns={"json":json};exec(compile(ast.Module(body=selected,type_ignores=[]),str(old),"exec"),ns)
old_pin=ns["local_pin"]
raw=base.read_text(); original=json.loads(raw); cases=[("exact",raw,True),("formatting",json.dumps(original,sort_keys=True,separators=(",",":")),True)]
def change(name,mutate):
    m=copy.deepcopy(original); mutate(m); cases.append((name,json.dumps(m),False))
for field,value in {
    "schema":"cre.capability/v2","id":"cre.evidence.other-graphics","workstream":"CRE-08",
    "product":"monitored-embodiment","kind":"actuator","interface":"cre.other.interface/1",
    "availability":"connected","qualification":"external-synthetic","classification":"private",
    "description":"Unreviewed alternate public candidate description.","scope":"Unreviewed scope claims unrelated target operation."
}.items():change(field,lambda m,k=field,v=value:m.update({k:v}))
change("source_repository",lambda m:m["sources"][0].update(repository="SemperSupra/other"))
change("source_commit",lambda m:m["sources"][0].update(commit="a"*40))
change("source_pr",lambda m:m["sources"][0].update(pull_request=88))
change("source_extra",lambda m:m["sources"][0].update(unknown=True))
change("source_missing",lambda m:m.update(sources=[]))
change("evidence_url0",lambda m:m["evidence"][0].update(url="https://github.com/SemperSupra/qemu-cre/actions/runs/1"))
change("evidence_url1",lambda m:m["evidence"][1].update(url="https://github.com/SemperSupra/qemu-cre/pull/88"))
change("claim0",lambda m:m["evidence"][0].update(claim="Unreviewed alternate evidence claim for this witnessed action."))
change("claim1",lambda m:m["evidence"][1].update(claim="Unreviewed alternate release assertion for the candidate."))
change("evidence_extra",lambda m:m["evidence"][0].update(unknown=True))
change("evidence_missing",lambda m:m.update(evidence=[]))
change("evidence_reordered",lambda m:m["evidence"].reverse())
change("unknown",lambda m:m.update(effect_authorized=True))
cases.append(("duplicate_top",raw.replace('"availability":','"availability":"connected","availability":',1),False))
cases.append(("duplicate_nested",raw.replace('"claim":','"claim":"unreviewed alternate claim","claim":',1),False))
cases.append(("trailing",raw+"{}",False))
cases.append(("nonfinite",raw.replace('"candidate"','NaN',1),False))
rows=[]
with tempfile.TemporaryDirectory() as d:
    p=pathlib.Path(d)/"candidate.json"
    for name,value,expected in cases:
        p.write_text(value)
        result=subprocess.run([str(binary),"validate",str(p)],capture_output=True,text=True,timeout=10)
        state=result.returncode==0
        old_ok=old_pin(value); new_ok=local_pin(value)
        if new_ok!=expected or (state and new_ok)!=expected:
            raise SystemExit(f"{name}: actual crectl={state}, new pin={new_ok}, expected={expected}")
        rows.append(dict(case=name,crectl=state,old_pin=old_ok,new_pin=new_ok,expected=expected,old_accepted=state and old_ok,accepted=state and new_ok,connected=False))
old_false=[x["case"] for x in rows if x["old_accepted"] and not x["expected"]]
required={"workstream","product","kind","interface","description","scope","claim0","claim1"}
if not required.issubset(old_false):raise SystemExit("prior exact-head semantic review not reproduced")
print(json.dumps(dict(scope="offline reviewed declaration binding only; no C1, no release",canonical_sha256=PIN,old_source_sha256=hashlib.sha256(oldbytes).hexdigest(),source_sha256=hashlib.sha256(raw.encode()).hexdigest(),old_false_accepts=old_false,cases=rows),sort_keys=True))
