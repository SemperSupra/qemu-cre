# SPDX-License-Identifier: MIT
"""Read-only independent replay of three already-public synthetic Pi evidence ZIPs."""
from collections import Counter
import hashlib, io, json, pathlib, re, sys, zipfile

PINS = {
    "steady": (17476397244, 19568, "55b89b20296bf9be5b0c3428360b1e62d59541e150520ae87f5017e1614c87af", "cb9db3712050933aa9fff67bf4845339306d4bcc"),
    "late": (17477080560, 21850, "ebf630e956f33819a9c3b970934a34a8bbe77b387a94d04f643ec245995f4e80", "3b751fd7fc8588289b1d9c97ca6d2ff3585a81c2"),
    "never": (17476151428, 21477, "cb81b4b7225634565caee79615ce2f4951d8315160848431286d77afd8a5e0e6", "3b751fd7fc8588289b1d9c97ca6d2ff3585a81c2"),
}
def require(ok, what):
    if not ok: raise ValueError(what)
def sha(b): return hashlib.sha256(b).hexdigest()
def one(rows,key):
    found=[r for r in rows if key in r]
    require(len(found)==1,key+" count")
    return found[0]
def acknowledge(block,send):
    # Source trace is a level setter, not necessarily a change of state.
    # Require correct first high/low/clear chain. Extra low setters are
    # classifiable only after the observed zero read; never accept extra high.
    start=send.start()
    high=[m.start() for m in re.finditer(rb"GPU irq #62 level 1\b",block)]
    low=[m.start() for m in re.finditer(rb"GPU irq #62 level 0\b",block)]
    reads=list(re.finditer(rb"rd32: addr\[0x0030\] -> (0x[0-9a-f]+)",block))
    writes=list(re.finditer(rb"wr32: addr\[0x0030\] <- (0x[0-9a-f]+)",block))
    require(len(high)==1 and low and len(writes)==1,"ack edge/setter count")
    wr=writes[0]
    before=[r for r in reads if start<r.start()<wr.start()]
    after=[r for r in reads if r.start()>wr.start()]
    require(before and after and start<high[0]<before[0].start()<low[0]<wr.start()<after[0].start(),"ack order")
    bad=b"timeout waiting for command response" in block
    require(int(before[0][1],16)==(0x18001 if bad else 1) and int(wr[1],16)==(0x10001 if bad else 1) and int(after[0][1],16)==0,"ack status")
    require(all(x>after[0].start() for x in low[1:]),"extra low before cleared status")
    require(not low[1:] or bad,"extra low on non-timeout")
    return len(low)-1

