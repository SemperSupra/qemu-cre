#!/usr/bin/env python3
"""Separate explicit oracle; verifies exact source and paired model behavior."""
import argparse,hashlib,json,os,re
from pathlib import Path
from version_contract import PIN_VERSIONS,matches_version
p=argparse.ArgumentParser();p.add_argument("stock");p.add_argument("candidate");p.add_argument("--upstream-pin",required=True,choices=PIN_VERSIONS);a=p.parse_args()
def check(c,m):
    if not c:raise SystemExit(m)
def sha(b):return hashlib.sha256(b).hexdigest()
def unique(pairs):
    result={}
    for key,value in pairs:
        check(key not in result,"duplicate receipt field")
        result[key]=value
    return result

def load(path,variant):
    d=json.loads(Path(path).read_bytes(),object_pairs_hook=unique)
    check(d["cell"] in ("timer-pi2","timer-pi3","gpu-backing"),"unknown cell")
    check(type(d["schema"]) is int,"schema type")
    check(d["schema"]==1 and d["scope"]=="public-source-model-only","scope")
    check(d["head"]==os.environ.get("GITHUB_SHA","local") and d["variant"]==variant,"identity")
    check(d["source_sha256"]==sha(Path(__file__).with_name("probe.py").read_bytes()),"source")
    return d["cell"],d["subject"]
def identity(s):
    check(s["retired"] is True and type(s["binary_sha256"]) is str and re.fullmatch("[0-9a-f]{64}",s["binary_sha256"]) and matches_version(a.upstream_pin,s["version"]["qemu"]),"native version/retirement")
def frame(f,expected,label):
    check(all(type(f[k]) is int for k in ("width","height","red","green","blue")),"frame counter type")
    check(f["width"]==16 and f["height"]==16,"frame shape "+label)
    check(f["rgb_hex"]==expected.hex() and f["rgb_sha256"]==sha(expected),"whole frame "+label)
    for name,color in [("red",b"\xff\0\0"),("green",b"\0\xff\0"),("blue",b"\0\0\xff")]:
        check(f[name]==sum(expected[i:i+3]==color for i in range(0,len(expected),3)),label+" pixel count")
cell,s=load(a.stock,"stock");c,t=load(a.candidate,"candidate");check(c==cell,"matched cell")
if cell.startswith("timer"):
    board="raspi2b" if cell.endswith("pi2") else "raspi3b"
    for variant,subject in [("stock",s),("candidate",t)]:
        check(subject["board"]==board,"board")
        check(subject["sham"]["binary_sha256"]==subject["reset"]["binary_sha256"],"mixed timer binaries")
        for mode in ("sham","reset"):
            x=subject[mode];identity(x)
            for field in ("before","first","ack","fresh_before","fresh","fresh_ack","immediate","old","compare"):
                check(type(x[field]) is list and all(type(v) is int for v in x[field]),"timer counter type")
            check(x["reset"] is (mode=="reset") and x["compare"]==[10,20],"reset/compare")
            for key,expected in [("before",[0,0]),("first",[2,2]),("ack",[0,0]),("fresh_before",[0,0]),("fresh",[2,2]),("fresh_ack",[0,0])]:
                check(x[key]==expected,variant+" "+mode+" "+key)
            if mode=="sham":
                check(x["immediate"]==[2,2] and x["old"]==[6,6],"sham timers preserved")
            elif variant=="stock":
                check(x["immediate"]==[0,2] and x["old"]==[4,6],"stock stale epoch reproduction")
            else:
                check(x["immediate"]==[0,0] and x["old"]==[0,0],"candidate cancels old epoch")
    check(s["reset"]["binary_sha256"]!=t["reset"]["binary_sha256"],"distinct binaries")
else:
    red=b"\xff\0\0"*256; blue=b"\0\0\xff"; green=b"\0\xff\0"*256
    labels=["create","attach-full-red","transfer-full-red","scanout","flush-red","detach-red","attach-short-blue","transfer-short-blue","flush-after-short","detach-short","attach-full-green","transfer-full-green","flush-green","transfer-offset-end","flush-after-offset","disable-scanout","detach-green","unref"]
    for variant,subject in [("stock",s),("candidate",t)]:
        identity(subject);check(type(subject["status_reset"]) is int and subject["status_reset"]==0,"transport reset")
        check([r["label"] for r in subject["commands"]]==labels,"command coverage")
        for i,r in enumerate(subject["commands"]):
            check(all(type(r[k]) is int for k in ("response","flags","fence","used_id","used_len","used_index")),"command field type")
            expected=0x1205 if variant=="candidate" and r["label"] in ("transfer-short-blue","transfer-offset-end") else 0x1100
            check(r["response"]==expected,variant+" "+r["label"]+" response")
            check(r["flags"]==1 and r["fence"]==0x1300+i and r["used_id"]==0 and r["used_len"]==24 and r["used_index"]==i+1 and r["cross_equal"] is True,"fence/readback "+r["label"])
        frame(subject["initial"],red,"initial")
        frame(subject["after_short"],blue*16+red[48:] if variant=="stock" else red,variant+" short")
        frame(subject["recovered"],green,"recovery")
        frame(subject["after_offset"],green,"empty suffix")
    check(s["binary_sha256"]!=t["binary_sha256"],"distinct binaries")
print("VALIDATED_MODEL_PAIR",cell,sha(Path(a.stock).read_bytes()),sha(Path(a.candidate).read_bytes()))
