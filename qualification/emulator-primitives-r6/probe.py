#!/usr/bin/env python3
"""Native model differential measurements. Original public synthetic fixture."""
import argparse,hashlib,json,os,re,struct,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"emulator-primitives-r5"))
from native import Native, need
def sha(data): return hashlib.sha256(data).hexdigest()

def timer(board):
    def run(reset):
        with Native(board,"qtest",["-m","1G"]) as q:
            b=0x3f003000;ic=0x3f00b200
            need(q.qmp("query-status")["running"],"virtual clock not running")
            q.w(ic+0x10,6)
            now=q.r(b+4);q.w(b+0x10,(now+10)&0xffffffff);q.w(b+0x14,(now+20)&0xffffffff)
            compare=[(q.r(b+0x10)-now)&0xffffffff,(q.r(b+0x14)-now)&0xffffffff]
            q.step(9000);before=[q.r(b)&6,q.r(ic+4)&6]
            q.step(1000);first=[q.r(b)&6,q.r(ic+4)&6]
            q.step(4000)
            if reset:q.reset();q.w(ic+0x10,6)
            else: q.qmp("query-status")
            immediate=[q.r(b)&6,q.r(ic+4)&6]
            q.step(6000);old=[q.r(b)&6,q.r(ic+4)&6]
            q.w(b,6);ack=[q.r(b)&6,q.r(ic+4)&6]
            now=q.r(b+4);q.w(b+0x10,(now+10)&0xffffffff)
            q.step(9000);fresh_before=[q.r(b)&6,q.r(ic+4)&6]
            q.step(1000);fresh=[q.r(b)&6,q.r(ic+4)&6]
            q.w(b,2);fresh_ack=[q.r(b)&6,q.r(ic+4)&6]
            out={"compare":compare,"before":before,"first":first,"immediate":immediate,"old":old,"ack":ack,"fresh_before":fresh_before,"fresh":fresh,"fresh_ack":fresh_ack,"reset":reset,"version":q.version,"binary_sha256":q.binary_sha}
        out["retired"]=q.retired;return out
    return {"board":board,"sham":run(False),"reset":run(True)}

