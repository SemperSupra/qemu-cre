# SPDX-License-Identifier: MIT
"""Live SDIO function enable in one Pi Linux boot."""
from pathlib import Path
import os,sys,re
import json,time,subprocess,shutil
from boot import OUT,prepare,args_for,card_hash,run_capture,digest
from verify_sd import timeline,check

import statistics

def snapshot(pid):
    proc=Path("/proc")/str(pid)
    raw=(proc/"stat").read_text().rsplit(")",1)[1].split()
    status=dict(line.split(":",1) for line in (proc/"status").read_text().splitlines() if ":" in line)
    tasks={}
    for t in (proc/"task").iterdir():
        try:
            a=(t/"stat").read_text().rsplit(")",1)[1].split()
            tasks[t.name]=int(a[11])+int(a[12])
        except FileNotFoundError:
            continue
    return dict(thread_cpu_ticks=tasks,cpu_ticks=int(raw[11])+int(raw[12]),rss_kib=int(status["VmRSS"].split()[0]),
                threads=int(status["Threads"]),io=(proc/"io").read_text(),host_load=Path("/proc/loadavg").read_text(),
                host_psi={x:Path("/proc/pressure",x).read_text() for x in ("cpu","memory","io")
                          if Path("/proc/pressure",x).is_file()})

def observe(d,record,pid):
    cursors=[0,0]
    start=time.monotonic()
    next_host=0
    interval_count=0
    while True:
        prompt=False
        for i in (0,1):
            b=(d/f"uart{i}").read_bytes()
            check(cursors[i]<=len(b)<=2**20,"UART capture cap")
            if len(b)>cursors[i]:
                record("uart",dict(channel=i,start=cursors[i],end=len(b),sha256=digest(b)))
                cursors[i]=len(b)
            if i==1:
                complete=re.findall(rb"CRE_SOAK_SAMPLE i=(\d+) uptime=([\d.]+) ops=(\d+) bound=1 mem_kib=(\d+)\r?\n",b)
                for sample in complete[interval_count:]:
                    record("guest_sample",dict(index=int(sample[0]),uptime=float(sample[1]),ops=int(sample[2]),mem_kib=int(sample[3])))
                interval_count=len(complete)
                prompt=b"crearm login:" in b and b"CRE_FINISHED" in b
        now=time.monotonic()
        if now>=next_host:
            record("host_sample",snapshot(pid))
            next_host=now+5
        if prompt or now-start>650:
            record("window",dict(complete=prompt,cursors=cursors))
            return
        time.sleep(.5)

mode=sys.argv[1]
check(mode in ("stress-ng","fio"),"mode")
board="raspi3b"
card=prepare(board)
shutil.copyfile("candidate-kernel","kernel")
pins=json.loads((OUT/"inputs.json").read_text())
pins["runtime_kernel"]=dict(sha256=digest(Path("kernel").read_bytes()),release=(OUT/"release").read_text().strip())
cpu_model=next((x.split(":",1)[1].strip() for x in Path("/proc/cpuinfo").read_text().splitlines() if x.startswith("model name") and ":" in x),"UNKNOWN")
quota=Path("/sys/fs/cgroup/cpu.max")
pins["host"]=dict(cpu_count=os.cpu_count(),clock_ticks=os.sysconf("SC_CLK_TCK"),kernel_release=os.uname().release,architecture=os.uname().machine,cpu_model=cpu_model,cpu_max=quota.read_text().strip() if quota.is_file() else "UNKNOWN",mode=mode)
(OUT/"inputs.json").write_text(json.dumps(pins,indent=2))
orig=digest(Path("board.dtb").read_bytes())
check(orig=="f8c5188a8e16ed64455491898fc9292f5a95e849e7e9909856c4198ff1b38a01","base tree")
if os.environ.get("PI_TAIL_ORDER") == "guest":
    # Separate configured guest candidate, not an unchanged stock DT.
    dt=Path("board.dtb")
    def fdt(*args):
        return subprocess.run(["fdtget",*args],capture_output=True,text=True)
    loc=fdt("-t","s",str(dt),"/aliases","i2c1")
    change={"baseline_sha256":orig,"alias":loc.stdout.strip(),"state":"unavailable"}
    if loc.returncode==0 and loc.stdout.strip().startswith("/soc/"):
        node=loc.stdout.strip()
        compatible=fdt("-t","s",str(dt),node,"compatible")
        status=fdt("-t","s",str(dt),node,"status")
        change.update(compatible=compatible.stdout.strip(),old_status=status.stdout.strip())
        if compatible.returncode==0 and "bcm2835-i2c" in compatible.stdout:
            if status.returncode==0 and status.stdout.strip()=="disabled":
                subprocess.run(["fdtput","-t","s",str(dt),node,"status","okay"],check=True)
                change["state"]="enabled"
            else:
                change["state"]="already-enabled-or-default"
    orig=digest(dt.read_bytes())
    change["configured_sha256"]=orig
    pins["guest_dt"]=change
    (OUT/"inputs.json").write_text(json.dumps(pins,indent=2))
    (OUT/"guest-dt.json").write_text(json.dumps(change,indent=2))
