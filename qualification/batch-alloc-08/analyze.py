"""Independent raw receipt and frozen-model analysis for ordinary CPU Vulkan."""
import argparse,collections,hashlib,io,json,math,random,re,statistics,sys,zipfile
from pathlib import Path
C={8:[(64,1,"full"),(256,8,"full")]+[(s,d,"full") for s in (112,224) for d in (3,7)],
   9:[(s,d,a) for s,d in ((64,1),(256,8)) for a in ("single","full")]}
def check(ok,why):
    if not ok:raise ValueError(why)
def digest(b):return hashlib.sha256(b).hexdigest()
def features(s,d):
    x=math.log2(s/64)/2;y=math.log2(d)/3
    return (x,y,x*y,x*x,y*y)
def freeze(prior):
    check(prior["schema"]=="frozen-normalized-predictions" and len(prior["beta"])==5,"prior model")
    beta=prior["beta"]
    preds={}
    for s,d,_ in C[8]:
        x,y,*_=features(s,d)
        preds[f"{s},{d},full"]={"fixed":sum(b*v for b,v in zip(beta,features(s,d))),"weight":(x+y)/2}
    return {"schema":"doe08-anchor-calibration-v1","source_model_sha256":digest(json.dumps(prior,sort_keys=True,separators=(",",":")).encode()),"beta":beta,"prediction":preds,"calibration":"p + weight*(observed high anchor log ratio - fixed high anchor)"}
