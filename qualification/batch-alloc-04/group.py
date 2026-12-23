"""One bounded public Vulkan shader-render reference; no external inputs."""
import argparse, hashlib, os, shutil, sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"batch-alloc-01"))
from batch import Batch, require

def oracle(name):
    red=bytes([255,0,0,255]);green=bytes([0,255,0,255])
    if name=="no_draw":return bytes([0,0,255,255])*256
    row=(red*8+green*8) if name=="checker" else (green*8+red*8)
    other=row[32:]+row[:32]
    return row*8+other*8
def verify(name,raw):
    require(raw==oracle(name),name+" independently computed pixel mismatch")
def main(out):
    b=Batch(out,"linux-vulkan-raster-reference")
    builddir=b.out.parent/("build-"+b.out.name)
    builddir.mkdir()
    temp=b.out.parent/("xdg-"+b.out.name);temp.mkdir(mode=0o700)
    env=["env","-u","VK_DRIVER_FILES","-u","VK_ADD_DRIVER_FILES","-u","VK_ICD_FILENAMES","XDG_RUNTIME_DIR="+str(temp)]
    def setup(c):
        b.run(c,"apt-update",["sudo","apt-get","update"],180)
        b.run(c,"install",["sudo","apt-get","install","-y","--no-install-recommends","libvulkan-dev","vulkan-tools","mesa-vulkan-drivers","glslang-tools"],240)
        b.run(c,"versions",["dpkg-query","-W","libvulkan-dev","vulkan-tools","mesa-vulkan-drivers","glslang-tools"],30)
    ready=b.case("setup",setup)=="PASS"
    def enumeration(c):
        if not ready:return "BLOCKED_SETUP"
        b.run(c,"enumerate",env+["vulkaninfo","--summary"],60)
        return "OBSERVED_ONLY"
    b.case("enumeration",enumeration)
    def build(c):
        if not ready:return "BLOCKED_SETUP"
        for stage in ("vert","frag"):
            b.run(c,stage,["glslangValidator","-V","--target-env","vulkan1.1",str(HERE/("raster."+stage)),"-o",str(builddir/(stage+".spv"))],60)
            shutil.copyfile(builddir/(stage+".spv"),c/(stage+".spv"))
        b.run(c,"compile",["cc","-O2","-std=c11","-Wall","-Wextra",str(HERE/"raster.c"),"-o",str(builddir/"raster"),"-lvulkan"],90)
        (c/"exe.sha256").write_text(hashlib.sha256((builddir/"raster").read_bytes()).hexdigest()+"\n")
    compiled=b.case("build",build)=="PASS"
    def render(c):
        if not compiled:return "BLOCKED_SETUP"
        b.run(c,"render",env+[str(builddir/"raster"),str(c),str(builddir/"vert.spv"),str(builddir/"frag.spv")],90)
        for name in ("no_draw","checker","inverse"):
            verify(name,(c/(name+".rgba")).read_bytes())
    rendered=b.case("raster",render)=="PASS"
    def check(c):
        if not rendered:return "BLOCKED_SETUP"
        for name in ("no_draw","checker","inverse"):
            raw=(b.out/"raster"/(name+".rgba")).read_bytes()
            verify(name,raw)
            bad=bytearray(raw);bad[128]^=1
            try:verify(name,bytes(bad))
            except ValueError:pass
            else:raise ValueError("verifier accepted corrupted "+name)
        (c/"control.log").write_text("3 literal pixel comparisons PASS; 3 one-byte corruptions rejected\n")
    b.case("independent-pixel-oracle",check)
    return b.finish()
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    sys.exit(main(a.out))