os.environ.update(CRE_SDIO="1",CRE_FAULT="normal")
d=OUT/mode
cmd=args_for(board,"original")
cmd[0]=str(Path("../bin/fixed",cmd[0]).resolve())
if os.environ.get("PI_TAIL_ORDER") == "guest":
    for bus in range(3):
        cmd += ["-device",f"tmp105,id=temp{bus},address=0x50,bus=i2c-bus.{bus}"]
i=cmd.index("-append")+1
cmd[i]=cmd[i].replace("ttyAMA1","ttyS0")+" 8250.nr_uarts=1 cresoak="+mode
# No high-volume controller trace during disk workloads; count qualification is a separate workcell.
run_capture(cmd,d,lambda record,size,pid:observe(d,record,pid),cpu_inventory=True,observe_pid=True,sensor_contrast=os.environ.get("PI_TAIL_ORDER")=="guest")
check(card_hash()==card and digest(Path("board.dtb").read_bytes())==orig,"input drift")
(d/"after.sha256").write_text(card)
rows=list(map(json.loads,(d/"qmp.jsonl").read_text().splitlines()))
b=(d/"uart1").read_bytes()
if os.environ.get("PI_TAIL_ORDER")=="guest":
    lines=b.replace(b"\r",b"").splitlines()
    reads=[line for line in lines if line.startswith(b"CRE_GUEST_I2C_READ ")]
    check(len(reads)==1 and re.fullmatch(rb"CRE_GUEST_I2C_READ path=/sys/bus/i2c/devices/1-0050/hwmon/hwmon[0-9]+/temp1_input first=23500 second=23500",reads[0]),"bus 1 temperature")
    check([x for x in lines if x.startswith(b"CRE_GUEST_I2C_ABSENT_ADDRESS_READ_COUNT ")]==[b"CRE_GUEST_I2C_ABSENT_ADDRESS_READ_COUNT /sys/bus/i2c/devices/i2c-1 count=0"],"negative address")
    check(b"CRE_GUEST_I2C_CLEANUP_UNAVAILABLE" not in b,"sensor cleanup")
