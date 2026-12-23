"""Grouped, preregistered ordinary CPU Vulkan DOE lanes; no target or host changes."""
import argparse, hashlib, json, os, platform, random, re, shutil, subprocess, sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"batch-alloc-01"))
from batch import Batch, require
CELLS={6:[(64,1,0,1)]+[(s,d,0,1) for s in (96,192) for d in (2,6)],
       7:[(s,d,0,1) for s in (64,256) for d in (0,1,8)]}
def raw_oracle(side,rounds,draws):
    if draws==0:return bytes([0,0,255,255])*side*side
    r=b"\xff\0\0\xff";g=b"\0\xff\0\xff"
    if rounds==0:
        row=r*(side//2)+g*(side//2);alt=g*(side//2)+r*(side//2)
        return row*(side//2)+alt*(side//2)
    result=bytearray()
    for x in range(side*side):
        v=x
        for _ in range(rounds):
            v=(v*1664525+1013904223)&0xffffffff;v^=v>>13
        result.extend(r if v&1==0 else g)
    return bytes(result)
def census(c,b):
    if platform.system()=="Darwin":
        b.run(c,"cpu",["sysctl","-n","machdep.cpu.brand_string"],30)
        b.run(c,"uname",["uname","-a"],15)
        b.run(c,"gpu",["system_profiler","SPDisplaysDataType"],60)
        b.run(c,"memory",["sysctl","hw.ncpu","hw.memsize"],30)
        (c/"facts.json").write_text(json.dumps({"arch":platform.machine(),"logical_cpu":os.cpu_count(),"python":platform.python_version()},indent=2)+"\n")
        return
    b.run(c,"cpu",["lscpu"],30)
    b.run(c,"uname",["uname","-a"],15)
    b.run(c,"virt",["systemd-detect-virt"],15,(0,1))
    facts={"arch":platform.machine(),"python":platform.python_version(),"logical_cpu":os.cpu_count(),
           "affinity":sorted(os.sched_getaffinity(0)) if hasattr(os,"sched_getaffinity") else None}
    for path in ("/sys/fs/cgroup/cpu.max","/sys/fs/cgroup/memory.max","/sys/fs/cgroup/cpuset.cpus.effective","/proc/loadavg"):
        p=Path(path);facts[path]=p.read_text().strip() if p.is_file() else None
    (c/"facts.json").write_text(json.dumps(facts,indent=2)+"\n")
    b.run(c,"apt-update",["sudo","apt-get","update"],180)
    b.run(c,"install",["sudo","apt-get","install","-y","--no-install-recommends","libvulkan-dev","vulkan-tools","mesa-vulkan-drivers","glslang-tools"],240)
    b.run(c,"versions",["dpkg-query","-W","libvulkan-dev","vulkan-tools","mesa-vulkan-drivers","glslang-tools"],30)
def main(out,block,suite,stratum):
    require(suite=="validation" and stratum in ("x86","arm","mac"),"suite")
    require(1<=block<=(4 if stratum=="mac" else 8),"block")
    b=Batch(out,"ordinary-render-validation")
    build=b.out.parent/("build-"+b.out.name);build.mkdir()
    temp=b.out.parent/("xdg-"+b.out.name);temp.mkdir(mode=0o700)
    env=["env","-u","VK_DRIVER_FILES","-u","VK_ADD_DRIVER_FILES","-u","VK_ICD_FILENAMES","XDG_RUNTIME_DIR="+str(temp)]
    flags=["-lvulkan"];info="vulkaninfo"
    ready=b.case("census-setup",lambda c:census(c,b))=="PASS"
    def prefix(formula):
        return Path(subprocess.check_output(["brew","--prefix",formula],text=True,timeout=30).strip()).resolve()
    def mac_setup(c):
        nonlocal info,flags,env
        b.run(c,"install",["env","HOMEBREW_NO_AUTO_UPDATE=1","HOMEBREW_NO_ANALYTICS=1","brew","install","--force-bottle","vulkan-tools","glslang"],360)
        b.run(c,"versions",["brew","list","--versions","vulkan-tools","molten-vk","vulkan-loader","vulkan-headers","glslang"],30)
        mvk=prefix("molten-vk");icd=mvk/"etc/vulkan/icd.d/MoltenVK_icd.json"
        j=json.loads(icd.read_text());lib=Path(j["ICD"]["library_path"])
        if not lib.is_absolute():lib=(icd.parent/lib).resolve()
        expected=(mvk/"lib/libMoltenVK.dylib").resolve()
        require(lib.resolve()==expected and expected.is_file(),"manifest package identity")
        (c/"manifest.json").write_text(json.dumps({"manifest":str(icd),"library":str(expected),"json":j},indent=2)+"\n")
        loader=prefix("vulkan-loader");headers=prefix("vulkan-headers")
        info=str(prefix("vulkan-tools")/"bin/vulkaninfo")
        flags=["-I"+str(headers/"include"),"-L"+str(loader/"lib"),"-Wl,-rpath,"+str(loader/"lib"),"-lvulkan"]
        env=env+["VK_DRIVER_FILES="+str(icd)]
    if stratum=="mac":
        ready=(b.case("mac-setup",mac_setup)=="PASS") and ready
    def enumeration(c):
        require(ready,"setup failed")
        b.run(c,"enumerate",env+[info,"--summary"],60)
        log=(c/"enumerate.log").read_text()
        require(("Apple Paravirtual" in log if stratum=="mac" else "deviceType         = PHYSICAL_DEVICE_TYPE_CPU" in log),"expected renderer")
        return "OBSERVED_ONLY"
    enumerated=b.case("enumeration",enumeration)=="OBSERVED_ONLY"
    def compile_all(c):
        require(ready,"setup failed")
        src=HERE/"stage.c";frag=HERE.parent/"batch-alloc-06/stage.frag"
        b.run(c,"vert",["glslangValidator","-V","--target-env","vulkan1.1",str(HERE.parent/"batch-alloc-04/raster.vert"),"-o",str(build/"vert.spv")],60)
        b.run(c,"frag",["glslangValidator","-V","--target-env","vulkan1.1",str(frag),"-o",str(build/"frag.spv")],60)
        b.run(c,"compile",["cc","-O2","-std=c11","-Wall","-Wextra",str(src),"-o",str(build/"doe")]+flags,90)
        for f in ("vert.spv","frag.spv"):shutil.copyfile(build/f,c/f)
        (c/"exe.sha256").write_text(hashlib.sha256((build/"doe").read_bytes()).hexdigest()+"\n")
    compiled=b.case("build",compile_all)=="PASS"
    seed=20261223700+block
    lanes=[6,7]
    random.Random(seed).shuffle(lanes)
    (b.out/"design.json").write_text(json.dumps({"block":block,"stratum":stratum,"suite":suite,"lane_order":lanes,"seed":seed,"run_id":os.environ.get("GITHUB_RUN_ID"),"run_attempt":os.environ.get("GITHUB_RUN_ATTEMPT")},indent=2)+"\n")
    for lane in lanes:
        def experiment(c,lane=lane):
            require(enumerated and compiled,"setup failed")
            require(platform.machine()=={"arm":"aarch64","x86":"x86_64","mac":"arm64"}[stratum],"arch")
            rng=random.Random(seed+100*lane)
            order=[]
            for _ in range(6 if lane==5 else 4):
                cells=CELLS[lane].copy();rng.shuffle(cells);order.append(cells)
            rows=[];meta={"lane":lane,"block":block,"stratum":stratum,"seed":seed+100*lane,"order":order,"rows":rows}
            (c/"rows.json").write_text(json.dumps(meta,indent=2)+"\n")
            for rnd,cells in enumerate(order):
                for pos,(side,draws,rounds,copies) in enumerate(cells):
                    key=f"r{rnd}-p{pos}-s{side}-d{draws}-a{rounds}-c{copies}"
                    work=build/f"lane{lane}-{key}";work.mkdir()
                    cmd=env+[str(build/"doe"),str(work),str(build/"vert.spv"),str(build/"frag.spv"),str(side),str(draws)]
                    if lane!=5:cmd += [str(rounds),str(copies)]
                    b.run(c,key,cmd,60)
                    log=(c/(key+".log")).read_text()
                    require(("VK_DEVICE name=Apple Paravirtual" in log if stratum=="mac" else "VK_DEVICE name=llvmpipe" in log and "type=4" in log),"renderer")
                    times=[]
                    for line in log.splitlines():
                        if lane==5 and line.startswith("DOE_SAMPLE "):
                            m=re.fullmatch(r"DOE_SAMPLE iteration=(\d+) phase=(warmup|measured) ns=(\d+) mismatches=(\d+) bytes=(\d+)",line);require(m is not None,"sample format")
                            i,phase,ns,mis,count=m.groups();i,ns,mis,count=map(int,(i,ns,mis,count))
                            rec=dict(i=i,phase=phase,ns=ns,mismatches=mis,bytes=count)
                        elif lane!=5 and line.startswith("DOE_PHASE "):
                            m=re.fullmatch(r"DOE_PHASE iteration=(\d+) phase=(warmup|measured) ns=(\d+) record=(\d+) submit=(\d+) wait=(\d+) mapcheck=(\d+) mismatches=(\d+) bytes=(\d+)",line);require(m is not None,"phase format")
                            i,phase,ns,record,submit,wait,mapcheck,mis,count=m.groups();i,ns,record,submit,wait,mapcheck,mis,count=map(int,(i,ns,record,submit,wait,mapcheck,mis,count))
                            require(ns==submit+wait,"phase accounting")
                            rec=dict(i=i,phase=phase,ns=ns,record=record,submit=submit,wait=wait,mapcheck=mapcheck,mismatches=mis,bytes=count)
                        else:continue
                        require(rec["i"]==len(times) and rec["phase"]==("warmup" if rec["i"]<2 else "measured") and rec["ns"]>0 and rec["mismatches"]==0 and rec["bytes"]==side*side*4,"sample correctness")
                        times.append(rec)
                    require(len(times)==(7 if lane==5 else 5),"sample count")
                    raw=(work/"output.rgba").read_bytes();require(raw==raw_oracle(side,rounds,draws),"independent raw mismatch")
                    dest=c/f"s{side}-d{draws}-a{rounds}-c{copies}.rgba"
                    if dest.exists():require(dest.read_bytes()==raw,"within-cell readback disagreement")
                    else:dest.write_bytes(raw)
                    rows.append(dict(round=rnd,position=pos,cell=[side,draws,rounds,copies],log=key+".log",samples=times,raw_sha256=hashlib.sha256(raw).hexdigest()))
                    (c/"rows.json").write_text(json.dumps(meta,separators=(",",":"))+"\n")
                    print("DOE_PROGRESS",block,stratum,lane,rnd,pos,flush=True)
            require(len(rows)==len(order)*len(CELLS[lane]),"complete lane")
        b.case("doe-"+str(lane),experiment)
    return b.finish()
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--out",type=Path,required=True);p.add_argument("--block",type=int,required=True);p.add_argument("--suite",required=True);p.add_argument("--stratum",required=True);a=p.parse_args()
    sys.exit(main(a.out,a.block,a.suite,a.stratum))
