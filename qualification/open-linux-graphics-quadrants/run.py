# SPDX-License-Identifier: MIT
"""Bounded ordinary local VM graphics output check; fixed display-only QMP commands."""
import json, os, pathlib, re, signal, socket, subprocess, sys, time
root=pathlib.Path("evidence").resolve()
cell=sys.argv[1]
if cell not in ("2d","virgl"): raise SystemExit("unsupported fixture")
serial=root/"serial.txt"
sockpath="/tmp/cre-open-graphics-qmp.sock"
receipt={"cell":cell,"result":"FAIL","scope":"ordinary stock Linux four-quadrant graphics fixture; GPU hardware not qualified","hardware_qualified":False}
def qmp(command,arguments=None):
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(8);s.connect(sockpath)
        with s.makefile("rwb") as stream:
            json.loads(stream.readline())
            def send(body):
                stream.write((json.dumps(body)+"\n").encode());stream.flush()
                while True:
                    line=stream.readline()
                    if not line:raise RuntimeError("QMP closed")
                    r=json.loads(line)
                    if "error" in r:raise RuntimeError(str(r["error"]))
                    if "return" in r:return r["return"]
            send({"execute":"qmp_capabilities"})
            body={"execute":command}
            if arguments is not None:body["arguments"]=arguments
            return send(body)
def require(value, reason):
    if not value: raise RuntimeError(reason)
def check_screen():
    p=root/"screen.ppm";qmp("screendump",{"filename":str(p)})
    data=p.read_bytes()
    m=re.match(rb"P6\s+(\d+)\s+(\d+)\s+255\s",data);require(m,"PPM header")
    w,h=map(int,m.groups());raw=data[m.end():];require(len(raw)==w*h*3,"PPM size")
    # Interior of each quadrant; compare independently with fixed RGB values.
    colors=[(255,0,0),(0,255,255),(0,0,255),(255,255,0)]
    counts=[]
    for i, color in enumerate(colors):
        x0=w*(1+4*(i%2))//8; x1=w*(3+4*(i%2))//8
        y0=h*(1+4*(i//2))//8; y1=h*(3+4*(i//2))//8
        checked=0;bad=0
        for y in range(y0,y1):
            for x in range(x0,x1):
                checked+=1;bad+=raw[(y*w+x)*3:(y*w+x)*3+3]!=bytes(color)
        counts.append({"quadrant":i,"checked":checked,"mismatches":bad})
    receipt.update(width=w,height=h,quadrants=counts,checked_pixels=sum(z["checked"] for z in counts),mismatch_pixels=sum(z["mismatches"] for z in counts))
    require(all(z["checked"]>0 and z["mismatches"]==0 for z in counts),"scanout quadrant differs")
def check_bytes(log):
    m=re.search(r"PIXELS=([0-9a-fA-F]+)",log); require(m,"no pixel receipt")
    raw=bytes.fromhex(m.group(1))
    colors=[(255,0,0,255),(0,255,255,255),(0,0,255,255),(255,255,0,255)]
    exp=b"".join(bytes(colors[2*(y//8)+(x//8)]) for y in range(16) for x in range(16))
    (root/"image.rgba").write_bytes(raw)
    receipt.update(expected_pixels=len(exp)//4,actual_bytes=len(raw),byte_exact=raw==exp)
    require(raw==exp,"pixel mismatch")
    require(re.search(r"GL_RENDERER=.*virgl",log,re.I),"VirGL identity missing")
def main():
    q=["qemu-system-x86_64","-machine","q35,accel=tcg","-m","1536","-smp","2","-nodefaults","-nic","none","-monitor","none","-qmp","unix:"+sockpath+",server=on,wait=off","-serial","file:"+str(serial),"-kernel","kernel","-initrd","guest.cpio.gz","-append","console=ttyS0,115200 rdinit=/init quiet"]
    env=os.environ.copy()
    if cell=="2d":q+=["-device","virtio-vga","-display","none"]
    elif cell=="virgl":
        q+=["-device","virtio-vga-gl","-display","gtk,gl=on"]
        q=["xvfb-run","-a","-s","-screen 0 1024x768x24 +extension GLX"]+q
        env["LIBGL_ALWAYS_SOFTWARE"]="1"
    else: raise RuntimeError("unknown fixture")
    receipt["software_host_requested"]=cell!="2d"
    receipt["host_render_nodes"]=len(list(pathlib.Path("/dev/dri").glob("renderD*")))
    receipt["command"]=q
    with (root/"qemu-stderr.txt").open("wb") as err:
        proc=subprocess.Popen(q,stderr=err,stdout=err,env=env,start_new_session=True)
        try:
            until=time.monotonic()+180
            while time.monotonic()<until:
                log=serial.read_text(errors="replace") if serial.exists() else ""
                m=re.search(r"FIXTURE_EXIT=(\d+)",log)
                if m:
                    receipt["guest_fixture_exit"]=int(m.group(1));require(int(m.group(1))==0,"guest fixture failed")
                    if cell=="2d":
                        require("FB_GEOMETRY=" in log,"framebuffer geometry absent");time.sleep(2);check_screen()
                    else:check_bytes(log)
                    receipt["result"]="PASS";return
                require(proc.poll() is None,"VM exited before fixture result")
                time.sleep(1)
            raise RuntimeError("bounded guest fixture timed out")
        finally:
            if proc.poll() is None:
                try:qmp("quit")
                except Exception:pass
                try:proc.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid,signal.SIGTERM)
                    try:proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:os.killpg(proc.pid,signal.SIGKILL);proc.wait()
if __name__=="__main__":
    try:main()
    except Exception as e:receipt["reason"]=str(e);receipt["result"]="FAIL"
    finally:
        (root/"result.json").write_text(json.dumps(receipt,sort_keys=True,indent=2)+"\n")
    sys.exit(0 if receipt["result"]=="PASS" else 1)