check(not any(r.get("rx",{}).get("event")=="RESET" for r in rows),"reset")
check([r["exit"] for r in rows if "exit" in r]==[0],"clean host exit")
check([r["window"]["complete"] for r in rows if "window" in r]==[True],"terminal window")
ids=re.findall(rb"CRE_(?:BOOT|AFTER) ([0-9a-f-]{36})",b)
beg=re.findall(rb"CRE_SOAK_(?:BEGIN|END) mode=([\w-]+) boot=([0-9a-f-]{36})",b)
check(len(ids)==2 and len(set(ids))==1 and beg==[(mode.encode(),ids[0])]*2,"boot identity")
check(b"CRE_BOUND /sys/bus/sdio/drivers/cre_live" in b,"initial binding")
roots=re.findall(rb"CRE_(?:ROOT_BEFORE|ROOT_AFTER|SOAK_ROOT) ([^\r\n]+)",b)
check(len(roots)==3 and len(set(roots))==1 and b"ext4" in roots[0],"root witness")
check(("CRE_KERNEL "+pins["runtime_kernel"]["release"]).encode() in b,"runtime identity")
g=[(x["ns"],x["guest_sample"]) for x in rows if "guest_sample" in x]
check(len(g)==13 and [s["index"] for _,s in g]==list(range(13)),"complete intervals")
# Independent raw completeness cross-check; memory/disk cannot silently disappear.
check(all(s["mem_kib"]>0 for _,s in g),"positive guest memory")
ds=re.findall(rb"CRE_SOAK_DISK i=(\d+) (\d+) (\d+) mmcblk0 ([0-9 ]+)\r?\n",b)
cs=re.findall(rb"CRE_SOAK_CPU i=(\d+) cpu +([0-9 ]+)\r?\n",b)
check(len(ds)==len(cs)==13 and [int(x[0]) for x in ds]==list(range(13)) and [int(x[0]) for x in cs]==list(range(13)),"complete disk/CPU observations")
disk=[list(map(int,x[3].split())) for x in ds]
guest_cpu=[list(map(int,x[1].split())) for x in cs]
check(all(len(x)>=11 for x in disk) and all(len(x)>=8 for x in guest_cpu),"counter fields")
psi={}
for device in ("cpu","memory","io"):
    available=set(map(int,re.findall(rb"CRE_SOAK_PSI i=(\d+) "+device.encode()+rb" ",b)))
    missing=set(map(int,re.findall(rb"CRE_SOAK_PSI_UNAVAILABLE i=(\d+) "+device.encode()+rb"\r?\n",b)))
    check(not (available&missing) and available|missing==set(range(13)),"PSI capability witness")
    psi[device]="available" if len(available)==13 else ("unavailable" if len(missing)==13 else "mixed")
span=g[-1][1]["uptime"]-g[0][1]["uptime"]
wall=(g[-1][0]-g[0][0])/1e9
check(span>=239 and wall>=180,"bounded sustained window, independent host clock")
rates=[(c["ops"]-a["ops"])/(c["uptime"]-a["uptime"]) for (_,a),(_,c) in zip(g,g[1:])]
check(all(x>=0 for x in rates),"counter order")
check(all(x>0 for x in rates) if mode!="idle" else all(x==0 for x in rates),"workload progress")
hosts=[(x["ns"],x["host_sample"]) for x in rows if "host_sample" in x and g[0][0]<=x["ns"]<=g[-1][0]]
check(len(hosts)>=20,"host samples")
h0,h1=hosts[0],hosts[-1]
cpu_delta=[y-x for x,y in zip(guest_cpu[0],guest_cpu[-1])]
check(all(x>=0 for x in cpu_delta) and sum(cpu_delta[:8])>0,"CPU monotonic")
disk_delta=[y-x for x,y in zip(disk[0],disk[-1])]
check(all(disk_delta[i]>=0 for i in [0,2,4,6,9,10]),"disk monotonic")
summary=dict(mode=mode,guest_disk_read_sectors=disk_delta[2],guest_disk_write_sectors=disk_delta[6],guest_cpu_busy_fraction=sum(cpu_delta[i] for i in [0,1,2,5,6,7])/sum(cpu_delta[:8]),guest_iowait_fraction=cpu_delta[4]/sum(cpu_delta[:8]),guest_psi=psi,guest_seconds=span,host_seconds=wall,guest_cycles_per_second=rates,
             median_guest_cycles_s=statistics.median(rates),sample_count=len(g),host_sample_count=len(hosts),
             host_cpu_equivalent_cores=(h1[1]["cpu_ticks"]-h0[1]["cpu_ticks"])/pins["host"]["clock_ticks"]/((h1[0]-h0[0])/1e9),
             host_rss_kib_min=min(s["rss_kib"] for _,s in hosts),host_rss_kib_max=max(s["rss_kib"] for _,s in hosts),
             guest_available_kib_min=min(s["mem_kib"] for _,s in g))
(d/"summary.json").write_text(json.dumps(summary,indent=2)+"\n")
print(json.dumps(summary))
