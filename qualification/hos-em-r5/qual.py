#!/usr/bin/env python3
"""HOS EM-R5 consumer of a pinned, actual generic QEMU rendering receipt.
No live interception, GPU fence, physical address or migration claims."""
import argparse, copy, gzip, hashlib, json, zipfile
from pathlib import Path, PurePosixPath

ARCHIVE_SHA="9ff3e83bca11810b8b388e15bd50cb7f26fc6d50c8c7a76cd1f006eb6c8050f5"
ARCHIVE_SIZE=150157
HEAD="83bd9ce2138c268cbd0adaf12841d55fc6a44b5e"
BUNDLE_SHA="d291733961df765d066fa8e9e357e2b3130dd3a272661051f9198310bc9cce62"
TYPES={"plain":"virtio-gpu-pci","rutabaga":"virtio-gpu-rutabaga-pci"}
COLORS=((0xff0000,0x00ff00,0x0000ff,0xffffff),(0x00ffff,0xff00ff,0xffff00,0),
        (0x0000ff,0xffffff,0xff0000,0x00ff00),(0xffff00,0,0x00ffff,0xff00ff))

def need(ok,reason):
    if not ok: raise ValueError(reason)
def sha(b): return hashlib.sha256(b).hexdigest()
def canon(obj): return json.dumps(obj,sort_keys=True,separators=(",",":")).encode()
def seal(subject): return {"subject":subject,"sha256":sha(canon(subject))}
def pixels(raw,w,h,p):
    header=f"P6\n{w} {h}\n255\n".encode()
    need(raw.startswith(header) and len(raw)==len(header)+w*h*3,"raw shape")
    c=[(x^((p//4)*0x111111)).to_bytes(3,"big") for x in COLORS[p%4]]
    top=c[0]*(w//2)+c[1]*(w-w//2)
    bottom=c[2]*(w//2)+c[3]*(w-w//2)
    need(raw[len(header):]==top*(h//2)+bottom*(h-h//2),"raw pixels")

def build(path,backend):
    data=path.read_bytes()
    need(len(data)==ARCHIVE_SIZE and sha(data)==ARCHIVE_SHA,"producer archive")
    with zipfile.ZipFile(path) as z:
        names=z.namelist()
        need(len(names)==len(set(names)) and all(not PurePosixPath(n).is_absolute() and ".." not in PurePosixPath(n).parts for n in names),"zip members")
        need(z.testzip() is None,"zip CRC")
        def obj(name): return json.loads(z.read(name))
        bundle=obj("bundle.json")
        need(bundle["manifest"]["source"]==HEAD and bundle["bundle_sha256"]==BUNDLE_SHA,"producer identity")
        pre=f"hydrated-a/retirement/{backend}/"
        argv=obj(pre+"argv.json")
        need(argv[argv.index("-device")+1].split(",")[0]==TYPES[backend] and argv[argv.index("-accel")+1]=="tcg","backend argv")
        need(any(row=={"name":"graphics","type":f"child<{TYPES[backend]}>"} for row in obj(pre+"qom.json")),"backend QOM")
        qmp=obj(pre+"qmp.json")
        reqs={}
        responses={}
        shots=[]
        for row in qmp:
            if "request" in row:
                q=row["request"];i=q["id"];need(i not in reqs,"duplicate QMP")
                reqs[i]=q
                if q["execute"]=="screendump":shots.append((PurePosixPath(q["arguments"]["filename"]).name,i))
            if "id" in row:
                i=row["id"];need(i in reqs and i not in responses and "return" in row,"QMP receipt")
                responses[i]=row
        need(set(reqs)==set(responses),"unanswered QMP")
        r=obj(pre+"records.json");need(len(r)==30,"frame record cardinality")
        serial=z.read(pre+"serial.log").decode().splitlines()
        need(serial.count("PILOT_DRIVER virtio_gpu")==1,"guest driver")
        a=serial.index("PILOT_DRIVER virtio_gpu")+1
        e=serial.index("SCANOUT_END retired 0")
        wanted=[line for line in serial[a:e] if line.startswith(("KMS ","BUFFER ","PILOT_FRAME ","PILOT_RETIRED "))]
        lines=iter(wanted)
        def take(exact=None):
            line=next(lines,None);need(line is not None,"missing serial operation")
            if exact is not None:need(line==exact,"serial operation "+exact)
            return line
        ops=[]
        def add(kind,**kv):ops.append(dict(seq=len(ops),op=kind,**kv))
        shoti=0
        for g in range(6):
            expected_slot=int("101"[g//2])^(g%2)
            w,h=((1280,800),(1920,1080))[expected_slot]
            buf=[]
            for j in range(5):
                take("KMS create 0 0");take("KMS map 0 0")
                line=take().split()
                need(len(line)==6 and line[0]=="BUFFER","buffer receipt")
                p,bw,bh,pitch,size=map(int,line[1:])
                need((p,bw,bh)==((g*5+j)%16,w,h) and pitch>=w*4 and pitch*h<=size<=64*1024*1024,"buffer size")
                take("KMS addfb 0 0")
                buf.append((pitch,size))
                add("create",slot=j,gen=g,span=size)
            for j,(pitch,size) in enumerate(buf):
                i=g*5+j;line=take().split()
                need(len(line)==15 and line[0]=="PILOT_FRAME","frame receipt")
                v=list(map(int,line[1:]));need(v[:7]==[i,g//2,expected_slot,j,i%16,w,h] and v[7]<v[9] and v[7]<=v[8]<=v[9] and v[10:]==[0,0,0,0],"frame witness")
                rr=r[i];need([rr[k] for k in ("id","round","slot","sample","pattern","width","height","start_ns","set_end_ns","end_ns")]==v[:10],"frame record binding")
                need(type(rr["attempts"]) is int and 1<=rr["attempts"]<=5 and rr["host_marker_ns"]<rr["host_ppm_ns"],"capture receipt")
                for _ in range(rr["attempts"]):
                    need(shoti<len(shots) and shots[shoti][0]==f"frame{i}.ppm","capture QMP identity")
                    shoti+=1
                raw=gzip.decompress(z.read(pre+f"frame{i}.ppm.gz"))
                need(sha(raw)==rr["sha256"],"frame digest");pixels(raw,w,h,i%16)
                add("capture",slot=j,gen=g,frame=i,offset=0,length=pitch*h,sha256=rr["sha256"])
            take("KMS disable 0 0")
            for j in range(5):
                take("KMS rmfb 0 0");take("KMS destroy 0 0")
                add("retire",slot=j,gen=g)
            take(f"PILOT_RETIRED {g//2} {expected_slot}")
        need(next(lines,None) is None and shoti==len(shots),"extra receipts")
        retirement=obj(pre+"retirement.json")
        ev=retirement["events"]
        nat=[i for i in ev if i["kind"]=="natural_exit"]
        need(retirement["natural_exit_pass"] is True and len(nat)==1 and nat[0]["returncode"]==0 and 0<=nat[0]["ns"]<=ev[0]["deadline_ns"]==15_000_000_000,"natural exit")
        need(not any(i["kind"] in {"terminate","kill","timeout"} for i in ev),"forced retirement")
        return seal({"schema":1,"head":HEAD,"archive_sha256":ARCHIVE_SHA,"backend":backend,"ops":ops})

def replay(doc,trace=False):
    s=doc["subject"]
    need(doc["sha256"]==sha(canon(s)),"capsule digest")
    need(set(s)=={"schema","head","archive_sha256","backend","ops"} and s["schema"]==1 and s["head"]==HEAD and s["archive_sha256"]==ARCHIVE_SHA and s["backend"] in TYPES,"capsule subject")
    live={};last={};frames=[];observations=[]
    for i,op in enumerate(s["ops"]):
        need(op["seq"]==i,"sequence")
        n,g=op["slot"],op["gen"]
        need(type(n) is int and 0<=n<5 and type(g) is int and 0<=g<6,"slot/generation")
        kind=op["op"]
        if kind=="create":
            need(n not in live,"duplicate allocation")
            need(g==last.get(n,-1)+1,"generation order")
            span=op["span"];need(type(span) is int and 0<span<=64*1024*1024,"span")
            live[n]=[g,span,False];last[n]=g
        else:
            need(n in live,"inactive slot")
            l=live[n];need(g==l[0],"stale generation")
            if kind=="capture":
                need(not l[2],"duplicate capture")
                off,length=op["offset"],op["length"]
                need(type(off) is int and type(length) is int and 0<=off<=l[1] and 0<length<=l[1]-off,"range bounds")
                need(op["frame"]==g*5+n==len(frames),"frame sequence")
                digest=op["sha256"];need(isinstance(digest,str) and len(digest)==64 and all(c in "0123456789abcdef" for c in digest),"digest syntax")
                frames.append(digest);l[2]=True
            elif kind=="retire":
                need(l[2],"not captured");del live[n]
            else:raise ValueError("unknown op")
        if trace: observations.append(sha(canon({"i":i,"live":live,"frames":frames})))
    need(not live and len(frames)==30 and last==dict.fromkeys(range(5),5),"terminal state")
    result={"frame_sha256":frames,"live_slots":0,"generations":6,"operation_count":len(s["ops"])}
    return result,observations

def cases(doc):
    no,empty=replay(doc);yes,trace=replay(doc,True)
    need(no==yes and not empty and len(trace)==90,"trace equivalence")
    def reject(name,mut,reason,reseal=True):
        d=copy.deepcopy(doc);mut(d["subject"])
        if reseal:d=seal(d["subject"])
        try: replay(d)
        except ValueError as err:need(str(err)==reason,name+" reason");return {"case":name,"observed":"reject","reason":reason}
        raise ValueError(name+" accepted")
    def inject(s,at,op):
        s["ops"].insert(at,copy.deepcopy(op))
        for i,k in enumerate(s["ops"]):k["seq"]=i
    return {"capsule":doc,"state":no,"trace_digest":sha(canon(trace)),"trace_count":len(trace),"negative":[
        reject("unsealed-change",lambda s:s["ops"][0].update(span=1),"capsule digest",False),
        reject("wrong-producer",lambda s:s.update(archive_sha256="0"*64),"capsule subject"),
        reject("duplicate-allocation",lambda s:inject(s,1,s["ops"][0]),"duplicate allocation"),
        reject("read-after-retire",lambda s:inject(s,15,s["ops"][5]),"inactive slot"),
        reject("stale-after-recreate",lambda s:s["ops"][20].update(gen=0),"stale generation"),
        reject("overflow-range",lambda s:s["ops"][5].update(length=2**64),"range bounds"),
        reject("duplicate-capture",lambda s:inject(s,6,s["ops"][5]),"duplicate capture"),
        reject("retire-before-capture",lambda s:inject(s,5,s["ops"][10]),"not captured"),
        reject("out-of-order-frame",lambda s:s["ops"][5].update(frame=2),"frame sequence"),
    ]}

def main():
    p=argparse.ArgumentParser();p.add_argument("archive",type=Path);p.add_argument("backend",choices=TYPES);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    doc=build(a.archive,a.backend)
    # Archive identity negative exercised on a local corrupt copy, without redistributing any input.
    a.out.write_text(json.dumps(cases(doc),sort_keys=True,indent=2)+"\n")
if __name__=="__main__":main()
