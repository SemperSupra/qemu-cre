#!/usr/bin/env python3
"""Independent arithmetic/receipt oracle; does not import candidate implementation."""
import argparse,gzip,hashlib,json,zipfile
from pathlib import Path
HEAD="83bd9ce2138c268cbd0adaf12841d55fc6a44b5e"
ARCH="9ff3e83bca11810b8b388e15bd50cb7f26fc6d50c8c7a76cd1f006eb6c8050f5"
NAMES={"unsealed-change":"capsule digest","wrong-producer":"capsule subject","duplicate-allocation":"duplicate allocation","read-after-retire":"inactive slot","stale-after-recreate":"stale generation","overflow-range":"range bounds","duplicate-capture":"duplicate capture","retire-before-capture":"not captured","out-of-order-frame":"frame sequence"}
# Independent explicit palette table indexed by frame mod 4; offset derived per frame group.
C=((0xff0000,0x00ff00,0x0000ff,0xffffff),(0x00ffff,0xff00ff,0xffff00,0),
   (0x0000ff,0xffffff,0xff0000,0x00ff00),(0xffff00,0,0x00ffff,0xff00ff))
def eq(a,b,label):
    if a!=b:raise ValueError(label)
def hashbytes(v):return hashlib.sha256(v).hexdigest()
def chash(v):return hashbytes(json.dumps(v,sort_keys=True,separators=(",",":")).encode())
def validate(archive,backend,receipt):
    eq(hashbytes(archive.read_bytes()),ARCH,"archive")
    d=json.loads(receipt.read_text())
    source=d["capsule"]["subject"]
    eq(d["capsule"]["sha256"],chash(source),"seal")
    eq([source[k] for k in ("head","archive_sha256","schema","backend")],[HEAD,ARCH,1,backend],"capsule identity")
    prefix=f"hydrated-a/retirement/{backend}/"
    with zipfile.ZipFile(archive) as z:
        records=json.loads(z.read(prefix+"records.json"))
        serial=z.read(prefix+"serial.log").decode().splitlines()
        buffers=[list(map(int,l.split()[1:])) for l in serial if l.startswith("BUFFER ")]
        eq(len(buffers),30,"buffer count");eq(len(records),30,"record count")
        eq(sum(l=="KMS destroy 0 0" for l in serial),30,"destroy receipts")
        eq(sum(l=="KMS rmfb 0 0" for l in serial),30,"rmfb receipts")
        frames=[];ops=[];trace=[]
        for i,r in enumerate(records):
            raw=gzip.decompress(z.read(prefix+f"frame{i}.ppm.gz"))
            digest=hashbytes(raw);eq(digest,r["sha256"],"frame digest")
            fields=raw.split(b"\n",3);eq(fields[:3],[b"P6",f'{r["width"]} {r["height"]}'.encode(),b"255"],"raw format")
            pixels=fields[3];w,h=r["width"],r["height"]
            eq(len(pixels),w*h*3,"raw length")
            palette=[(v ^ (((i%16)//4)*0x111111)).to_bytes(3,"big") for v in C[i%4]]
            for y in range(h):
                a=2 if y>=h//2 else 0
                expected=palette[a]*(w//2)+palette[a+1]*(w-w//2)
                eq(pixels[y*w*3:(y+1)*w*3],expected,"pixel row")
            frames.append(digest)
        for g in range(6):
            b=buffers[g*5:g*5+5]
            # By construction group state has exactly three monotonic stages, unlike candidate's state-machine implementation.
            group_frames=frames[g*5:g*5+5]
            for t in range(15):
                i=g*15+t;j=t%5
                op=({"op":"create","span":b[j][4]} if t<5 else
                    {"op":"capture","frame":g*5+j,"offset":0,"length":b[j][3]*b[j][2],"sha256":group_frames[j]} if t<10 else
                    {"op":"retire"})
                ops.append(dict(seq=i,slot=j,gen=g,**op))
                if t<5: live={k:[g,b[k][4],False] for k in range(t+1)};seen=frames[:g*5]
                elif t<10:live={k:[g,b[k][4],k<=j] for k in range(5)};seen=frames[:g*5+j+1]
                else:live={k:[g,b[k][4],True] for k in range(j+1,5)};seen=frames[:(g+1)*5]
                trace.append(chash({"i":i,"live":live,"frames":seen}))
        eq(source["ops"],ops,"exact causal operation sequence")
        eq(d["trace_digest"],chash(trace),"observer trace")
        eq(d["trace_count"],90,"trace count")
        eq(d["state"],{"frame_sha256":frames,"live_slots":0,"generations":6,"operation_count":90},"terminal output")
        eq(d["negative"],[{"case":k,"observed":"reject","reason":v} for k,v in NAMES.items()],"negative outcomes")
        return {"backend":backend,"verified":True,"raw_frames":len(frames),"pixel_checks":sum(r["width"]*r["height"] for r in records),"logical_operations":len(ops),"negative_controls":len(NAMES),"trace_equivalent":True}
def main():
    p=argparse.ArgumentParser();p.add_argument("archive",type=Path);p.add_argument("backend",choices=["plain","rutabaga"]);p.add_argument("receipt",type=Path);a=p.parse_args()
    print(json.dumps(validate(a.archive,a.backend,a.receipt),sort_keys=True))
if __name__=="__main__":main()
