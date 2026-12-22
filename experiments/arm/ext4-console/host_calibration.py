#!/usr/bin/env python3
"""Bounded host-only CPU/hash and ordinary-file calibration, no guest or target access."""
import argparse, concurrent.futures, hashlib, json, os, platform, tempfile, time
from pathlib import Path

PAYLOAD=bytes(range(256))*16384
WANT=hashlib.sha256(PAYLOAD).hexdigest()
MIB=len(PAYLOAD)//(1024*1024)
def read_cap(path):
    try:return Path(path).read_text().strip()[:4096]
    except OSError:return "UNKNOWN"
def host():
    cpu=next((x.split(":",1)[1].strip() for x in read_cap("/proc/cpuinfo").splitlines() if x.startswith("model name") and ":" in x),"UNKNOWN")
    return dict(cpu_model=cpu,cpu_count=os.cpu_count(),affinity_count=len(os.sched_getaffinity(0)),cpu_max=read_cap("/sys/fs/cgroup/cpu.max"),kernel=platform.release(),host_psi={k:read_cap("/proc/pressure/"+k) for k in ("cpu","memory","io")})
def cpu_batch(workers,cycles):
    def work(n):
        for _ in range(n):
            if hashlib.sha256(PAYLOAD).hexdigest()!=WANT:raise ValueError("hash mismatch")
        return n
    begin=time.monotonic(); cpu=time.process_time()
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        counts=list(pool.map(work,[cycles//workers]*workers))
    return dict(ops=sum(counts),seconds=time.monotonic()-begin,process_cpu_seconds=time.process_time()-cpu,tail_sync_seconds=None)
def file_batch(policy,cycles,root):
    with tempfile.TemporaryDirectory(dir=root,prefix="pi8-host-cal-") as d:
        path=Path(d)/"payload.bin"
        begin=time.monotonic(); cpu=time.process_time()
        for _ in range(cycles):
            with path.open("wb") as file:
                file.write(PAYLOAD);file.flush()
                if policy=="fdatasync":os.fdatasync(file.fileno())
            if hashlib.sha256(path.read_bytes()).hexdigest()!=WANT:raise ValueError("readback mismatch")
        seconds=time.monotonic()-begin
        start_sync=time.monotonic()
        with path.open("rb+") as file:os.fdatasync(file.fileno())
        return dict(ops=cycles,seconds=seconds,process_cpu_seconds=time.process_time()-cpu,tail_sync_seconds=time.monotonic()-start_sync)
def run(lane,small,root):
    order=["single","dual","dual","single"] if lane=="cpu" else ["buffered","fdatasync","fdatasync","buffered"]
    cycles=(4 if small else 512) if lane=="cpu" else (2 if small else 32)
    rows=[]
    for i,mode in enumerate(order):
        pre=host()
        value=cpu_batch(1 if mode=="single" else 2,cycles) if lane=="cpu" else file_batch(mode,cycles,root)
        rows.append(dict(index=i,mode=mode,logical_mib=cycles*MIB,logical_mib_s=cycles*MIB/value["seconds"],before=pre,after=host(),**value))
    return dict(scope="HOST_ONLY_SYNTHETIC_CALIBRATION",lane=lane,small=small,payload_sha256=WANT,rows=rows)
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("lane",choices=["cpu","file"])
    ap.add_argument("--selftest",action="store_true");args=ap.parse_args()
    print(json.dumps(run(args.lane,args.selftest,os.environ.get("RUNNER_TEMP")),indent=2,sort_keys=True,allow_nan=False))
