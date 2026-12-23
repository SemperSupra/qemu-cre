"""Independent CPU-DOE-01 archive replay and preregistered block contrasts."""
import argparse, hashlib, io, json, math, random, re, statistics, zipfile
from pathlib import Path
CELLS=[(64,1),(64,8),(256,1),(256,8)]
def require(ok,msg):
    if not ok: raise ValueError(msg)
def verify_archive(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names=z.namelist()
        require(len(names)==len(set(names)) and z.testzip() is None,"archive CRC/members")
        batch=json.loads(z.read("batch.json"))
        require((batch["mode"],batch["os"],batch["arch"])==("cpu-vulkan-doe-01","Linux","x86_64"),"venue")
        require([(v["name"],v["status"]) for v in batch["cases"]]==[("setup","PASS"),("enumeration","OBSERVED_ONLY"),("build","PASS"),("experiment","PASS")],"stage verdict")
        covered={"batch.json"}
        for case in batch["cases"]:
            for name,digest in case["files"].items():
                n=case["name"]+"/"+name;covered.add(n)
                require(hashlib.sha256(z.read(n)).hexdigest()==digest,"member digest "+n)
        require(set(names)==covered,"manifest coverage")
        require("deviceType         = PHYSICAL_DEVICE_TYPE_CPU" in z.read("enumeration/enumerate.log").decode(),"CPU device")
        rows=json.loads(z.read("experiment/rows.json"));block=rows["block"];require(type(block)==int and 1<=block<=8,"block")
        require(rows["seed"]==2026122300+block and rows["schema"]=="cpu-vulkan-doe-01","seed/schema")
        rng=random.Random(rows["seed"]);order=[]
        for _ in range(6):
            cells=CELLS.copy();rng.shuffle(cells);order.append([list(x) for x in cells])
        require(order==rows["order"] and len(rows["rows"])==24,"randomized design completeness")
        by={x:[] for x in CELLS};raw_hashes={}
        red=b"\xff\0\0\xff";green=b"\0\xff\0\xff"
        for side,draws in CELLS:
            pixels=z.read(f"experiment/s{side}-d{draws}.rgba")
            expect=b"".join(red if ((x//(side//2)+y//(side//2))%2)==0 else green for y in range(side) for x in range(side))
            require(pixels==expect,"literal pixel data")
            raw_hashes[(side,draws)]=hashlib.sha256(pixels).hexdigest()
        for index,row in enumerate(rows["rows"]):
            rnd,pos=divmod(index,4);side,draws=order[rnd][pos]
            require((row["round"],row["position"],row["side"],row["draws"])==(rnd,pos,side,draws),"cell order")
            key=f"r{rnd}-p{pos}-s{side}-d{draws}.log"
            require(row["log"]==key and row["raw_sha256"]==raw_hashes[(side,draws)],"case identity")
            log=z.read("experiment/"+key).decode()
            require("VK_DEVICE name=llvmpipe" in log and "type=4" in log,"renderer")
            parsed=[]
            for l in log.splitlines():
                if not l.startswith("DOE_SAMPLE "):continue
                m=re.fullmatch(r"DOE_SAMPLE iteration=(\d+) phase=(warmup|measured) ns=(\d+) mismatches=(\d+) bytes=(\d+)",l)
                require(m is not None,"raw timing format")
                i,phase,ns,mis,count=m.groups();i,ns,mis,count=map(int,(i,ns,mis,count))
                require(i==len(parsed) and phase==("warmup" if i<2 else "measured") and ns>0 and mis==0 and count==side*side*4,"raw sample")
                parsed.append(dict(i=i,phase=phase,ns=ns,mismatches=mis,bytes=count))
            require(len(parsed)==7 and parsed==row["samples"],"raw timing reconciliation")
            by[(side,draws)].extend(p["ns"] for p in parsed if p["phase"]=="measured")
        require(all(len(v)==30 for v in by.values()),"measured sample count")
        response={k:statistics.median(v) for k,v in by.items()}
        a,b,c,d=[math.log(response[k]) for k in CELLS]
        cpu=[l.split(":",1)[1].strip() for l in z.read("setup/cpu.log").decode().splitlines() if l.startswith("Model name:")]
        return dict(block=block,run_id=rows["run_id"],run_attempt=rows["run_attempt"],cpu=cpu,medians_ns={f"{k[0]}x{ k[0]}-{k[1]}draw":v for k,v in response.items()},log_contrasts=dict(size=.5*((c-a)+(d-b)),draw=.5*((b-a)+(d-c)),interaction=(d-c)-(b-a)),measured_samples=120,raw_pixel_bytes=sum((side*side*4) for side,draws in CELLS))
def analyze(blocks):
    ids=[b["block"] for b in blocks]
    require(len(ids)==len(set(ids)),"duplicate block")
    out={"n_independent_runner_blocks":len(blocks),"planned":8,"measurements":sum(b["measured_samples"] for b in blocks),"blocks":sorted(blocks,key=lambda x:x["block"]),"status":"PARTIAL_NO_INTERVAL" if set(ids)!=set(range(1,9)) else "COMPLETE"}
    if out["status"]!="COMPLETE":return out
    require(len({(v["run_id"],v["run_attempt"]) for v in blocks})==1,"mixed run attempts")
    out["effects"]={}
    for k in ["size","draw","interaction"]:
        v=[b["log_contrasts"][k] for b in blocks]
        mean=statistics.mean(v);se=statistics.stdev(v)/math.sqrt(8)
        out["effects"][k]={"ratio":math.exp(mean),"ci95":[math.exp(mean-2.364624251*se),math.exp(mean+2.364624251*se)],"n":8,"primary":k=="size"}
    return out
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("archives",type=Path,nargs="+");a=p.parse_args()
    print(json.dumps(analyze([verify_archive(x.read_bytes()) for x in a.archives]),indent=2,sort_keys=True))
