#!/usr/bin/env python3
"""Read-only, source-aware CMD52 readiness count oracle for public synthetic Pi traces.

The selected fixture uses function 1, but CCCR IOEx and IORx are function 0.
QEMU trace is a controller observation; guest markers are a separate witness.
"""
import hashlib,io,json,pathlib,re,sys,zipfile
PINS={
 "normal":(17479875452,21221,"19d71d5c7f5ce7edd860c23c2abab0e34726034386a1c40ed367158a4bef37b3","6da5d647169d663b2f94afa2a1866eedc5b95679","normal",73,True),
 "delay":(17478394374,20934,"29265c9b462151209edec1c32c47af4971dcb4a353879b2cb7f7fdf3b9941123","6da5d647169d663b2f94afa2a1866eedc5b95679","delay",76,True),
 "timeout10":(17479760095,23104,"fd3063a97ba248037eb3c4bf0ef387b4d54d6688b8bdc7d2a0294bbccfe605fa","6da5d647169d663b2f94afa2a1866eedc5b95679","timed-stuck",626,True),
 "original100":(17475514557,34406,"5ebecaf36dbaaa17eac63fa53aa4bad482c42db231ecd679c3f32424ec9ab16a","ab7562e9f77723d2c5bd7fdc4e245fb89c5ca415","timed-stuck",4191,False)
}
def require(ok,reason):
    if not ok: raise ValueError(reason)
def sha(b): return hashlib.sha256(b).hexdigest()

def decode(trace):
    sends=list(re.finditer(rb"(?m)^sdhci_send_command CMD(\d\d) ARG\[0x([0-9a-f]{8})\]",trace))
    cmds=[]
    for i,m in enumerate(sends):
        if m[1]!=b"52": continue
        b=trace[m.end():sends[i+1].start() if i+1<len(sends) else len(trace)]
        res=re.findall(rb"(?m)^sdhci_response4 RSPREG\[31\.\.0\]=0x([0-9a-f]{8})",b)
        timeouts=b.count(b"timeout waiting for command response")
        require(len(res)+timeouts==1,"missing/duplicate CMD52 response or timeout")
        v=int(m[2],16); rx=int(res[0],16) if res else None
        cmds.append(dict(w=bool(v>>31),fn=(v>>28)&7,addr=(v>>9)&0x1ffff,raw=bool(v&(1<<27)),data=v&255,rx=rx,ok=rx is not None and not rx&0x0b00,read=(rx&255) if rx is not None else None))
    require(cmds,"no CMD52 commands")
    return cmds

def matches(c,w,addr):return c["w"]==w and c["fn"]==0 and c["addr"]==addr

def measure(cmds):
    groups=[];disable=[];claimed=set()
    for i,c in enumerate(cmds):
        if not matches(c,True,2):continue
        require(i>0 and matches(cmds[i-1],False,2),"IOEx write without adjacent IOEx read")
        before=cmds[i-1]
        require(before["ok"] and not c["raw"],"unexpected IOEx read/RAW")
        if not c["data"]&2:
            require(c["ok"] and c["data"]==before["read"]&~2,"disable value/outcome")
            disable.append(i);continue
        require(c["data"]==before["read"]|2,"enable value")
        polls=0;ready=False;err=not c["ok"];j=i+1
        while not err and j<len(cmds) and matches(cmds[j],False,3):
            a=cmds[j];claimed.add(j);polls+=1;j+=1
            if not a["ok"]:err=True
            elif a["read"]&2:ready=True;break
        verify=0
        if ready:
            require(j+3<len(cmds) and matches(cmds[j],False,3) and cmds[j]["ok"] and cmds[j]["read"]==2,"post-enable readiness verification")
            claimed.add(j);verify=1;j+=1
            for addr,value in ((0x1002,254),(0x1003,255),(0x1004,1)):
                require(matches(cmds[j],False,addr) and cmds[j]["ok"] and cmds[j]["read"]==value,"post-enable identity verification")
                j+=1
        groups.append(dict(ioex_index=i,polls=polls,ready=ready,io_error=err,verification_reads=verify,next_index=j))
    require(groups,"no enable groups")
    orphan=[n for n,c in enumerate(cmds) if matches(c,False,3) and n not in claimed]
    require(all(n<groups[0]["ioex_index"] for n in orphan),"unassigned readiness read after first enable")
    return groups,disable,orphan

