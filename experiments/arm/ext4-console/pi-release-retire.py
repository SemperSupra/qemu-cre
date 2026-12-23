#!/usr/bin/env python3
"""Public synthetic paused QMP process identity/retirement preflight; not C1 admission."""
import json, os, select, subprocess, sys, time
from pathlib import Path

def need(ok,why):
    if not ok:
        raise RuntimeError(why)
def identity(pid):
    try:
        # /proc/stat comm can contain spaces; starttime is field 22.
        return (Path("/proc")/str(pid)/"stat").read_text().rsplit(")",1)[1].split()[19]
    except FileNotFoundError:
        return None

def run(binary,output):
    output.mkdir(parents=True,exist_ok=True)
    records=[]
    def record(kind,value):
        records.append({"ns":time.monotonic_ns(),kind:value})
    argv=[str(binary.resolve()),"-machine","raspi3b","-accel","tcg","-S","-display","none","-audio","none","-nic","none","-serial","none","-monitor","none","-qmp","stdio"]
    with (output/"stderr.txt").open("wb") as err:
        p=subprocess.Popen(argv,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=err)
        buf=b""
        def recv():
            nonlocal buf
            deadline=time.monotonic()+10
            while b"\n" not in buf:
                remaining=deadline-time.monotonic()
                need(remaining>0 and bool(select.select([p.stdout],[],[],remaining)[0]),"QMP timeout")
                chunk=os.read(p.stdout.fileno(),65536)
                need(bool(chunk),"QMP EOF")
                buf+=chunk
                need(len(buf)<1024*1024,"QMP bound")
            line,buf=buf.split(b"\n",1)
            obj=json.loads(line);record("rx",obj);return obj
        def call(cmd,n):
            msg={"execute":cmd,"id":n};record("tx",msg)
            p.stdin.write((json.dumps(msg)+"\n").encode());p.stdin.flush()
            for _ in range(32):
                obj=recv()
                if "event" in obj:continue
                need(obj.get("id")==n,"reply correlation")
                return obj
            raise RuntimeError("event cap")
        try:
            start=identity(p.pid);need(start is not None,"host start identity")
            record("host_start",{"pid":p.pid,"start_ticks":start,"exe":os.readlink("/proc/%d/exe"%p.pid)})
            need("QMP" in recv(),"greeting")
            need("return" in call("qmp_capabilities",1),"capabilities")
            status=call("query-status",2)["return"]
            need(status["running"] is False and status["status"] in ("prelaunch","paused"),"paused subject")
            cpus=call("query-cpus-fast",3)["return"]
            need(len(cpus)==4 and {c["cpu-index"] for c in cpus}==set(range(4)),"Pi3 CPU inventory")
            err_reply=call("query-cre-unsupported",4)
            need(err_reply.get("error",{}).get("class")=="CommandNotFound","unknown command refusal")
            need(identity(p.pid)==start and p.poll() is None,"same live host incarnation")
            record("host_before_quit",{"pid":p.pid,"start_ticks":start})
            need("return" in call("quit",5),"quit ACK")
            rc=p.wait(timeout=10)
            after=identity(p.pid)
            record("host_retired",{"pid":p.pid,"exit":rc,"observed_start_ticks":after})
            need(rc==0 and after!=start,"independent process retirement")
            record("scope","public synthetic paused QMP subject, no guest effect, no C1 assignment or workspace connection")
        finally:
            if p.poll() is None:
                p.kill();p.wait(timeout=10);record("cleanup_kill",p.returncode)
            (output/"qmp-host.jsonl").write_text("".join(json.dumps(x,sort_keys=True)+"\n" for x in records))
if __name__=="__main__":
    run(Path(sys.argv[1]),Path(sys.argv[2]))
