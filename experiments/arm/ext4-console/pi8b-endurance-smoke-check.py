#!/usr/bin/env python3
"""Verify guest tool smoke outputs; no extended benchmark acceptance."""
import json,re,sys,pathlib
tool=sys.argv[1]
b=pathlib.Path(sys.argv[2]).read_bytes()
version={"stress-ng":"0.19.02-1","fio":"3.39-1"}[tool]
begin=("CRE_BENCH_BEGIN tool="+tool+" package="+version).encode()
end=("CRE_BENCH_DONE tool="+tool+" rc=0").encode()
def req(ok,s):
    if not ok: raise ValueError(s)
req(b.count(begin)==b.count(end)==1,"tool markers")
s=b[b.index(begin):b.index(end)]
req((version.rsplit("-",1)[0].encode()) in s,"tool runtime version")
req(("CRE_SOAK_BEGIN mode="+tool).encode() in b and b.index(end)<b.index(("CRE_SOAK_BEGIN mode="+tool).encode()),"post-smoke continuity")
result={"tool":tool,"package_version":version,"scope":"SHORT_TOOL_SMOKE_BEFORE_15MIN_PILOT"}
if tool=="fio":
    m=re.findall(rb"CRE_BENCH_JSON_BEGIN\r?\n(.*?)\r?\nCRE_BENCH_JSON_END",s,re.S)
    req(len(m)==1,"fio JSON")
    data=json.loads(m[0]);jobs=data["jobs"]
    req(len(jobs)==1 and jobs[0]["error"]==0 and jobs[0]["write"]["io_bytes"]==4194304 and jobs[0]["read"]["io_bytes"]==4194304,"fio fixed 4MiB verified read/write")
    result["verified_logical_bytes"]=4194304
else:
    req(b"successful run completed" in s,"stress-ng success message")
print(json.dumps(result,sort_keys=True))
