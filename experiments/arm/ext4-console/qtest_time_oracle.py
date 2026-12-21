# SPDX-License-Identifier: MIT
"""Independent offline witness of device-only transcript and contract."""
import json
from pathlib import Path
import sys
def require(x,label):
    if not x: raise ValueError(label)
root=Path(sys.argv[1])
expected={"read31":(31,31,31),"read32":(32,32,32),"read33":(0,0,0),
          "time30":(0,31,16),"time31":(0,32,17),"time32":(0,0,17),"stuck":(0,0,0)}
receipts={}
for mode,pair in expected.items():
    for pace,n in enumerate(pair):
        path=root/f"{mode}-pace{pace}"
        r=json.loads((path/"result.json").read_text())
        tape=(path/"qtest.txt").read_text().splitlines()
        # CMD52 selected by address-register write followed by command-register write.
        # Independently decode command arguments and response from the logged transport.
        reads=[]; count=0; acks=0; arg=None; selected=False; response=None; reset=False; after=[]
        for line in tape:
            request,reply=line.split(" => ",1)
            require(reply.startswith("OK"),"transport reply")
            tokens=request.split()
            if tokens[:2]==["writel","0x3f300008"]:
                arg=int(tokens[2],16)
            if tokens[:2]==["writel","0x3f30000c"]:
                opcode=(int(tokens[2],16)>>24)&63
                selected=opcode==52
                if selected:
                    count+=1
                    if arg>>31 and ((arg>>9)&0x1ffff)==6 and arg&8: reset=True
            if tokens[:2]==["readl","0x3f300010"] and selected:
                if not arg>>31 and ((arg>>9)&0x1ffff)==3:
                    (after if reset else reads).append(int(reply.split()[1],16)&255)
            if tokens[:2]==["readl","0x3f300030"] and int(reply.split()[1],16)&1:
                acks+=1
        require(reads==([0]*(n-1)+[2] if n else [0]*32),"raw readiness oracle")
        require(r["series"]==reads and after==[0,2],"result or local reset mismatch")
        require(count==r["cmd52"] and count<=1500 and acks==r["completion_acks"],"counts")
        require(sum(x.startswith("clock_step ") for x in tape)==(len(reads)-1)*bool(pace),"clock schedule")
        receipts[path.name]={"reads":len(reads),"ready":bool(n),"cmd52":count,"acks":acks}
print(json.dumps({"scope":"device-only; no Linux recovery claim","cases":receipts},sort_keys=True))