def reconcile(groups,disable,uart,expect_stuck):
    attempts=re.findall(rb"CRE_TRY (\d+) rc=(-?\d+) ready=(-?\d+) id=([-0-9,]+)",uart)
    require(len(attempts)==len(groups),"guest/controller enable group cardinality")
    require([int(a[0]) for a in attempts]==list(range(len(attempts))),"attempt order")
    require(len(attempts)==(5 if expect_stuck else 2),"attempt count")
    require(len(disable)==1 and groups[0]["ioex_index"]<disable[0]<groups[1]["ioex_index"],"initial disable order")
    for n,(a,g) in enumerate(zip(attempts,groups)):
        success=n in (0,len(attempts)-1)
        require(g["ready"]==success and not g["io_error"],"controller readiness/outcome")
        require((a[1],a[2],a[3])==(b"0",b"2",b"254,255,1") if success else int(a[1])<0 and a[2]==b"-1","guest outcome")
        require(g["verification_reads"]==int(success),"verification-read cardinality")
    return attempts

def replay(lane,path):
    aid,size,pin,source,mode,total,passed=PINS[lane]
    raw=path.read_bytes()
    require(len(raw)==size and sha(raw)==pin,"archive identity")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names=z.namelist()
        require(len(names)==len(set(names)) and all(not n.startswith("/") and "\\" not in n and ".." not in pathlib.PurePosixPath(n).parts for n in names),"member names")
        require(sum(x.file_size for x in z.infolist())<=16*1024*1024 and z.testzip() is None,"archive bounds/CRC")
        require(z.read("source.txt").decode().strip()==source,"source identity")
        uart=z.read(mode+"/uart1");trace=z.read(mode+"/stderr")
        ids=re.findall(rb"CRE_(?:BOOT|AFTER) ([0-9a-f-]{36})",uart)
        require(len(ids)==2 and len(set(ids))==1 and b"CRE_FINISHED" in uart and b"crearm login:" in uart and b"CRE_BOUND /sys/bus/sdio/drivers/cre_live" in uart,"same-boot recovery")
        cmds=decode(trace)
        require(len(cmds)==total and (total<=1500)==passed,"historical total budget")
        groups,disable,orphan=measure(cmds)
        print("POLL_GROUPS",json.dumps(dict(lane=lane,groups=groups,disable=disable,pre_enable_unassigned=orphan),sort_keys=True),flush=True)
        a=reconcile(groups,disable,uart,mode=="timed-stuck")
        counts=[g["polls"] for g in groups]
        gate=all(c<=32 for c in counts)
        require(gate==(mode!="timed-stuck"),"expected calibration count-bound outcome")
        return dict(lane=lane,source=source,original_artifact=aid,sha256=pin,attempts_after_baseline=len(a)-1,polls=counts,verification_reads=sum(g["verification_reads"] for g in groups),max_polls=max(counts),count_cap=32,count_pass=gate,cmd52_total=total,total_pass=passed,pre_enable_unassigned=len(orphan))

def selftest():
    def row(w,addr,data,read):
        return dict(w=w,fn=0,addr=addr,raw=False,data=data,rx=read,ok=True,read=read)
    def group(n,ready):
        reads=[row(False,3,0,0) for _ in range(n)]
        if ready:
            reads[-1]=row(False,3,0,2)
            reads.extend([row(False,3,0,2),row(False,0x1002,0,254),row(False,0x1003,0,255),row(False,0x1004,0,1)])
        return [row(False,2,0,0),row(True,2,2,2)]+reads
    for n in (1,31,32,33,64):
        for ready in (False,True):
            g,_,o=measure(group(n,ready))
            require(len(g)==1 and g[0]["polls"]==n and g[0]["verification_reads"]==int(ready) and not o,"synthetic boundary")
    try:
        measure(group(32,True)+[row(False,3,0,0)])
    except ValueError: pass
    else: raise ValueError("orphan mutation accepted")
    print("SELFTEST 10 boundary groups plus orphan rejection PASS")
if __name__=="__main__":
    if len(sys.argv)==2 and sys.argv[1]=="--selftest":selftest()
    else:print(json.dumps(replay(sys.argv[1],pathlib.Path(sys.argv[2])),sort_keys=True))
