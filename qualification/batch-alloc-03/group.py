"""One bounded Mac allocation: independent native app Vulkan and matrix cases."""
import argparse, importlib.metadata, json, os, platform, subprocess, sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"batch-alloc-01"))
from batch import Batch, require

def matrix():
    import mlx.core as mx
    require(platform.machine()=="arm64","expected ARM64")
    require(importlib.metadata.version("mlx")=="0.32.4","MLX version")
    a=[[((i+2*j)%7)-3 for j in range(8)] for i in range(8)]
    b=[[((3*i+j)%5)-2 for j in range(8)] for i in range(8)]
    expected=[[sum(a[i][k]*b[k][j] for k in range(8)) for j in range(8)] for i in range(8)]
    results={}
    for label,dev in [("cpu",mx.cpu),("gpu",mx.gpu)]:
        mx.set_default_device(dev)
        require(label in str(mx.default_device()).lower(),"device")
        y=mx.matmul(mx.array(a,dtype=mx.float32),mx.array(b,dtype=mx.float32))
        mx.eval(y);out=y.tolist()
        require(out==expected,label+" mismatch")
        results[label]={"device":str(mx.default_device()),"values":out}
    print(json.dumps({"schema":"ordinary-mlx-matrix-v1","mlx":importlib.metadata.version("mlx"),
                      "arch":platform.machine(),"a":a,"b":b,"expected":expected,"results":results},sort_keys=True))

def run(out):
    b=Batch(out,"mac-vulkan-mlx-matrix")
    venv=b.out.parent/("mlx-venv-"+b.out.name);py=venv/"bin/python"
    def msetup(c):
        b.run(c,"venv",[sys.executable,"-m","venv",str(venv)],60)
        b.run(c,"install",[str(py),"-m","pip","install","--only-binary=:all:","mlx==0.32.4"],180)
        b.run(c,"versions",[str(py),"-m","pip","freeze"],30)
    mready=b.case("mlx-setup",msetup)=="PASS"
    def mcase(c):
        if not mready:return "BLOCKED_SETUP"
        b.run(c,"matrix",[str(py),str(__file__),"--matrix"],90)
        j=json.loads((c/"matrix.log").read_text())
        require(j["arch"]=="arm64" and j["mlx"]=="0.32.4","identity")
        require(j["results"]["cpu"]["values"]==j["results"]["gpu"]["values"]==j["expected"],"matrix result")
    b.case("mlx-matrix",mcase)
    cfg={}
    def prefix(formula):
        return Path(subprocess.check_output(["brew","--prefix",formula],text=True,timeout=30).strip()).resolve()
    def setup(c):
        b.run(c,"install",["env","HOMEBREW_NO_AUTO_UPDATE=1","HOMEBREW_NO_ANALYTICS=1",
                           "brew","install","--force-bottle","vulkan-tools"],360)
        b.run(c,"versions",["brew","list","--versions","vulkan-tools","molten-vk","vulkan-loader","vulkan-headers"],30)
        b.run(c,"inventory",["brew","list","--verbose","molten-vk"],30)
        # Upstream formula installs its real manifest under etc/vulkan/icd.d, not share.
        mvk=prefix("molten-vk")
        icd=mvk/"etc/vulkan/icd.d/MoltenVK_icd.json"
        require(icd.is_file(),"real formula manifest absent")
        j=json.loads(icd.read_text());lib=Path(j["ICD"]["library_path"])
        if not lib.is_absolute():lib=(icd.parent/lib).resolve()
        expected=(mvk/"lib/libMoltenVK.dylib").resolve()
        require(lib.resolve()==expected and expected.is_file(),"manifest does not name package MoltenVK dylib")
        (c/"manifest.json").write_text(json.dumps({"manifest":str(icd),"library":str(expected),"json":j},indent=2)+"\n")
        loader=prefix("vulkan-loader");headers=prefix("vulkan-headers")
        cfg.update(info=str(prefix("vulkan-tools")/"bin/vulkaninfo"),flags=["-I"+str(headers/"include"),"-L"+str(loader/"lib"),"-Wl,-rpath,"+str(loader/"lib"),"-lvulkan"],
                   env=["env","-u","VK_ICD_FILENAMES","-u","VK_ADD_DRIVER_FILES","-u","VK_DRIVER_FILES","VK_DRIVER_FILES="+str(icd)])
    ready=b.case("vulkan-setup",setup)=="PASS"
    def enumerate_vk(c):
        if not ready:return "BLOCKED_SETUP"
        b.run(c,"enumerate",cfg["env"]+[cfg["info"],"--summary"],60)
        return "OBSERVED_ONLY"
    b.case("vulkan-enumerate",enumerate_vk)
    def clear(c):
        if not ready:return "BLOCKED_SETUP"
        exe=c/"vk"
        b.run(c,"compile",["cc","-O2","-std=c11","-Wall","-Wextra",str(HERE.parent/"batch-alloc-02/vk.c"),"-o",str(exe)]+cfg["flags"],90)
        b.run(c,"clear",cfg["env"]+[str(exe),str(c)],90)
        for color,p in [("red",bytes([255,0,0,255])),("green",bytes([0,255,0,255]))]:
            require((c/("vk_"+color+".rgba")).read_bytes()==p*256,color)
        exe.unlink()
    b.case("vulkan-clear",clear)
    return b.finish()
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--out",type=Path);p.add_argument("--matrix",action="store_true");a=p.parse_args()
    if a.matrix:matrix()
    else:
        require(a.out is not None,"out required")
        sys.exit(run(a.out))