def verify(raw,sources):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names=z.namelist();check(len(names)==len(set(names)) and z.testzip() is None,"archive CRC/members")
        batch=json.loads(z.read("batch.json"));design=json.loads(z.read("design.json"))
        b=design["block"];st=design["stratum"]
        check(st in ("x86","arm") and type(b)==int and 1<=b<=(12 if st=="x86" else 8),"block/stratum")
        check(batch["os"]=="Linux" and batch["arch"]=={"x86":"x86_64","arm":"aarch64"}[st],"arch")
        seed=20261223800+b;lanes=[8,9];random.Random(seed).shuffle(lanes)
        check(design["seed"]==seed and design["lane_order"]==lanes,"lane order")
        check([(v["name"],v["status"]) for v in batch["cases"]]==[("census-setup","PASS"),("enumeration","OBSERVED_ONLY"),("build","PASS")]+[("doe-"+str(n),"PASS") for n in lanes]+[("census-end","PASS")],"complete stages")
        covered={"batch.json","design.json"}
        for case in batch["cases"]:
            for name,h in case["files"].items():
                n=case["name"]+"/"+name;covered.add(n);check(digest(z.read(n))==h,"member digest "+n)
        check(set(names)==covered,"manifest membership")
        start=json.loads(z.read("census-setup/facts.json"));end=json.loads(z.read("census-end/facts.json"))
        full=start["affinity"];single=[full[(b-1)%len(full)]]
        masks={"full":full,"single":single}
        check(len(full)>=2 and full==sorted(set(full)) and design["masks"]==masks and end["affinity"]==full,"affinity design and parent")
        check(start["arch"]==end["arch"]==batch["arch"] and end["monotonic_ns"]>start["monotonic_ns"] and start["clock"]["monotonic"] is True and end["clock"]["monotonic"] is True,"census clock")
        check("deviceType         = PHYSICAL_DEVICE_TYPE_CPU" in z.read("enumeration/enumerate.log").decode(),"device")
        ident=json.loads(z.read("build/identity.json"));check(ident["source"]==sources and re.fullmatch("[0-9a-f]{64}",ident["executable_sha256"]) is not None,"source identity")
        ident["shader_sha256"]={k:digest(z.read("build/"+k+".spv")) for k in ("vert","frag")}
        cpu=[v.split(":",1)[1].strip() for v in z.read("census-setup/cpu.log").decode().splitlines() if v.startswith("Model name:")]
        check(bool(cpu),"CPU model missing")
        out={"stratum":st,"block":b,"run":design["run_id"],"attempt":design["run_attempt"],"source":design["source"],"cpu":cpu,"virt":z.read("census-setup/virt.log").decode().strip(),"start":start,"end":end,"identity":ident,"versions":z.read("census-setup/versions.log").decode(),"lanes":{}}
        red=bytes([255,0,0,255]);green=bytes([0,255,0,255])
        for lane in lanes:
            pref="doe-"+str(lane)+"/";obj=json.loads(z.read(pref+"rows.json"))
            rng=random.Random(seed+100*lane);order=[]
            for _ in range(4):
                cells=C[lane].copy();rng.shuffle(cells);order.append([list(t) for t in cells])
            check(obj["order"]==order and obj["seed"]==seed+100*lane and obj["lane"]==lane and obj["block"]==b and obj["stratum"]==st,"randomized cell identity")
            check(len(obj["rows"])==4*len(C[lane]),"complete rows")
            by={cell:[] for cell in C[lane]};hashes={};threads={cell:[] for cell in C[lane]}
            for s,d,mode in C[lane]:
                actual=z.read(pref+f"s{s}-d{d}-{mode}.rgba")
                expected=b"".join(red if (i%s//(s//2)+i//s//(s//2))%2==0 else green for i in range(s*s))
                check(actual==expected,"literal pixels");hashes[(s,d,mode)]=digest(actual)
            for i,row in enumerate(obj["rows"]):
                rnd,pos=divmod(i,len(C[lane]));cell=tuple(order[rnd][pos]);s,d,mode=cell
                key=f"r{rnd}-p{pos}-s{s}-d{d}-{mode}.log"
                check(row["round"]==rnd and row["position"]==pos and tuple(row["cell"])==cell and row["log"]==key and row["raw_sha256"]==hashes[cell],"row identity")
                log=z.read(pref+key).decode();check("VK_DEVICE name=llvmpipe" in log and "type=4" in log,"renderer")
                parsed=[];aff=[]
                for l in log.splitlines():
                    if l.startswith("DOE_AFFINITY "):
                        tokens=dict(t.split("=",1) for t in l.split()[1:])
                        check(set(tokens)=={"stage","main","union","threads","skipped","escaped"},"affinity fields")
                        a=[int(v) for v in tokens["main"].split(",")];u=[int(v) for v in tokens["union"].split(",")]
                        n,k,e=(int(tokens[v]) for v in ("threads","skipped","escaped"))
                        check(a==masks[mode] and u==masks[mode] and n>0 and k>=0 and e==0,"actual treatment")
                        aff.append(dict(stage=tokens["stage"],main=a,union=u,threads=n,skipped=k,escaped=e))
                    if l.startswith("DOE_PHASE "):
                        toks=dict(t.split("=",1) for t in l.split()[1:])
                        check(set(toks)=={"iteration","phase","ns","record","submit","wait","mapcheck","mismatches","bytes"},"phase fields")
                        rec={k:int(v) if k!="phase" else v for k,v in toks.items()};rec["i"]=rec.pop("iteration")
                        check(rec["i"]==len(parsed) and rec["phase"]==("warmup" if len(parsed)<2 else "measured") and rec["ns"]>0 and rec["ns"]==rec["submit"]+rec["wait"] and min(rec[k] for k in ("record","submit","wait","mapcheck"))>=0 and rec["mismatches"]==0 and rec["bytes"]==s*s*4,"timing/count/accounting")
                        parsed.append(rec)
                check([v["stage"] for v in aff]==["start","ready","end"] and aff==row["affinity"],"affinity reconciliation")
                check(len(parsed)==5 and parsed==row["samples"],"sample reconciliation")
                by[cell].extend(v for v in parsed if v["phase"]=="measured");threads[cell].append([v["threads"] for v in aff])
            check(all(len(v)==12 for v in by.values()),"sample count")
            label=lambda c:",".join(map(str,c))
            out["lanes"][str(lane)]={"samples":sum(map(len,by.values())),"medians_ns":{label(c):statistics.median(v["ns"] for v in rows) for c,rows in by.items()},"phase_medians_ns":{label(c):{k:statistics.median(v[k] for v in rows) for k in ("record","submit","wait","mapcheck")} for c,rows in by.items()},"thread_snapshots":{label(c):v for c,v in threads.items()}}
        return out
def ci(values,log=False):
    n=len(values);check(n in (8,12),"cohort size")
    t={8:2.364624251,12:2.20098516}[n];m=statistics.mean(values);half=t*statistics.stdev(values)/math.sqrt(n)
    return dict(n=n,value=math.exp(m) if log else m,ci95=[math.exp(m-half),math.exp(m+half)] if log else [m-half,m+half],half_width=half)
def analyze(blocks,model):
    keys=[(b["stratum"],b["block"]) for b in blocks]
    check(len(keys)==len(set(keys)),"duplicate block")
    check(model["schema"]=="doe08-anchor-calibration-v1","frozen model schema")
    out={"status":"COMPLETE" if len(keys)==20 else "PARTIAL","blocks":sorted(blocks,key=lambda x:(x["stratum"],x["block"])),"model":model,"estimates":{}}
    for st,n in (("x86",12),("arm",8)):
        bs=sorted([b for b in blocks if b["stratum"]==st],key=lambda b:b["block"]);g={"n":len(bs),"planned":n};out["estimates"][st]=g
        # Each verified block retained, including incomplete cohort. No inferential estimates until all present.
        for b in bs:
            m=b["lanes"]["8"]["medians_ns"];prior=model["prediction"]
            delta=math.log(m["256,8,full"]/m["64,1,full"])-prior["256,8,full"]["fixed"]
            errors={}
            for s,d,_ in C[8][2:]:
                k=f"{s},{d},full";v=prior[k];actual=math.log(m[k]/m["64,1,full"])
                errors[k]={"fixed":abs(math.exp(v["fixed"]-actual)-1),"calibrated":abs(math.exp(v["fixed"]+v["weight"]*delta-actual)-1)}
            b["calibration_delta"]=delta;b["errors"]=errors
            m=b["lanes"]["9"]["medians_ns"];b["affinity_log_ratios"]={str(s):math.log(m[f"{s},{d},single"]/m[f"{s},{d},full"]) for s,d in ((64,1),(256,8))}
        if len(bs)!=n:continue
        check({b["block"] for b in bs}==set(range(1,n+1)) and len({(b["run"],b["attempt"],b["source"]) for b in bs})==1,"mixed cohort")
        for modelname in ("fixed","calibrated"):
            values=[[v[modelname] for v in b["errors"].values()] for b in bs]
            med=[statistics.median(v) for v in values]
            g[modelname]={"block_medians":med,"median_block_error":statistics.median(med),"worst_block_median":max(med),"max_cell_error":max(map(max,values)),"passes_proposed_screen":all(v<=.15 for v in med) and max(map(max,values))<=.30 if st=="x86" else None}
        diff=[q-c for q,c in zip(g["calibrated"]["block_medians"],g["fixed"]["block_medians"])]
        g["paired_error_difference"]=ci(diff) if st=="x86" else {"block_differences":diff}
        g["affinity_256_single_full"]=ci([b["affinity_log_ratios"]["256"] for b in bs],True)
        g["affinity_64_single_full_descriptive"]=[math.exp(b["affinity_log_ratios"]["64"]) for b in bs]
        groups=collections.defaultdict(list)
        for b in bs:groups[(b["virt"],tuple(b["cpu"]))].append(b)
        g["observed_strata"]=[{"virt":v,"cpu":c,"n":len(vs),"blocks":[b["block"] for b in vs],"median_calibrated_error":statistics.median(statistics.median(e["calibrated"] for e in b["errors"].values()) for b in vs),"affinity_256_ratios":[math.exp(b["affinity_log_ratios"]["256"]) for b in vs]} for (v,c),vs in sorted(groups.items())]
    return out
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--prior",type=Path);p.add_argument("--model",type=Path);p.add_argument("--sources",type=Path);p.add_argument("archives",type=Path,nargs="*");a=p.parse_args()
    if a.prior:
        check(not a.archives and not a.model,"freeze before validation")
        print(json.dumps(freeze(json.loads(a.prior.read_text())),indent=2,sort_keys=True));sys.exit(0)
    check(a.model and a.sources,"frozen model and source digests required")
    model=json.loads(a.model.read_text());sources=json.loads(a.sources.read_text());blocks=[];fail=[]
    for f in a.archives:
        try:blocks.append(verify(f.read_bytes(),sources))
        except (ValueError,KeyError,OSError,zipfile.BadZipFile) as e:fail.append({"archive":f.name,"reason":str(e)})
    o=analyze(blocks,model);o["rejected"]=fail
    print(json.dumps(o,indent=2,sort_keys=True));sys.exit(1 if fail or o["status"]!="COMPLETE" else 0)