def gpu():
    with Native("virt","tcg",["-cpu","cortex-a57","-m","128M","-global","virtio-mmio.force-legacy=false","-device","virtio-gpu-device,id=gpu0"]) as q:
        regs=[a for a in range(0x0a000000,0x0a004000,0x200) if q.r(a)==0x74726976 and q.r(a+8)==16]
        need(len(regs)==1,"one virtio-gpu device");b=regs[0]
        def w(o,v): q.w(b+o,v)
        def r(o): return q.r(b+o)
        need(r(4)==2,"modern virtio")
        w(0x70,0);w(0x70,1);w(0x70,3);w(0x14,1);need(r(0x10)&1,"VERSION_1")
        w(0x24,0);w(0x20,0);w(0x24,1);w(0x20,1);w(0x70,11);need(r(0x70)&8,"feature accepted")
        desc,avail,used,request,response,backing=[0x40010000+i*0x1000 for i in range(6)]
        w(0x30,0);need(r(0x34)>=8,"queue size");w(0x38,8)
        for off,addr in [(0x80,desc),(0x90,avail),(0xa0,used)]:w(off,addr);w(off+4,0)
        q.put(avail,bytes(64));q.put(used,bytes(80));w(0x44,1);w(0x70,15)
        rows=[]
        def cmd(label,op,payload):
            i=len(rows);fence=0x1300+i
            data=struct.pack("<IIQII",op,1,fence,0,0)+payload
            q.put(request,data);q.put(response,bytes(128))
            q.put(desc,struct.pack("<QIHHQIHH",request,len(data),1,1,response,128,2,0))
            q.put(avail+4+2*(i%8),struct.pack("<H",0));q.put(avail+2,struct.pack("<H",i+1));w(0x50,0)
            deadline=time.monotonic()+3
            while struct.unpack("<H",q.get(used+2,2))[0]!=i+1:
                need(time.monotonic()<deadline,"GPU used ring timeout")
                time.sleep(.005)
            raw=q.get(response,24);other=q.dump(response,24)
            rtype,flags,gotfence,ctx,pad=struct.unpack("<IIQII",raw)
            elemid,usedlen=struct.unpack("<II",q.get(used+4+8*(i%8),8))
            rows.append({"label":label,"response":rtype,"fence":gotfence,"flags":flags,"used_id":elemid,"used_len":usedlen,"used_index":i+1,"cross_equal":raw==other})
            w(0x64,1)
        def attach(label,data):
            q.put(backing,data)
            cmd(label,0x106,struct.pack("<IIQII",7,1,backing,len(data),0))
        def transfer(label,offset=0):
            cmd(label,0x105,struct.pack("<IIIIQII",0,0,16,16,offset,7,0))
        def flush(label):
            cmd(label,0x104,struct.pack("<IIIIII",0,0,16,16,7,0))
        def detach(label):
            cmd(label,0x107,struct.pack("<II",7,0))
        def frame(label):
            f=q.path/(label+".ppm")
            q.qmp("screendump",{"filename":str(f)})
            raw=f.read_bytes();m=re.match(rb"P6\s+(\d+)\s+(\d+)\s+255\n",raw)
            need(m is not None,"PPM framing")
            pix=raw[m.end():];width,height=map(int,m.groups())
            need(len(pix)==width*height*3,"PPM size")
            return {"width":width,"height":height,"rgb_sha256":sha(pix),"red":sum(pix[i:i+3]==b"\xff\0\0" for i in range(0,len(pix),3)),"green":sum(pix[i:i+3]==b"\0\xff\0" for i in range(0,len(pix),3)),"blue":sum(pix[i:i+3]==b"\0\0\xff" for i in range(0,len(pix),3)),"rgb_hex":pix.hex()}
        cmd("create",0x101,struct.pack("<IIII",7,1,16,16))
        attach("attach-full-red",bytes([0,0,255,255])*256);transfer("transfer-full-red")
        cmd("scanout",0x103,struct.pack("<IIIIII",0,0,16,16,0,7));flush("flush-red")
        initial=frame("red")
        detach("detach-red")
        attach("attach-short-blue",bytes([255,0,0,255])*16);transfer("transfer-short-blue");flush("flush-after-short")
        after=frame("short")
        detach("detach-short")
        attach("attach-full-green",bytes([0,255,0,255])*256);transfer("transfer-full-green");flush("flush-green")
        recovered=frame("green")
        # Benign offset outside the attached buffer, no external memory access.
        transfer("transfer-offset-end",1024);flush("flush-after-offset")
        offset=frame("offset")
        cmd("disable-scanout",0x103,struct.pack("<IIIIII",0,0,0,0,0,0));detach("detach-green")
        cmd("unref",0x102,struct.pack("<II",7,0));w(0x70,0)
        out={"commands":rows,"initial":initial,"after_short":after,"recovered":recovered,"after_offset":offset,"status_reset":r(0x70),"version":q.version,"binary_sha256":q.binary_sha}
    out["retired"]=q.retired;return out

def main():
    p=argparse.ArgumentParser();p.add_argument("cell",choices=["timer-pi2","timer-pi3","gpu-backing"]);p.add_argument("variant",choices=["stock","candidate"]);p.add_argument("--out",required=True);a=p.parse_args()
    s=gpu() if a.cell=="gpu-backing" else timer("raspi2b" if a.cell.endswith("pi2") else "raspi3b")
    d={"schema":1,"cell":a.cell,"variant":a.variant,"head":os.environ.get("GITHUB_SHA","local"),"scope":"public-source-model-only","source_sha256":sha(Path(__file__).read_bytes()),"subject":s}
    Path(a.out).write_text(json.dumps(d,sort_keys=True,indent=2)+"\n")
    print(json.dumps(d,sort_keys=True))
if __name__=="__main__":main()
