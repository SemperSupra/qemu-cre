#!/usr/bin/env python3
"""Independent expected-value checker for native R5 observations."""
import hashlib,json,os,sys
from pathlib import Path
def check(x,m):
    if not x: raise SystemExit(m)
p=Path(sys.argv[1]);d=json.loads(p.read_bytes());c=d["cell"];s=d["subject"]
check(d["schema"]==1 and d["scope"]=="stock-model-synthetic-only","receipt scope")
check(d["source_sha256"]==hashlib.sha256(Path(__file__).with_name("native.py").read_bytes()).hexdigest(),"source identity")
check(d["head"]==os.environ.get("GITHUB_SHA","local"),"head")
check(d["subject_sha256"]==hashlib.sha256(json.dumps(s,sort_keys=True,separators=(",",":")).encode()).hexdigest(),"subject digest")
def subject(x):
    check(x["retired"] is True and len(x["binary_sha256"])==64 and x["version"]["qemu"]["major"]>=8,"native identity/retirement")
if c.startswith("timer"):
    check(s["board"]==("raspi2b" if c.endswith("pi2") else "raspi3b"),"board")
    for mode,cuts in [("coarse",[9,10,19,20]),("fine",[3,6,9,10,12,15,19,20])]:
        x=s[mode];subject(x)
        check(x["running"] is True and x["compare_readback"]==[10,20],"QTest runstate/compare registers")
        check(x["samples"]==[[t,t,(0 if t<10 else 2 if t<20 else 6),(0 if t<10 else 2 if t<20 else 6)] for t in cuts],"timer chronology "+mode)
        check(x["ack"]==[4,0] and x["reset_clear"]==0,"timer ack/reset")
        check(x["post_reset_old_deadline"] in (0,2),"unexpected reset epoch observation")
    check(s["coarse"]["post_reset_old_deadline"]==s["fine"]["post_reset_old_deadline"],"epoch rep disagreement")
    print("RESET_EPOCH", "STALE_CALLBACK" if s["coarse"]["post_reset_old_deadline"] else "NO_STALE_CALLBACK")
elif c.startswith("gpio"):
    check(s["board"]==("raspi2b" if c.endswith("pi2") else "raspi3b"),"board")
    for mode in ("quiet","observed"):
        x=s[mode];subject(x);check(x["levels"]==[3,2,2,1,0] and x["reset"]==[0,0,0] and x["fsel"]==9,"GPIO behavior "+mode)
    check(s["quiet"]==s["observed"],"observer interference")
else:
    subject(s);check(s["device_id"]==16 and s["status_after_reset"]==0,"transport reset")
    rows=s["queue_results"];check(len(rows)==7,"command count")
    for i,(r,op,rid,code) in enumerate(zip(rows,[257,257,258,258,258,257,258],[7,7,8,7,7,7,7],[0x1100,0x1203,0x1203,0x1100,0x1203,0x1100,0x1100])):
        check((r["op"],r["id"],r["response"])==(op,rid,code),"resource epoch "+str(i))
        check(r["fence"]==0x1200+i and r["flags"]&1 and r["used_id"]==0 and r["used_len"]==24 and r["used_index"]==i+1 and r["independent_equal"] is True,"fence/receipt "+str(i))
print("VALIDATED",c,hashlib.sha256(p.read_bytes()).hexdigest())
