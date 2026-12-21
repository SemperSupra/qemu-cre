# SPDX-License-Identifier: MIT
"""Read-only replay of source-pinned native synthetic count-cap archives."""
from collections import Counter
import hashlib, io, json, pathlib, re, sys, zipfile
from check_native_counts import validate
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


def replay(lane,path,pins):
    pin=pins[lane]
    raw=path.read_bytes()
    require(len(raw)==pin["size"] and sha(raw)==pin["sha256"],"archive identity")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names=z.namelist()
        require(len(names)==len(set(names)) and all(not n.startswith("/") and "\\" not in n and ".." not in pathlib.PurePosixPath(n).parts for n in names),"member names")
        require(sum(x.file_size for x in z.infolist())<=16*1024*1024,"expanded size")
        require(z.testzip() is None,"member CRC")
        get=lambda name:z.read(lane+"/"+name)
        read=lambda name:z.read(name).decode().strip()
        require(read("source.txt")==pin["source"],"source identity")
        require(read("linux-source")=="c9052a63bb0e133439573d6eb78cfa98c36f19bf","Linux source")
        require(read("upstream")=="9751c62358073580cbf330a4df22077a7c6a407c","QEMU source")
        require(read("keycodes")=="f5772a62ec52591ff6870b7e8ef32482371f22c6","keycodes source")
        inputs=json.loads(z.read("inputs.json"))
        release=read("release")
        runtime=inputs["runtime_kernel"]
        require(runtime["release"]==release and "cre-poll" in release,"kernel release")
        require("vermagic="+release+" " in read("module-info.txt"),"module vermagic")
        require(re.fullmatch(r"[a-f0-9]{64}\s+scripts/module.lds",read("module-linker.sha256")) is not None,"module linker receipt")
        patch=z.read("kernel-candidate.patch")
        require(sha(patch)==runtime["patch_sha256"] and b"cre_polls == 32" in patch,"cap patch")
        recorded={}
        for line in read("kernel-candidate.sha256").splitlines():
            h,n=line.split(maxsplit=1)
            recorded[pathlib.PurePosixPath(n).name]=h
        require(recorded=={"candidate-kernel":runtime["sha256"],"kernel-candidate.patch":sha(patch)},"kernel build/runtime receipt mismatch")
        require(re.fullmatch(r"[a-f0-9]{64}",runtime["sha256"]) is not None,"kernel digest")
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
            for key in ("arm","timed_release","window"):
                if key in r: snapshots[key]=tuple(cursors)
        w=one(rows,"window")
        require(w["window"]["complete"] and tuple(w["window"]["cursors"])==snapshots["window"],"complete window")
        arm=one(rows,"arm")
        require(arm["arm"]==lane and b"CRE_ARM" in uart[1][:snapshots["arm"][1]],"armed witness")
        elapsed=None
        if lane=="timed-stuck":
            release_row=one(rows,"timed_release")
            target=3.8
            elapsed=release_row["timed_release"]["elapsed"]
            require(release_row["timed_release"]["target"]==target and target<=elapsed<=target+1,"release timing")
            require(abs((release_row["ns"]-arm["ns"])/1e9-elapsed)<0.1,"independent timestamp agreement")
        else:
            require(not any("timed_release" in row or "release" in row or "late_release" in row for row in rows),"unexpected host release")
        trace=get("stderr")
        result=validate(trace,uart[1],lane,release)
        require(result["cmd52_total"]==pin["cmd52_total"] and result["guest_counts"]==pin["counts"],"producer result disagreement")
        require(result["pre_enable_unassigned"]==0,"unassigned readiness reads")
        blocks=re.split(rb"(?m)(?=^sdhci_access wr32: addr\[0x0008\] <- )",trace)
        count=extra=0
        for block in blocks:
            send=list(re.finditer(rb"(?m)^sdhci_send_command CMD(?:05|52) ARG\[",block))
            if not send: continue
            require(len(send)==1,"one send")
            extra+=acknowledge(block,send[0])
            count+=1
        require(count>=result["cmd52_total"],"IRQ observation count")
        result.update(artifact_id=pin["artifact"],source=pin["source"],sha256=pin["sha256"],release=release,
                      kernel_receipt_sha256=runtime["sha256"],patch_sha256=sha(patch),
                      kernel_bytes_archived=False,reset=0,exit=0,window_complete=True,
                      release_elapsed_s=elapsed,irq_ack_transactions=count,post_clear_extra_low_setters=extra)
        return result

if __name__=="__main__":
    lane,path,pinfile=sys.argv[1:]
    print(json.dumps(replay(lane,pathlib.Path(path),json.loads(pathlib.Path(pinfile).read_text())),sort_keys=True))
