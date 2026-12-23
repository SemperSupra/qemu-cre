"""Independent scoped trace/correctness receipt replay, not performance."""
import hashlib,io,json,random,re,sys,zipfile
from pathlib import Path
def check(ok,why):
    if not ok:raise ValueError(why)
def sha(b):return hashlib.sha256(b).hexdigest()
def verify(raw,sources):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names=z.namelist();check(z.testzip() is None and len(set(names))==len(names),"archive")
        b=json.loads(z.read("batch.json"));d=json.loads(z.read("design.json"));p=d["block"];st=d["stratum"]
        check(st in ("x86","arm") and p in (1,2) and b["arch"]=={"x86":"x86_64","arm":"aarch64"}[st] and b["os"]=="Linux","identity")
        check([(c["name"],c["status"]) for c in b["cases"]]==[("setup","PASS"),("trace-cells","PASS")],"complete stages")
        covered={"batch.json","design.json"}
        for c in b["cases"]:
            for n,h in c["files"].items():
                n=c["name"]+"/"+n;covered.add(n);check(sha(z.read(n))==h,"member "+n)
        check(set(names)==covered,"membership")
        check(json.loads(z.read("setup/identity.json"))["source"]==sources,"source digests")
        check("deviceType         = PHYSICAL_DEVICE_TYPE_CPU" in z.read("setup/enumerate.log").decode(),"renderer enumeration")
        full=d["masks"]["full"];check(len(full)>=2 and full==sorted(set(full)) and d["masks"]["single"]==[full[(p-1)%len(full)]],"mask schedule")
        seed=20261223900+p;rng=random.Random(seed);order=[]
        for _ in range(2):
            c=[(n,m) for n in (0,1,4) for m in ("full","single")];rng.shuffle(c);order.append([list(t) for t in c])
        check(order==d["order"] and seed==d["seed"],"randomization")
        rows=json.loads(z.read("trace-cells/rows.json"));check(len(rows)==12,"complete rows")
        results=[]
        r=bytes([255,0,0,255]);g=bytes([0,255,0,255])
        expect=b"".join(r if ((i%256)//128+(i//256)//128)%2==0 else g for i in range(256*256))
        for index,row in enumerate(rows):
            rnd,pos=divmod(index,6);n,mode=order[rnd][pos];mask=d["masks"][mode]
            check([row["round"],row["position"],row["knob"],row["mode"]]==[rnd,pos,n,mode],"row identity")
            key=f"trace-cells/r{rnd}-p{pos}-n{n}-{mode}";log=z.read(key+".log").decode();trace=z.read(key+".trace").decode()
            check("VK_DEVICE name=llvmpipe" in log and "type=4" in log,"actual renderer")
            snaps=[]
            for l in log.splitlines():
                if l.startswith("DOE_AFFINITY "):
                    t=dict(v.split("=",1) for v in l.split()[1:])
                    check(set(t)=={"stage","main","union","threads","skipped","escaped"} and [int(v) for v in t["main"].split(",")]==mask and int(t["threads"])>0,"main treatment")
                    snaps.append(t)
            check(snaps==row["snapshots"] and len(snaps)>=2 and snaps[0]["stage"]=="start" and snaps[1]["stage"]=="ready","snapshot reconciliation")
            calls=[l for l in trace.splitlines() if "sched_setaffinity(" in l and re.search(r"= 0\s*$",l)]
            check(calls==row["trace_successful_calls"],"trace reconciliation")
            if row["rc"]==0:
                check(row["status"]=="RENDER_EXACT_MASK_SNAPSHOTS" and [v["stage"] for v in snaps]==["start","ready","end"] and all(v["escaped"]=="0" and [int(x) for x in v["union"].split(",")]==mask for v in snaps),"mask snapshots")
                pixels=z.read(key+".rgba");check(pixels==expect and row["raw_sha256"]==sha(pixels),"literal raw")
                phases=[l for l in log.splitlines() if l.startswith("DOE_PHASE ")];check(len(phases)==5 and all("mismatches=0 bytes=262144" in l for l in phases),"raw phase correctness")
            else:
                check(row["rc"]==1 and mode=="single" and row["status"]=="ESCAPE_BEFORE_TIMING" and len(snaps)==2 and int(snaps[1]["escaped"])>0 and bool(set(map(int,snaps[1]["union"].split(",")))-set(mask)) and "worker mask outside requested process treatment" in log and "DOE_PHASE " not in log and row["raw_sha256"] is None and key+".rgba" not in names,"negative treatment")
            results.append({"knob":n,"mode":mode,"status":row["status"],"ready":snaps[1],"successful_calls":calls})
        return {"stratum":st,"block":p,"run":d["run"],"attempt":d["attempt"],"source":d["source"],"results":results}
if __name__=="__main__":
    sources=json.loads(Path(sys.argv[1]).read_text());blocks=[];rejected=[]
    for p in sys.argv[2:]:
        try:blocks.append(verify(Path(p).read_bytes(),sources))
        except (ValueError,KeyError,OSError,zipfile.BadZipFile) as e:rejected.append({"archive":p,"reason":str(e)})
    keys=[(b["stratum"],b["block"]) for b in blocks];check(len(keys)==len(set(keys)),"duplicate blocks")
    print(json.dumps({"blocks":sorted(blocks,key=lambda b:(b["stratum"],b["block"])),"rejected":rejected,"status":"COMPLETE" if len(blocks)==4 and not rejected else "PARTIAL"},sort_keys=True,indent=2));sys.exit(1 if rejected or len(blocks)!=4 else 0)
