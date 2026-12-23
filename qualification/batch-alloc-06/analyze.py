"""Independent original archive replay and pre-registered block-level estimates."""
import sys, argparse, hashlib, io, json, math, random, re, statistics, zipfile
from pathlib import Path
C={2:[(s,d,0,1) for s in (64,128,256) for d in (1,4,8)],3:[(s,d,0,1) for s in (64,256) for d in (1,8)],4:[(128,1,a,c) for a in (1,32) for c in (1,8)],5:[(s,d,0,1) for s in (64,256) for d in (1,8)]}
def require(ok,msg):
    if not ok: raise ValueError(msg)
def verify(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names=z.namelist();require(len(names)==len(set(names)) and z.testzip() is None,"archive CRC/members")
        batch=json.loads(z.read("batch.json"));design=json.loads(z.read("design.json"))
        block=design["block"];suite=design["suite"];stratum=design["stratum"]
        require(type(block)==int and 1<=block<=8,"block")
        require((suite,stratum) in (("surface","x86"),("replicate","x86"),("replicate","arm")),"suite")
        require(batch["os"]=="Linux" and batch["arch"]==("aarch64" if stratum=="arm" else "x86_64"),"arch")
        seed=2026122300+block;lanes=[2,3,4] if suite=="surface" else [5]
        random.Random(seed).shuffle(lanes);require(lanes==design["lane_order"] and seed==design["seed"],"lane randomization")
        actual=[(v["name"],v["status"]) for v in batch["cases"]]
        require(actual==[("census-setup","PASS"),("enumeration","OBSERVED_ONLY"),("build","PASS")]+[("doe-"+str(n),"PASS") for n in lanes],"lane stage status")
        covered={"batch.json","design.json"}
        for case in batch["cases"]:
            for name,digest in case["files"].items():
                n=case["name"]+"/"+name;covered.add(n)
                require(hashlib.sha256(z.read(n)).hexdigest()==digest,"member digest "+n)
        require(set(names)==covered,"manifest coverage")
        require("deviceType         = PHYSICAL_DEVICE_TYPE_CPU" in z.read("enumeration/enumerate.log").decode(),"CPU device")
        out={"block":block,"suite":suite,"stratum":stratum,"run":design["run_id"],"attempt":design["run_attempt"],"census":json.loads(z.read("census-setup/facts.json")),"virt":z.read("census-setup/virt.log").decode().strip(),"cpu":[l.split(":",1)[1].strip() for l in z.read("census-setup/cpu.log").decode().splitlines() if l.startswith("Model name:")],"lanes":{}}
        red=bytes([255,0,0,255]);green=bytes([0,255,0,255])
        for lane in lanes:
            pref="doe-"+str(lane)+"/";o=json.loads(z.read(pref+"rows.json"))
            rng=random.Random(seed+100*lane);order=[]
            for _ in range(6 if lane==5 else 4):
                cells=C[lane].copy();rng.shuffle(cells);order.append([list(t) for t in cells])
            require(o["order"]==order and o["seed"]==seed+100*lane and o["lane"]==lane and o["block"]==block and o["stratum"]==stratum,"treatment order")
            rows=o["rows"];require(len(rows)==len(order)*len(C[lane]),"complete lane")
            hashes={};by={c:[] for c in C[lane]}
            for side,draws,rounds,copies in C[lane]:
                pixels=z.read(pref+f"s{side}-d{draws}-a{rounds}-c{copies}.rgba")
                def expect(index):
                    if rounds==0:return red if ((index%side)//(side//2)+(index//side)//(side//2))%2==0 else green
                    v=index
                    for _ in range(rounds):
                        v=((1664525*v+1013904223)%4294967296);v=v^(v//8192)
                    return red if v%2==0 else green
                require(pixels==b"".join(expect(i) for i in range(side*side)),"literal pixel data")
                hashes[(side,draws,rounds,copies)]=hashlib.sha256(pixels).hexdigest()
            for index,row in enumerate(rows):
                rnd,pos=divmod(index,len(C[lane]));cell=tuple(order[rnd][pos]);side,draws,rounds,copies=cell
                key=f"r{rnd}-p{pos}-s{side}-d{draws}-a{rounds}-c{copies}.log"
                require(row["round"]==rnd and row["position"]==pos and tuple(row["cell"])==cell and row["log"]==key and row["raw_sha256"]==hashes[cell],"case identity")
                log=z.read(pref+key).decode();require("VK_DEVICE name=llvmpipe" in log and "type=4" in log,"renderer")
                parsed=[]
                for l in log.splitlines():
                    if lane==5 and l.startswith("DOE_SAMPLE "):
                        m=re.fullmatch(r"DOE_SAMPLE iteration=(\d+) phase=(warmup|measured) ns=(\d+) mismatches=(\d+) bytes=(\d+)",l);require(m is not None,"raw timing")
                        i,phase,ns,mis,count=m.groups();i,ns,mis,count=map(int,(i,ns,mis,count));rec=dict(i=i,phase=phase,ns=ns,mismatches=mis,bytes=count)
                    elif lane!=5 and l.startswith("DOE_PHASE "):
                        m=re.fullmatch(r"DOE_PHASE iteration=(\d+) phase=(warmup|measured) ns=(\d+) record=(\d+) submit=(\d+) wait=(\d+) mapcheck=(\d+) mismatches=(\d+) bytes=(\d+)",l);require(m is not None,"raw phase")
                        i,phase,ns,record,submit,wait,mapcheck,mis,count=m.groups();i,ns,record,submit,wait,mapcheck,mis,count=map(int,(i,ns,record,submit,wait,mapcheck,mis,count));require(ns==submit+wait,"phase accounting")
                        rec=dict(i=i,phase=phase,ns=ns,record=record,submit=submit,wait=wait,mapcheck=mapcheck,mismatches=mis,bytes=count)
                    else:continue
                    require(rec["i"]==len(parsed) and rec["phase"]==("warmup" if rec["i"]<2 else "measured") and rec["ns"]>0 and rec["mismatches"]==0 and rec["bytes"]==side*side*4,"raw sample")
                    parsed.append(rec)
                require(len(parsed)==(7 if lane==5 else 5) and parsed==row["samples"],"raw timing reconciliation")
                by[cell].extend(v for v in parsed if v["phase"]=="measured")
            require(all(len(v)==(30 if lane==5 else 12) for v in by.values()),"sample count")
            med={c:statistics.median(v["ns"] for v in by[c]) for c in C[lane]}
            vals={c:math.log(v) for c,v in med.items()}
            x={"samples":sum(map(len,by.values())),"medians_ns":{",".join(map(str,k)):v for k,v in med.items()}}
            if lane==2:
                x["size_curvature_log"]=statistics.mean(vals[128,d,0,1]-(vals[64,d,0,1]+vals[256,d,0,1])/2 for d in (1,4,8))
                x["draw_curvature_log"]=statistics.mean(vals[s,4,0,1]-(vals[s,1,0,1]/3+2*vals[s,8,0,1]/3) for s in (64,128,256))
            if lane==3:
                v=by[(256,8,0,1)]
                x["wait_fraction"]=statistics.median(a["wait"]/(a["record"]+a["submit"]+a["wait"]+a["mapcheck"]) for a in v)
                x["phase_medians_ns"]={k:statistics.median(a[k] for a in v) for k in ("record","submit","wait","mapcheck")}
            if lane in (4,5):
                a,b,c,d=[vals[k] for k in C[lane]]
                x["first_log"]=((c-a)+(d-b))/2;x["second_log"]=((b-a)+(d-c))/2;x["interaction_log"]=(d-c)-(b-a)
            out["lanes"][str(lane)]=x
        return out
def ci(values,log=False):
    require(len(values)==8,"complete 8 blocks")
    m=statistics.mean(values);half=2.364624251*statistics.stdev(values)/math.sqrt(8)
    return {"value":math.exp(m) if log else m,"ci95":[math.exp(m-half),math.exp(m+half)] if log else [m-half,m+half],"half_width_log_or_absolute":half,"n":8}
def analyze(blocks):
    keys=[(b["suite"],b["stratum"],b["block"]) for b in blocks]
    require(len(keys)==len(set(keys)),"duplicate block")
    out={"status":"PARTIAL" if len(keys)<24 else "COMPLETE","blocks":sorted(blocks,key=lambda x:(x["suite"],x["stratum"],x["block"])),"estimates":{}}
    for suite,stratum in (("surface","x86"),("replicate","x86"),("replicate","arm")):
        bs=[b for b in blocks if b["suite"]==suite and b["stratum"]==stratum]
        name=suite+"-"+stratum;g={"n":len(bs),"planned":8}
        if len(bs)==8:
            require({b["block"] for b in bs}==set(range(1,9)) and len({(b["run"],b["attempt"]) for b in bs})==1,"mixed blocks")
            if suite=="surface":
                g["02_size_curvature"]=ci([b["lanes"]["2"]["size_curvature_log"] for b in bs],True)
                g["02_draw_curvature"]=ci([b["lanes"]["2"]["draw_curvature_log"] for b in bs],True)
                errors=[]
                def norm(b,s,d):
                    m=b["lanes"]["2"]["medians_ns"];return math.log(m[f"{s},{d},0,1"]/m["64,1,0,1"])
                for b in bs:
                    training=[v for v in bs if v is not b]
                    corners={(s,d):statistics.mean(norm(v,s,d) for v in training) for s in (64,256) for d in (1,8)}
                    for s in (64,128,256):
                        for d in (1,4,8):
                            if s==64 and d==1:continue
                            x=math.log2(s/64)/2;y=math.log2(d)/3
                            pred=sum(corners[a,c]*(x if a==256 else 1-x)*(y if c==8 else 1-y) for a in (64,256) for c in (1,8))
                            errors.append(abs(math.exp(pred-norm(b,s,d))-1))
                g["02_LOBO_median_absolute_relative_error"]=statistics.median(errors)
                g["02_LOBO_max_absolute_relative_error"]=max(errors)
                g["03_wait_fraction"]=ci([b["lanes"]["3"]["wait_fraction"] for b in bs])
                g["03_phase_geomean_block_medians_ns"]={k:math.exp(statistics.mean(math.log(max(1,b["lanes"]["3"]["phase_medians_ns"][k])) for b in bs)) for k in ("record","submit","wait","mapcheck")}
                for k,tag in [("first_log","ALU"),("second_log","copies"),("interaction_log","interaction")]:g["04_"+tag]=ci([b["lanes"]["4"][k] for b in bs],True)
            else:
                for k,tag in [("first_log","size"),("second_log","draw"),("interaction_log","interaction")]:g["05_"+tag]=ci([b["lanes"]["5"][k] for b in bs],True)
        out["estimates"][name]=g
    return out
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("archives",type=Path,nargs="+");a=p.parse_args()
    blocks=[];fail=[]
    for p in a.archives:
        try:blocks.append(verify(p.read_bytes()))
        except (ValueError,KeyError,OSError,zipfile.BadZipFile) as e:fail.append({"archive":p.name,"reason":str(e)})
    output=analyze(blocks);output["rejected"]=fail
    print(json.dumps(output,indent=2,sort_keys=True))
    sys.exit(1 if fail else 0)
