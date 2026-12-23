"""Independent original archive replay and pre-registered block-level estimates."""
import sys, argparse, hashlib, io, json, math, random, re, statistics, zipfile
from pathlib import Path
C={6:[(64,1,0,1)]+[(s,d,0,1) for s in (96,192) for d in (2,6)],7:[(s,d,0,1) for s in (64,256) for d in (0,1,8)]}
def require(ok,msg):
    if not ok: raise ValueError(msg)
def verify(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names=z.namelist();require(len(names)==len(set(names)) and z.testzip() is None,"archive CRC/members")
        batch=json.loads(z.read("batch.json"));design=json.loads(z.read("design.json"))
        block=design["block"];suite=design["suite"];stratum=design["stratum"]
        require(type(block)==int and 1<=block<=(4 if stratum=="mac" else 8),"block")
        require(suite=="validation" and stratum in ("x86","arm","mac"),"suite")
        require(batch["os"]==("Darwin" if stratum=="mac" else "Linux") and batch["arch"]=={"arm":"aarch64","x86":"x86_64","mac":"arm64"}[stratum],"arch")
        seed=20261223700+block;lanes=[6,7]
        random.Random(seed).shuffle(lanes);require(lanes==design["lane_order"] and seed==design["seed"],"lane randomization")
        actual=[(v["name"],v["status"]) for v in batch["cases"]]
        require(actual==[("census-setup","PASS")]+([("mac-setup","PASS")] if stratum=="mac" else [])+[("enumeration","OBSERVED_ONLY"),("build","PASS")]+[("doe-"+str(n),"PASS") for n in lanes],"lane stage status")
        covered={"batch.json","design.json"}
        for case in batch["cases"]:
            for name,digest in case["files"].items():
                n=case["name"]+"/"+name;covered.add(n)
                require(hashlib.sha256(z.read(n)).hexdigest()==digest,"member digest "+n)
        require(set(names)==covered,"manifest coverage")
        require(("Apple Paravirtual" if stratum=="mac" else "deviceType         = PHYSICAL_DEVICE_TYPE_CPU") in z.read("enumeration/enumerate.log").decode(),"device")
        out={"block":block,"suite":suite,"stratum":stratum,"run":design["run_id"],"attempt":design["run_attempt"],"census":json.loads(z.read("census-setup/facts.json")),"virt":z.read("census-setup/virt.log").decode().strip() if stratum!="mac" else "Darwin runner VM status not independently proven","cpu":[l.split(":",1)[1].strip() for l in z.read("census-setup/cpu.log").decode().splitlines() if l.startswith("Model name:")] if stratum!="mac" else [z.read("census-setup/cpu.log").decode().strip()],"lanes":{}}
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
                    if draws==0:return bytes([0,0,255,255])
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
                log=z.read(pref+key).decode();require(("VK_DEVICE name=Apple Paravirtual" in log if stratum=="mac" else "VK_DEVICE name=llvmpipe" in log and "type=4" in log),"renderer")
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
            if lane==7:
                x["draw_clear_log"]=vals[256,1,0,1]-vals[256,0,0,1]
                x["draw8_clear_log"]=vals[256,8,0,1]-vals[256,0,0,1]
                x["phase_medians_ns"]={",".join(map(str,c)):{k:statistics.median(v[k] for v in rows) for k in ("record","submit","wait","mapcheck")} for c,rows in by.items()}
            out["lanes"][str(lane)]=x
        return out
def ci(values,log=False):
    require(len(values)==8,"complete 8 blocks")
    m=statistics.mean(values);half=2.364624251*statistics.stdev(values)/math.sqrt(8)
    return {"value":math.exp(m) if log else m,"ci95":[math.exp(m-half),math.exp(m+half)] if log else [m-half,m+half],"half_width_log_or_absolute":half,"n":8}
def features(s,d):
    x=math.log2(s/64)/2;y=math.log2(d)/3
    return (x,y,x*y,x*x,y*y)
def solve(a,b):
    m=[list(x)+[v] for x,v in zip(a,b)];n=len(b)
    for i in range(n):
        k=max(range(i,n),key=lambda j:abs(m[j][i]));m[i],m[k]=m[k],m[i]
        require(abs(m[i][i])>1e-10,"singular design")
        v=m[i][i];m[i]=[x/v for x in m[i]]
        for j in range(n):
            if i!=j:
                v=m[j][i];m[j]=[x-v*y for x,y in zip(m[j],m[i])]
    return [r[-1] for r in m]
def train(old):
    bs=[b for b in old["blocks"] if b["suite"]=="surface" and b["stratum"]=="x86"]
    require(len(bs)==8 and {b["block"] for b in bs}==set(range(1,9)) and all(b["run"]=="51236634095" for b in bs),"frozen training cohort")
    def norm(b,s,d):
        m=b["lanes"]["2"]["medians_ns"];return math.log(m[f"{s},{d},0,1"]/m["64,1,0,1"])
    target={(s,d):statistics.mean(norm(b,s,d) for b in bs) for s in (64,128,256) for d in (1,4,8)}
    x=[features(s,d) for s,d in target];y=list(target.values())
    beta=solve([[sum(r[i]*r[j] for r in x) for j in range(5)] for i in range(5)],[sum(r[i]*v for r,v in zip(x,y)) for i in range(5)])
    preds={}
    for s,d,_,_ in C[6][1:]:
        a,b,_,_,_=features(s,d)
        corner=sum(target[c,e]*(a if c==256 else 1-a)*(b if e==8 else 1-b) for c in (64,256) for e in (1,8))
        preds[f"{s},{d},0,1"]={"corner":corner,"quadratic":sum(c*v for c,v in zip(beta,features(s,d)))}
    return {"schema":"frozen-normalized-predictions","beta":beta,"predictions_log":preds}
def analyze(blocks,model):
    keys=[(b["stratum"],b["block"]) for b in blocks];require(len(keys)==len(set(keys)),"duplicate block")
    out={"status":"COMPLETE" if len(keys)==20 else "PARTIAL","blocks":sorted(blocks,key=lambda x:(x["stratum"],x["block"])),"model":model,"estimates":{}}
    for st,n in (("x86",8),("arm",8),("mac",4)):
        bs=[b for b in blocks if b["stratum"]==st]; g={"n":len(bs),"planned":n};out["estimates"][st]=g
        if len(bs)!=n:continue
        require({b["block"] for b in bs}==set(range(1,n+1)) and len({(b["run"],b["attempt"]) for b in bs})==1,"mixed blocks")
        for b in bs:
            m=b["lanes"]["6"]["medians_ns"];err={}
            for k,pr in model["predictions_log"].items():
                actual=math.log(m[k]/m["64,1,0,1"]);err[k]={name:abs(math.exp(v-actual)-1) for name,v in pr.items()}
            b["errors"]=err
        for name in ("corner","quadratic"):
            values=[[v[name] for v in b["errors"].values()] for b in bs]
            med=[statistics.median(v) for v in values]
            g[name]={"block_medians":med,"median_block_error":statistics.median(med),"max_cell_error":max(map(max,values)),"passes_proposed_screen":all(v<=.15 for v in med) and max(map(max,values))<=.30 if st=="x86" else None}
        diff=[q-c for q,c in zip(g["quadratic"]["block_medians"],g["corner"]["block_medians"])]
        g["paired_error_difference"]=ci(diff) if n==8 else {"block_differences":diff}
        g["draw1_clear_256"]=ci([b["lanes"]["7"]["draw_clear_log"] for b in bs],True) if n==8 else {"block_ratios":[math.exp(b["lanes"]["7"]["draw_clear_log"]) for b in bs]}
        g["draw8_clear_256_descriptive"]=[math.exp(b["lanes"]["7"]["draw8_clear_log"]) for b in bs]
    return out
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--training",type=Path);p.add_argument("--model",type=Path);p.add_argument("archives",type=Path,nargs="*");a=p.parse_args()
    require(bool(a.training)!=bool(a.model),"one training or frozen model")
    if a.training:
        require(not a.archives,"freeze before validation")
        print(json.dumps(train(json.loads(a.training.read_text())),indent=2,sort_keys=True));sys.exit(0)
    blocks=[];fail=[]
    for p in a.archives:
        try:blocks.append(verify(p.read_bytes()))
        except (ValueError,KeyError,OSError,zipfile.BadZipFile) as e:fail.append({"archive":p.name,"reason":str(e)})
    output=analyze(blocks,json.loads(a.model.read_text()));output["rejected"]=fail
    print(json.dumps(output,indent=2,sort_keys=True));sys.exit(1 if fail or output["status"]!="COMPLETE" else 0)
