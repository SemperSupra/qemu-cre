"""Observe process-owned Mesa thread knob and affinity behavior, not performance."""
import argparse,hashlib,json,os,platform,random,re,shutil,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"batch-alloc-01"))
from batch import Batch, require
CELLS=[(n,m) for n in (0,1,4) for m in ("full","single")]
def main(out,block,st):
    require(st in ("x86","arm") and block in (1,2),"block")
    b=Batch(out,"ordinary-resource-trace")
    full=sorted(os.sched_getaffinity(0));single=[full[(block-1)%len(full)]];masks={"full":full,"single":single}
    build=b.out.parent/("build-"+b.out.name);build.mkdir();temp=b.out.parent/("xdg-"+b.out.name);temp.mkdir(mode=0o700)
    env=["env","-u","VK_DRIVER_FILES","-u","VK_ADD_DRIVER_FILES","-u","VK_ICD_FILENAMES","-u","LP_NO_RAST","XDG_RUNTIME_DIR="+str(temp)]
    def setup(c):
        require(len(full)>=2 and platform.machine()=={"x86":"x86_64","arm":"aarch64"}[st],"envelope")
        b.run(c,"cpu",["lscpu"],30);b.run(c,"virt",["systemd-detect-virt"],15,(0,1));b.run(c,"uname",["uname","-a"],15)
        b.run(c,"apt-update",["sudo","apt-get","update"],180)
        b.run(c,"install",["sudo","apt-get","install","-y","--no-install-recommends","libvulkan-dev","vulkan-tools","mesa-vulkan-drivers","glslang-tools","strace"],240)
        b.run(c,"versions",["dpkg-query","-W","libvulkan-dev","vulkan-tools","mesa-vulkan-drivers","glslang-tools","strace"],30)
        b.run(c,"enumerate",env+["vulkaninfo","--summary"],60)
        require("deviceType         = PHYSICAL_DEVICE_TYPE_CPU" in (c/"enumerate.log").read_text(),"CPU renderer")
        src={"vert":HERE.parent/"batch-alloc-04/raster.vert","frag":HERE.parent/"batch-alloc-06/stage.frag","c":HERE.parent/"batch-alloc-08/stage.c"}
        for k in ("vert","frag"):b.run(c,k,["glslangValidator","-V","--target-env","vulkan1.1",str(src[k]),"-o",str(build/(k+".spv"))],60);shutil.copyfile(build/(k+".spv"),c/(k+".spv"))
        b.run(c,"compile",["cc","-O2","-std=c11","-Wall","-Wextra",str(src["c"]),"-o",str(build/"render"),"-lvulkan"],90)
        (c/"identity.json").write_text(json.dumps({"source":{k:hashlib.sha256(v.read_bytes()).hexdigest() for k,v in src.items()},"executable_sha256":hashlib.sha256((build/"render").read_bytes()).hexdigest()},indent=2)+"\n")
    ready=b.case("setup",setup)=="PASS"
    seed=20261223900+block;rng=random.Random(seed)
    order=[]
    for _ in range(2):
        cells=CELLS.copy();rng.shuffle(cells);order.append(cells)
    (b.out/"design.json").write_text(json.dumps({"block":block,"stratum":st,"seed":seed,"masks":masks,"order":order,"run":os.environ.get("GITHUB_RUN_ID"),"attempt":os.environ.get("GITHUB_RUN_ATTEMPT"),"source":os.environ.get("GITHUB_SHA")},indent=2)+"\n")
    def cells(c):
        require(ready,"setup incomplete")
        rows=[]
        for rnd,conditions in enumerate(order):
            for pos,(n,mode) in enumerate(conditions):
                key=f"r{rnd}-p{pos}-n{n}-{mode}";work=build/key;work.mkdir()
                mask=masks[mode]
                cmd=env+["LP_NUM_THREADS="+str(n),"taskset","-c",",".join(map(str,mask)),"strace","-f","-qq","-e","trace=sched_setaffinity","-o",str(c/(key+".trace")),str(build/"render"),str(work),str(build/"vert.spv"),str(build/"frag.spv"),"256","8","0","1"]
                rc=b.run(c,key,cmd,60,(0,1))
                log=(c/(key+".log")).read_text();trace=(c/(key+".trace")).read_text()
                require("VK_DEVICE name=llvmpipe" in log and "type=4" in log,"actual renderer")
                snapshots=[]
                for l in log.splitlines():
                    if l.startswith("DOE_AFFINITY "):
                        t=dict(v.split("=",1) for v in l.split()[1:]);snapshots.append(t)
                require(len(snapshots)>=2 and snapshots[0]["stage"]=="start" and snapshots[1]["stage"]=="ready","actual thread snapshots")
                for t in snapshots:require(list(map(int,t["main"].split(",")))==mask,"main treatment")
                rawsha=None
                if rc==0:
                    require([t["stage"] for t in snapshots]==["start","ready","end"] and all(t["escaped"]=="0" and list(map(int,t["union"].split(",")))==mask for t in snapshots),"scope mask")
                    raw=(work/"output.rgba").read_bytes();r=bytes([255,0,0,255]);g=bytes([0,255,0,255]);expected=(r*128+g*128)*128+(g*128+r*128)*128
                    require(raw==expected,"raw pixels")
                    (c/(key+".rgba")).write_bytes(raw);rawsha=hashlib.sha256(raw).hexdigest();status="RENDER_EXACT_MASK_SNAPSHOTS"
                else:
                    require(mode=="single" and "worker mask outside requested process treatment" in log and "DOE_PHASE " not in log and len(snapshots)==2 and int(snapshots[1]["escaped"])>0,"not classified resource negative")
                    require(not (work/"output.rgba").exists(),"unexpected raw after abort")
                    status="ESCAPE_BEFORE_TIMING"
                successful=[l for l in trace.splitlines() if "sched_setaffinity(" in l and re.search(r"= 0\s*$",l)]
                rows.append(dict(round=rnd,position=pos,knob=n,mode=mode,rc=rc,status=status,snapshots=snapshots,trace_successful_calls=successful,raw_sha256=rawsha))
                (c/"rows.json").write_text(json.dumps(rows,indent=2)+"\n")
        require(len(rows)==12 and all(v["status"]=="RENDER_EXACT_MASK_SNAPSHOTS" for v in rows if v["mode"]=="full"),"full controls")
    b.case("trace-cells",cells)
    return b.finish()
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--out",type=Path,required=True);p.add_argument("--block",type=int,required=True);p.add_argument("--stratum",required=True);a=p.parse_args();sys.exit(main(a.out,a.block,a.stratum))
