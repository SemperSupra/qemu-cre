#!/usr/bin/env python3
"""Independent controller/guest count correlation for the synthetic Pi fixture.
This validates the two observation streams, not archive identity or QMP lifecycle.
"""
import json,pathlib,re,sys
from replay_poll_counts import decode,measure,require

def validate(trace,uart,mode,release):
    require(mode in ("delay","timed-stuck","never-stuck"),"unsupported mode")
    require(release and ("CRE_KERNEL "+release).encode() in uart,"runtime kernel marker")
    ids=list(re.finditer(rb"CRE_(BOOT|AFTER) ([0-9a-f-]{36})",uart))
    require(len(ids)==2 and ids[0][1]==b"BOOT" and ids[1][1]==b"AFTER" and ids[0][2]==ids[1][2],"boot identity")
    require(b"CRE_FINISHED" in uart and b"crearm login:" in uart,"guest completion")
    polls=list(re.finditer(rb"CRE_POLL count=(\d+) exhausted=(\d+) rc=(-?\d+)",uart))
    tries=list(re.finditer(rb"CRE_TRY (\d+) rc=(-?\d+) ready=(-?\d+) id=([-0-9,]+)",uart))
    finals=list(re.finditer(rb"CRE_FINAL rc=(-?\d+)",uart))
    arms=list(re.finditer(rb"CRE_ARM\b",uart))
    cmds=decode(trace)
    require(0<len(cmds)<=1500,"total CMD52 budget")
    groups,disable,orphan=measure(cmds)
    n=len(tries)
    require(len(groups)==len(polls)==n and len(finals)==len(arms)==1,"witness/terminal cardinality")
    require((n==2 if mode=="delay" else n==7 if mode=="never-stuck" else 3<=n<=7),"attempt bound")
    require(len(disable)==1 and groups[0]["ioex_index"]<disable[0]<groups[1]["ioex_index"],"baseline disable order")
    require(ids[0].end()<polls[0].start()<tries[0].start()<arms[0].start()<polls[1].start(),"baseline/arm order")
    require(tries[-1].end()<finals[0].start()<ids[1].start(),"terminal order")
    exhausted=0
    for i,(p,t,g) in enumerate(zip(polls,tries,groups)):
        require(p.end()<t.start() and (i+1==n or t.end()<polls[i+1].start()),"poll/try order")
        pc,pe,pr=map(int,p.groups())
        tr,rc,rd=map(int,t.groups()[:3])
        success=i==0 or(mode!="never-stuck" and i==n-1)
        require(tr==i and 0<pc<=32 and pc==g["polls"] and rc==pr,"attempt/count/rc disagreement")
        require(g["ready"]==success and not g["io_error"] and g["verification_reads"]==int(success),"controller outcome")
        require(pe in (0,1) and (pe==0 or(pc==32 and pr==-62 and not success)),"invalid exhaustion marker")
        exhausted+=pe
        if success:
            require((pr,pe,rd,t[4])==(0,0,2,b"254,255,1"),"fresh success identity")
        else:
            require(pr==-62 and rd==-1 and t[4]==b"-1,-1,-1","bounded readiness failure")
    final=int(finals[0][1])
    bound=uart.count(b"CRE_BOUND /sys/bus/sdio/drivers/cre_live")
    unbound=uart.count(b"CRE_UNBOUND")
    if mode=="never-stuck":
        require(final<0 and final==int(tries[-1][2]) and bound==0 and unbound==1,"persistent containment")
    else:
        require(final==0 and bound==1 and unbound==0,"recovery binding")
    require(mode=="delay" or exhausted>=1,"no count exhaustion observed")
    return dict(mode=mode,attempts=n-1,controller_counts=[g["polls"] for g in groups],guest_counts=[int(p[1]) for p in polls],max_polls=max(g["polls"] for g in groups),exhaustions=exhausted,verification_reads=sum(g["verification_reads"] for g in groups),pre_enable_unassigned=len(orphan),cmd52_total=len(cmds),terminal_rc=final,bound=bool(bound))