def replay(lane,path):
    aid,size,pin,source=PINS[lane]
    raw=path.read_bytes()
    require(len(raw)==size and sha(raw)==pin,"archive identity")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names=z.namelist()
        require(len(names)==len(set(names)) and all(not n.startswith("/") and "\\" not in n and ".." not in pathlib.PurePosixPath(n).parts for n in names),"member names")
        require(sum(x.file_size for x in z.infolist())<=16*1024*1024,"expanded size")
        require(z.testzip() is None,"member CRC")
        get=lambda name:z.read(lane+"/"+name)
        require(z.read("source.txt").decode().strip()==source,"source identity")
        inputs=json.loads(z.read("inputs.json"))
        require(inputs["board"]=="raspi3b" and get("after.sha256").decode().strip()==inputs["card"],"board/backing")
        uart=[get("uart0"),get("uart1")]
        rows=[json.loads(line) for line in get("qmp.jsonl").splitlines()]
        require(all(a["ns"]<=b["ns"] for a,b in zip(rows,rows[1:])),"clock order")
        tx=[r["tx"] for r in rows if "tx" in r]
        require([(v["execute"],v["id"]) for v in tx]==[("qmp_capabilities",1),("query-status",2),("query-cpus-fast",6),("cont",3),("query-status",4),("quit",5)],"QMP requests")
        rx=[r["rx"] for r in rows if "rx" in r]
        require([v["id"] for v in rx if "id" in v]==[1,2,6,3,4,5] and all("return" in v for v in rx if "id" in v),"QMP replies")
        require(not any(v.get("event")=="RESET" for v in rx) and one(rows,"exit")["exit"]==0 and not any("forced" in r for r in rows),"reset/retirement")
        cursors=[0,0]; snapshots={}
        for r in rows:
            if "uart" in r:
                p=r["uart"];c=p["channel"]
                require(c in (0,1) and p["start"]==cursors[c] and cursors[c]<p["end"]<=len(uart[c]) and sha(uart[c][:p["end"]])==p["sha256"],"UART prefix")
                cursors[c]=p["end"]
            for key in ("arm","late_release","steady_ready","steady_dwell","window"):
                if key in r: snapshots[key]=tuple(cursors)
        w=one(rows,"window")
        require(w["window"]["complete"] and tuple(w["window"]["cursors"])==snapshots["window"],"complete window")
        b=uart[1]
        ids=re.findall(rb"CRE_(?:BOOT|AFTER) ([0-9a-f-]{36})",b)
        require(b"crearm login:" in b,"login")
        result={"lane":lane,"artifact_id":aid,"sha256":pin,"members":len(names),"reset":0,"exit":0}
        if lane=="steady":
            ready=one(rows,"steady_ready");dwell=one(rows,"steady_dwell")
            require(dwell["ns"]-ready["ns"]>=30_000_000_000 and dwell["steady_dwell"]["seconds"]>=30,"dwell")
            require(any(b"CRE_STEADY" in u[:c] and b"crearm login:" in u[:c] for u,c in zip(uart,snapshots["steady_ready"])),"readiness prefix")
            require(len(ids)==1 and b"CRE_REQUEST_REBOOT" not in b and b"CRE_PM expired" not in get("stderr"),"steady outcome")
            result["dwell_s"]=(dwell["ns"]-ready["ns"])/1e9
        else:
            require(len(ids)==2 and len(set(ids))==1 and b"CRE_FINISHED" in b,"same boot")
            require(b"CRE_ARM" in b[:snapshots["arm"][1]],"arm prefix")
            observed=re.findall(rb"CRE_TRY (\d+) rc=(-?\d+) ready=(-?\d+) id=([-0-9,]+)",b)
            expected=list(range(7))+([0,1] if lane=="late" else [])
            require([int(v[0]) for v in observed]==expected,"attempt bound/order")
            for n,(_,rc,ready,identity) in enumerate(observed):
                require((int(rc)<0 and ready==b"-1") if 1<=n<=6 else (rc,ready,identity)==(b"0",b"2",b"254,255,1"),"fresh/failure result")
            finals=re.findall(rb"CRE_FINAL rc=(-?\d+)",b)
            if lane=="late":
                release=one(rows,"late_release")
                prefix=b[:snapshots["late_release"][1]]
                require(b"CRE_FIRST_UNBOUND" in prefix and b"CRE_REPROBE" not in prefix and re.search(rb"CRE_FINAL rc=-\d+",prefix),"release after exhaustion before reprobe")
                require(len(finals)==2 and int(finals[0])<0 and finals[1]==b"0" and b.index(b"CRE_FIRST_UNBOUND")<b.index(b"CRE_REPROBE") and b"CRE_BOUND /sys/bus/sdio/drivers/cre_live" in b,"late order/binding")
            else:
                require(len(finals)==1 and int(finals[0])<0 and b"CRE_UNBOUND" in b and not any("late_release" in r or "release" in r for r in rows),"permanent containment")
            result["attempts"]=len(observed)
            blocks=re.split(rb"(?m)(?=^sdhci_access wr32: addr\[0x0008\] <- )",get("stderr"))
            counts=Counter(); categories=Counter(); before_counts=Counter(); anomalies=[]; extra_lows=0
            for block_number,block in enumerate(blocks):
                send=list(re.finditer(rb"(?m)^sdhci_send_command CMD(?:05|52) ARG\[",block))
                if not send: continue
                require(len(send)==1,"one send")
                extra_lows+=acknowledge(block,send[0])
                after=block[send[0].end():]
                h=len(re.findall(rb"GPU irq #62 level 1\b",after))
                l=len(re.findall(rb"GPU irq #62 level 0\b",after))
                counts[f"{h}/{l}"]+=1
                cmd=send[0].group().split()[1].decode()
                outcome="timeout" if b"timeout waiting for command response" in block else "other"
                categories[f"{cmd}:{outcome}:{h}/{l}"]+=1
                before=block[:send[0].start()]
                bh=len(re.findall(rb"GPU irq #62 level 1\b",before))
                bl=len(re.findall(rb"GPU irq #62 level 0\b",before))
                before_counts[f"{bh}/{bl}"]+=1
                if (h,l)!=(1,1):
                    events=[]
                    for index,line in enumerate(block.splitlines()):
                        if b"sdhci_send_command CMD" in line: events.append([index,"send"])
                        elif b"GPU irq #62 level 1" in line: events.append([index,"high"])
                        elif b"GPU irq #62 level 0" in line: events.append([index,"low"])
                        elif b"rd32: addr[0x0030] ->" in line: events.append([index,"status-read",line.split()[-1].decode()])
                        elif b"wr32: addr[0x0030] <-" in line: events.append([index,"status-write",line.split()[-1].decode()])
                        elif b"timeout waiting for command response" in line: events.append([index,"timeout"])
                    anomalies.append(dict(block=block_number,total_blocks=len(blocks),lines=len(block.splitlines()),events=events[:40]))
            print("IRQ_ANOMALIES",json.dumps(anomalies,sort_keys=True),flush=True)
            print("IRQ_DIAGNOSTIC",json.dumps(dict(lane=lane,pairs=counts,categories=categories,before=before_counts),sort_keys=True),flush=True)
            require(counts,"IRQ observations absent")
            result["irq_ack_transactions"]=sum(counts.values())
            result["raw_call_cardinality_unique"]=set(counts)=={"1/1"}
            result["post_clear_extra_low_setters"]=extra_lows
            result["irq_scope"]="source-aware controller acknowledgement; raw call uniqueness reported separately"
        return result

if __name__=="__main__":
    lane=sys.argv[1]
    result=replay(lane,pathlib.Path(sys.argv[2]))
    print(json.dumps(result,sort_keys=True))
