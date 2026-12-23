"""Preregistered randomized complete-block 2x2 DOE: one CPU runner is one block."""
import argparse, hashlib, json, os, random, re, shutil, sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"batch-alloc-01"))
from batch import Batch, require
CELLS=[(64,1),(64,8),(256,1),(256,8)]
def oracle(side):
    r=b"\xff\0\0\xff";g=b"\0\xff\0\xff"
    row=r*(side//2)+g*(side//2);alt=g*(side//2)+r*(side//2)
    return row*(side//2)+alt*(side//2)
def main(out,block):
    require(1<=block<=8,"block")
    b=Batch(out,"cpu-vulkan-doe-01")
    build=b.out.parent/("build-"+b.out.name);build.mkdir()
    temp=b.out.parent/("xdg-"+b.out.name);temp.mkdir(mode=0o700)
    env=["env","-u","VK_DRIVER_FILES","-u","VK_ADD_DRIVER_FILES","-u","VK_ICD_FILENAMES","XDG_RUNTIME_DIR="+str(temp)]
    def setup(c):
        b.run(c,"cpu",["lscpu"],30)
        b.run(c,"apt-update",["sudo","apt-get","update"],180)
        b.run(c,"install",["sudo","apt-get","install","-y","--no-install-recommends","libvulkan-dev","vulkan-tools","mesa-vulkan-drivers","glslang-tools"],240)
        b.run(c,"versions",["dpkg-query","-W","libvulkan-dev","vulkan-tools","mesa-vulkan-drivers","glslang-tools"],30)
    ready=b.case("setup",setup)=="PASS"
    def enumeration(c):
        if not ready:return "BLOCKED_SETUP"
        b.run(c,"enumerate",env+["vulkaninfo","--summary"],60)
        require("deviceType         = PHYSICAL_DEVICE_TYPE_CPU" in (c/"enumerate.log").read_text(),"expected CPU renderer")
        return "OBSERVED_ONLY"
    enumerated=b.case("enumeration",enumeration)=="OBSERVED_ONLY"
    def compile_all(c):
        if not ready:return "BLOCKED_SETUP"
        b.run(c,"vert",["glslangValidator","-V","--target-env","vulkan1.1",str(HERE.parent/"batch-alloc-04/raster.vert"),"-o",str(build/"vert.spv")],60)
        b.run(c,"frag",["glslangValidator","-V","--target-env","vulkan1.1",str(HERE/"doe.frag"),"-o",str(build/"frag.spv")],60)
        b.run(c,"compile",["cc","-O2","-std=c11","-Wall","-Wextra",str(HERE/"doe.c"),"-o",str(build/"doe"),"-lvulkan"],90)
        for f in ("vert.spv","frag.spv"):shutil.copyfile(build/f,c/f)
        (c/"exe.sha256").write_text(hashlib.sha256((build/"doe").read_bytes()).hexdigest()+"\n")
    compiled=b.case("build",compile_all)=="PASS"
    def experiment(c):
        if not (enumerated and compiled):return "BLOCKED_SETUP"
        rng=random.Random(2026122300+block)
        order=[]
        for i in range(6):
            cells=CELLS.copy();rng.shuffle(cells);order.append(cells)
        rows=[]
        meta={"schema":"cpu-vulkan-doe-01","block":block,"seed":2026122300+block,"order":order,
              "run_id":os.environ.get("GITHUB_RUN_ID"),"run_attempt":os.environ.get("GITHUB_RUN_ATTEMPT"),"rows":rows}
        (c/"rows.json").write_text(json.dumps(meta,indent=2)+"\n")
        for round_num,cells in enumerate(order):
            for position,(side,draws) in enumerate(cells):
                key=f"r{round_num}-p{position}-s{side}-d{draws}"
                work=build/key;work.mkdir()
                b.run(c,key,env+[str(build/"doe"),str(work),str(build/"vert.spv"),str(build/"frag.spv"),str(side),str(draws)],60)
                log=(c/(key+".log")).read_text()
                require("VK_DEVICE name=llvmpipe" in log and "type=4" in log,"CPU renderer")
                samples=[]
                for l in log.splitlines():
                    if not l.startswith("DOE_SAMPLE "):continue
                    m=re.fullmatch(r"DOE_SAMPLE iteration=(\d+) phase=(warmup|measured) ns=(\d+) mismatches=(\d+) bytes=(\d+)",l)
                    require(m is not None,"sample format")
                    i,phase,ns,mis,count=m.groups();i,ns,mis,count=map(int,(i,ns,mis,count))
                    require(i==len(samples) and phase==("warmup" if i<2 else "measured") and ns>0 and mis==0 and count==side*side*4,"sample correctness")
                    samples.append({"i":i,"phase":phase,"ns":ns,"mismatches":mis,"bytes":count})
                require(len(samples)==7,"sample count")
                raw=(work/"output.rgba").read_bytes();require(raw==oracle(side),"independent raw mismatch")
                dest=c/f"s{side}-d{draws}.rgba"
                if dest.exists():require(dest.read_bytes()==raw,"within-cell readback disagreement")
                else:dest.write_bytes(raw)
                rows.append(dict(round=round_num,position=position,side=side,draws=draws,log=key+".log",samples=samples,raw_sha256=hashlib.sha256(raw).hexdigest()))
                (c/"rows.json").write_text(json.dumps(meta,indent=2)+"\n")
                print("DOE_PROGRESS",block,round_num,position,side,draws,flush=True)
        require(len(rows)==24,"complete block")
    b.case("experiment",experiment)
    return b.finish()
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--out",type=Path,required=True);p.add_argument("--block",type=int,required=True);a=p.parse_args()
    sys.exit(main(a.out,a.block))