def fixture(mode,counts=None,early_fail=False,pad=0):
    """Invented controller log and independent marker text for parser tests."""
    release="6.18.66-v8-cre-poll+"
    if counts is None:counts={"delay":[1,4],"timed-stuck":[1,32,32,32,1],"never-stuck":[1]+[32]*6}[mode]
    boot="01234567-89ab-cdef-0123-456789abcdef"
    uart=["CRE_BOOT "+boot,"CRE_KERNEL "+release];trace=[]
    def cmd(w,addr,data,read):
        arg=(int(w)<<31)|(addr<<9)|data
        trace.extend([f"sdhci_send_command CMD52 ARG[0x{arg:08x}]",f"sdhci_response4 RSPREG[31..0]=0x{read:08x}"])
    for _ in range(pad):cmd(False,0x200,0,0)
    for i,count in enumerate(counts):
        ok=i==0 or(mode!="never-stuck" and i==len(counts)-1)
        rc=0 if ok else -62
        ex=int(not ok and count==32 and not(early_fail and i==1))
        cmd(False,2,0,0 if i<=1 else 2);cmd(True,2,2,2)
        for k in range(count):cmd(False,3,0,2 if ok and k==count-1 else 0)
        if ok:
            cmd(False,3,0,2)
            for addr,value in ((0x1002,254),(0x1003,255),(0x1004,1)):cmd(False,addr,0,value)
        uart.extend([f"CRE_POLL count={count} exhausted={ex} rc={rc}",f"CRE_TRY {i} rc={rc} ready={2 if ok else -1} id={'254,255,1' if ok else '-1,-1,-1'}"])
        if i==0:
            cmd(False,2,0,2);cmd(True,2,0,0);uart.append("CRE_ARM")
    uart.extend(["CRE_FINAL rc="+str(-62 if mode=="never-stuck" else 0),"CRE_AFTER "+boot,"CRE_UNBOUND" if mode=="never-stuck" else "CRE_BOUND /sys/bus/sdio/drivers/cre_live","CRE_FINISHED","crearm login:"])
    return ("\n".join(trace)+"\n").encode(),("\n".join(uart)+"\n").encode(),mode,release

def selftest():
    good=[fixture("delay"),fixture("delay",[1,32]),fixture("timed-stuck"),fixture("timed-stuck",[1,17,32,22,1],True),fixture("never-stuck")]
    for item in good:print("CONTROL",json.dumps(validate(*item),sort_keys=True))
    t,u,m,r=good[2]
    def mutate(newu):return t,newu,m,r
    persistent=good[-1]
    bad={
      "undercount":mutate(u.replace(b"count=32",b"count=31",1)),
      "overcount":mutate(u.replace(b"count=32",b"count=33",1)),
      "cap_exceeded_both":fixture("timed-stuck",[1,33,32,32,1]),
      "missing_marker":mutate(u.replace(b"CRE_POLL count=32 exhausted=1 rc=-62\n",b"",1)),
      "wrong_exhaustion":mutate(u.replace(b"count=1 exhausted=0 rc=0",b"count=1 exhausted=1 rc=0",1)),
      "exhaustion_missing":mutate(u.replace(b"exhausted=1",b"exhausted=0")),
      "wrong_order":mutate(u.replace(b"CRE_POLL count=1 exhausted=0 rc=0\nCRE_TRY 0 rc=0 ready=2 id=254,255,1",b"CRE_TRY 0 rc=0 ready=2 id=254,255,1\nCRE_POLL count=1 exhausted=0 rc=0",1)),
      "wrong_terminal":mutate(u.replace(b"CRE_FINAL rc=0",b"CRE_FINAL rc=-62")),
      "wrong_kernel":mutate(u.replace(r.encode(),b"unexpected")),
      "reboot":mutate(u.replace(b"CRE_AFTER 01234567",b"CRE_AFTER 11234567")),
      "wrong_binding":mutate(u.replace(b"CRE_BOUND /sys/bus/sdio/drivers/cre_live",b"CRE_UNBOUND")),
      "false_persistent_bind":(persistent[0],persistent[1].replace(b"CRE_UNBOUND",b"CRE_BOUND /sys/bus/sdio/drivers/cre_live"),persistent[2],persistent[3]),
      "persistent_terminal_success":(persistent[0],persistent[1].replace(b"CRE_FINAL rc=-62",b"CRE_FINAL rc=0"),persistent[2],persistent[3]),
      "extra_verification":(t+b"sdhci_send_command CMD52 ARG[0x00000600]\nsdhci_response4 RSPREG[31..0]=0x00000002\n",u,m,r),
      "missing_response":(t.replace(b"sdhci_response4 RSPREG[31..0]=0x00000000\n",b"",1),u,m,r),
      "total_budget":fixture("delay",pad=1501),
      "rc_disagrees":mutate(u.replace(b"CRE_TRY 1 rc=-62",b"CRE_TRY 1 rc=-5")),
      "duplicate_marker":mutate(u.replace(b"CRE_POLL count=32 exhausted=1 rc=-62\n",b"CRE_POLL count=32 exhausted=1 rc=-62\nCRE_POLL count=32 exhausted=1 rc=-62\n",1))
    }
    for label,item in bad.items():
        try:validate(*item)
        except ValueError as ex:print("REJECT",label,str(ex))
        else:raise ValueError("false acceptance "+label)
    print("CROSS_VANTAGE_SELFTEST",json.dumps(dict(controls=len(good),negative_mutations=len(bad),scope="synthetic stream oracle only"),sort_keys=True))
if __name__=="__main__":
    if len(sys.argv)==2 and sys.argv[1]=="--selftest":selftest()
    else:
        trace,uart,mode,release=sys.argv[1:]
        print(json.dumps(validate(pathlib.Path(trace).read_bytes(),pathlib.Path(uart).read_bytes(),mode,release),sort_keys=True))
