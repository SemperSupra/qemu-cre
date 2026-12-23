"""Public ordinary Vulkan held-out and process-affinity treatments."""
import argparse,hashlib,json,os,platform,random,re,shutil,sys,time
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"batch-alloc-01"))
from batch import Batch, require
CELLS={8:[(64,1,"full"),(256,8,"full")]+[(s,d,"full") for s in (112,224) for d in (3,7)],
       9:[(s,d,a) for s,d in ((64,1),(256,8)) for a in ("single","full")]}
def facts():
    v={"arch":platform.machine(),"python":platform.python_version(),"logical_cpu":os.cpu_count(),
       "affinity":sorted(os.sched_getaffinity(0)),"clock":vars(time.get_clock_info("monotonic")),
       "monotonic_ns":time.monotonic_ns()}
    for path in ("/sys/fs/cgroup/cpu.max","/sys/fs/cgroup/memory.max","/sys/fs/cgroup/cpuset.cpus.effective","/sys/fs/cgroup/cpu.stat","/proc/loadavg"):
        p=Path(path);v[path]=p.read_text().strip() if p.is_file() else None
    v["cpu_stat_guest_visible"]=Path("/proc/stat").read_text().splitlines()[0]
    return v
def pixels(s):
    red=bytes([255,0,0,255]);green=bytes([0,255,0,255])
    row=red*(s//2)+green*(s//2);alt=green*(s//2)+red*(s//2)
    return row*(s//2)+alt*(s//2)
def affinity(log,expected):
    out=[]
    for l in log.splitlines():
        if not l.startswith("DOE_AFFINITY "):continue
        m=re.fullmatch(r"DOE_AFFINITY stage=(start|ready|end) main=([0-9,]+) union=([0-9,]+) threads=(\d+) skipped=(\d+) escaped=(\d+)",l)
        require(m is not None,"affinity format")
        stage,a,u,n,k,e=m.groups();a=list(map(int,a.split(",")));u=list(map(int,u.split(",")))
        require(a==expected and set(u)==set(expected) and int(n)>0 and int(e)==0,"affinity actual mask")
        out.append(dict(stage=stage,main=a,union=u,threads=int(n),skipped=int(k),escaped=int(e)))
    require([r["stage"] for r in out]==["start","ready","end"],"affinity completeness")
    return out
def main(out,block,stratum):
    require(stratum in ("x86","arm") and 1<=block<=(12 if stratum=="x86" else 8),"block/stratum")
    b=Batch(out,"ordinary-resource-doe")
    build=b.out.parent/("build-"+b.out.name);build.mkdir()
    temp=b.out.parent/("xdg-"+b.out.name);temp.mkdir(mode=0o700)
    env=["env","-u","VK_DRIVER_FILES","-u","VK_ADD_DRIVER_FILES","-u","VK_ICD_FILENAMES","XDG_RUNTIME_DIR="+str(temp)]
    full=sorted(os.sched_getaffinity(0));single=[full[(block-1)%len(full)]]
    masks={"full":full,"single":single}
    def setup(c):
        require(len(full)>=2 and platform.machine()=={"x86":"x86_64","arm":"aarch64"}[stratum],"resource envelope")
        b.run(c,"cpu",["lscpu"],30);b.run(c,"uname",["uname","-a"],15);b.run(c,"virt",["systemd-detect-virt"],15,(0,1))
        (c/"facts.json").write_text(json.dumps(facts(),indent=2)+"\n")
        b.run(c,"apt-update",["sudo","apt-get","update"],180)
        b.run(c,"install",["sudo","apt-get","install","-y","--no-install-recommends","libvulkan-dev","vulkan-tools","mesa-vulkan-drivers","glslang-tools"],240)
        b.run(c,"versions",["dpkg-query","-W","libvulkan-dev","vulkan-tools","mesa-vulkan-drivers","glslang-tools"],30)
    ready=b.case("census-setup",setup)=="PASS"
    def enumeration(c):
        require(ready,"setup failed");b.run(c,"enumerate",env+["vulkaninfo","--summary"],60)
        require("deviceType         = PHYSICAL_DEVICE_TYPE_CPU" in (c/"enumerate.log").read_text(),"expected CPU renderer")
        return "OBSERVED_ONLY"
    enumerated=b.case("enumeration",enumeration)=="OBSERVED_ONLY"
    def compile_all(c):
        require(ready,"setup failed")
        sources={"vert":HERE.parent/"batch-alloc-04/raster.vert","frag":HERE.parent/"batch-alloc-06/stage.frag","c":HERE/"stage.c"}
        for k in ("vert","frag"):
            b.run(c,k,["glslangValidator","-V","--target-env","vulkan1.1",str(sources[k]),"-o",str(build/(k+".spv"))],60)
            shutil.copyfile(build/(k+".spv"),c/(k+".spv"))
        b.run(c,"compile",["cc","-O2","-std=c11","-Wall","-Wextra",str(sources["c"]),"-o",str(build/"doe"),"-lvulkan"],90)
        (c/"identity.json").write_text(json.dumps({"source":{k:hashlib.sha256(v.read_bytes()).hexdigest() for k,v in sources.items()},"executable_sha256":hashlib.sha256((build/"doe").read_bytes()).hexdigest()},indent=2)+"\n")
    compiled=b.case("build",compile_all)=="PASS"
    seed=20261223800+block;lanes=[8,9];random.Random(seed).shuffle(lanes)
    (b.out/"design.json").write_text(json.dumps({"block":block,"stratum":stratum,"lane_order":lanes,"seed":seed,"masks":masks,"run_id":os.environ.get("GITHUB_RUN_ID"),"run_attempt":os.environ.get("GITHUB_RUN_ATTEMPT"),"source":os.environ.get("GITHUB_SHA")},indent=2)+"\n")
    for lane in lanes:
        def experiment(c,lane=lane):
            require(enumerated and compiled,"setup failed")
            order=[];rng=random.Random(seed+100*lane)
            for _ in range(4):
                cells=CELLS[lane].copy();rng.shuffle(cells);order.append(cells)
            rows=[];meta={"lane":lane,"block":block,"stratum":stratum,"seed":seed+100*lane,"order":order,"rows":rows}
            (c/"rows.json").write_text(json.dumps(meta,indent=2)+"\n")
            for rnd,cells in enumerate(order):
                for pos,(side,draw,mode) in enumerate(cells):
                    key=f"r{rnd}-p{pos}-s{side}-d{draw}-{mode}";work=build/f"lane{lane}-{key}";work.mkdir()
                    mask=masks[mode]
                    cmd=env+["taskset","-c",",".join(map(str,mask)),str(build/"doe"),str(work),str(build/"vert.spv"),str(build/"frag.spv"),str(side),str(draw),"0","1"]
                    b.run(c,key,cmd,60);log=(c/(key+".log")).read_text()
                    require("VK_DEVICE name=llvmpipe" in log and "type=4" in log,"renderer")
                    aff=affinity(log,mask);times=[]
                    for line in log.splitlines():
                        if not line.startswith("DOE_PHASE "):continue
                        m=re.fullmatch(r"DOE_PHASE iteration=(\d+) phase=(warmup|measured) ns=(\d+) record=(\d+) submit=(\d+) wait=(\d+) mapcheck=(\d+) mismatches=(\d+) bytes=(\d+)",line);require(m is not None,"phase format")
                        i,phase,ns,record,submit,wait,mapcheck,mis,count=m.groups();i,ns,record,submit,wait,mapcheck,mis,count=map(int,(i,ns,record,submit,wait,mapcheck,mis,count))
                        require(i==len(times) and phase==("warmup" if i<2 else "measured") and ns>0 and ns==submit+wait and mis==0 and count==side*side*4,"sample correctness/accounting")
                        times.append(dict(i=i,phase=phase,ns=ns,record=record,submit=submit,wait=wait,mapcheck=mapcheck,mismatches=mis,bytes=count))
                    require(len(times)==5,"sample count")
                    raw=(work/"output.rgba").read_bytes();require(raw==pixels(side),"raw correctness")
                    dest=c/f"s{side}-d{draw}-{mode}.rgba"
                    if dest.exists():require(dest.read_bytes()==raw,"within-cell readback disagreement")
                    else:dest.write_bytes(raw)
                    rows.append(dict(round=rnd,position=pos,cell=[side,draw,mode],log=key+".log",samples=times,affinity=aff,raw_sha256=hashlib.sha256(raw).hexdigest()))
                    (c/"rows.json").write_text(json.dumps(meta,separators=(",",":"))+"\n");print("DOE_PROGRESS",block,stratum,lane,rnd,pos,flush=True)
            require(len(rows)==4*len(CELLS[lane]),"complete lane")
        b.case("doe-"+str(lane),experiment)
    def end(c):
        x=facts();(c/"facts.json").write_text(json.dumps(x,indent=2)+"\n");require(x["affinity"]==full,"parent affinity changed")
    b.case("census-end",end)
    return b.finish()
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--out",type=Path,required=True);p.add_argument("--block",type=int,required=True);p.add_argument("--stratum",required=True);a=p.parse_args()
    sys.exit(main(a.out,a.block,a.stratum))
