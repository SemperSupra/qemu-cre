"""Fixed standalone app API qualification. Each case is isolated; no external inputs."""
import os, shutil, subprocess, sys
from pathlib import Path
import argparse, json

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"batch-alloc-01"))
from batch import Batch, require

def actual_vulkan(b,is_mac):
    paths={}
    tmp=b.out.parent/("xdg-"+b.out.name)
    tmp.mkdir(mode=0o700,exist_ok=False)
    env=["env","-u","VK_ICD_FILENAMES","-u","VK_ADD_DRIVER_FILES","-u","VK_DRIVER_FILES","XDG_RUNTIME_DIR="+str(tmp)]
    def prefix(formula):
        return Path(subprocess.check_output(["brew","--prefix",formula],text=True,timeout=30).strip())
    def setup(c):
        if is_mac:
            b.run(c,"install",["env","HOMEBREW_NO_AUTO_UPDATE=1","HOMEBREW_NO_ANALYTICS=1",
                "brew","install","--force-bottle","vulkan-tools"],360)
            b.run(c,"versions",["brew","list","--versions","vulkan-tools","molten-vk","vulkan-loader","vulkan-headers"],30)
            icd=prefix("molten-vk")/"share/vulkan/icd.d/MoltenVK_icd.json"
            require(icd.is_file(),"known real MoltenVK ICD unavailable")
            paths["info"]=prefix("vulkan-tools")/"bin/vulkaninfo"
            paths["flags"]=["-I"+str(prefix("vulkan-headers")/"include"),"-L"+str(prefix("vulkan-loader")/"lib"),
                            "-Wl,-rpath,"+str(prefix("vulkan-loader")/"lib"),"-lvulkan"]
            paths["env"]=env+["VK_DRIVER_FILES="+str(icd)]
        else:
            b.run(c,"apt-update",["sudo","apt-get","update"],180)
            b.run(c,"install",["sudo","apt-get","install","-y","--no-install-recommends","libvulkan-dev","vulkan-tools","mesa-vulkan-drivers"],240)
            b.run(c,"versions",["dpkg-query","-W","libvulkan-dev","vulkan-tools","mesa-vulkan-drivers"],30)
            paths["info"]=shutil.which("vulkaninfo")
            paths["flags"]=["-lvulkan"];paths["env"]=env
        require(paths["info"] is not None,"vulkaninfo unavailable")
    ready=b.case("vulkan-setup",setup)=="PASS"
    def enumeration(c):
        if not ready:return "BLOCKED_SETUP"
        b.run(c,"enumerate",paths["env"]+[str(paths["info"]),"--summary"],60)
        return "OBSERVED_ONLY"
    b.case("vulkan-enumerate",enumeration)
    def clear(c):
        if not ready:return "BLOCKED_SETUP"
        exe=c/"vk"
        b.run(c,"compile",["cc","-O2","-std=c11","-Wall","-Wextra",str(HERE/"vk.c"),"-o",str(exe)]+paths["flags"],90)
        b.run(c,"clear",paths["env"]+[str(exe),str(c)],90)
        raw_expected(c,"vk_red","vk_green");exe.unlink()
    b.case("vulkan-clear",clear)

def raw_expected(c,red,green):
    for name,pixel in [(red,bytes([255,0,0,255])),(green,bytes([0,255,0,255]))]:
        require((c/(name+".rgba")).read_bytes()==pixel*256,name+" raw mismatch")

def apple(b):
    def metal(c):
        exe=c/"metal"
        b.run(c,"compile",["xcrun","swiftc",str(HERE.parent/"batch-alloc-01/metal.swift"),"-framework","Metal","-o",str(exe)],120)
        b.run(c,"draw",[str(exe),str(c)],120)
        raw_expected(c,"fs_red","fs_green");exe.unlink()
    b.case("metal-raw",metal)
    venv=b.out.parent/("mlx-venv-"+b.out.name);py=venv/"bin/python"
    def setup(c):
        b.run(c,"venv",[sys.executable,"-m","venv",str(venv)],60)
        b.run(c,"python",[str(py),"--version"],15)
        b.run(c,"install",[str(py),"-m","pip","install","--only-binary=:all:","mlx==0.32.4"],180)
        b.run(c,"versions",[str(py),"-m","pip","freeze"],30)
    ready=b.case("mlx-setup",setup)=="PASS"
    def parity(c):
        if not ready:return "BLOCKED_SETUP"
        b.run(c,"parity",[str(py),str(HERE/"mlx_smoke.py")],90)
        rec=json.loads((c/"parity.log").read_text())
        require(rec["arch"]=="arm64" and rec["mlx"]=="0.32.4" and rec["array_items"]==4096,"MLX identity")
        require([(v["case"],v["expected"],v["python"],v["mlx_cpu"],v["mlx_gpu"]) for v in rec["cases"]]==
                [("equal",0,0,0,0),("one",1,1,1,1),("two",2,2,2,2)],"MLX cases")
        require(all("gpu" in v["gpu_device"].lower() and "cpu" in v["cpu_device"].lower() for v in rec["cases"]),"device")
    b.case("mlx-parity",parity)
    actual_vulkan(b,True)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--mode",choices=["mac-apigpu-group","linux-vulkan-group"],required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    b=Batch(a.out,a.mode)
    if a.mode=="mac-apigpu-group":apple(b)
    else:actual_vulkan(b,False)
    sys.exit(b.finish())
