#!/usr/bin/env python3
"""Read-only public runner capability census, no host identifiers or secrets."""
import json, os, pathlib, platform, sys
def read(p):
    try:return pathlib.Path(p).read_text().strip()
    except OSError:return "UNKNOWN"
def first(lines,key):
    return next((s.split(":",1)[1].strip() for s in lines.splitlines() if s.startswith(key) and ":" in s),"UNKNOWN")
def limit(name):
    # Explicitly record whether the mounted cgroup v2 root or process group exposes the limit.
    base=pathlib.Path("/sys/fs/cgroup")
    lines=read("/proc/self/cgroup").splitlines()
    group=next((x.split(":",2)[2] for x in lines if x.startswith("0::")),"")
    candidates=[("process-group",base/group.lstrip("/")/name),("mount-root",base/name)]
    for scope,path in candidates:
        value=read(path)
        if value!="UNKNOWN":return {"scope":scope,"value":value}
    return {"scope":"unavailable","value":"UNKNOWN"}
def main():
    block=int(sys.argv[1]);lane=sys.argv[2]
    assert block in (1,2) and lane in ("cpu","file")
    st=os.statvfs(".")
    census={"schema":1,"block":block,"lane":lane,"cpu_model":first(read("/proc/cpuinfo"),"model name"),
       "architecture":platform.machine(),"kernel_release":platform.release(),"python":platform.python_version(),
       "logical_cpu_count":os.cpu_count(),"affinity_count":len(os.sched_getaffinity(0)),
       "cpu_max":limit("cpu.max"),"memory_max":limit("memory.max"),
       "mem_total":first(read("/proc/meminfo"),"MemTotal"),"workspace_block_size":st.f_frsize,
       "workspace_free_bytes":st.f_bavail*st.f_frsize,
       "image_os":os.environ.get("ImageOS","UNKNOWN"),"image_version":os.environ.get("ImageVersion","UNKNOWN")}
    print(json.dumps(census,sort_keys=True,indent=2))
if __name__=="__main__":main()
