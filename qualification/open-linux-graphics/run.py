# SPDX-License-Identifier: MIT
"""Bounded ordinary local VM graphics output check; fixed display-only QMP commands."""
import json, os, pathlib, re, signal, socket, subprocess, sys, time
root=pathlib.Path("evidence").resolve()
cell=sys.argv[1]
serial=root/"serial.txt"
sockpath="/tmp/cre-open-graphics-qmp.sock"
receipt={"cell":cell,"result":"FAIL","scope":"ordinary stock Linux graphics fixture; GPU hardware not qualified","hardware_qualified":False}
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
    # Center half of each half-frame, avoiding framebuffer borders.
    checked=0;bad=0;red=bytes((255,0,0));cyan=bytes((0,255,255))
    for y in range(h//4,3*h//4):
        for x in range(w//8,3*w//8):
            checked+=1;bad+=raw[(y*w+x)*3:(y*w+x)*3+3]!=red
        for x in range(5*w//8,7*w//8):
            checked+=1;bad+=raw[(y*w+x)*3:(y*w+x)*3+3]!=cyan
    receipt.update(width=w,height=h,checked_pixels=checked,mismatch_pixels=bad)
    require(checked>0 and bad==0,"scanout center regions differ")
def check_bytes(log):
    m=re.search(r"PIXELS=([0-9a-fA-F]+)",log); require(m,"no pixel receipt")
    raw=bytes.fromhex(m.group(1))
    exp=bytes((0,255,255,255))*64 if cell=="virgl" else bytes((255,0,0,255))*187
    (root/"image.rgba").write_bytes(raw)
    receipt.update(expected_pixels=len(exp)//4,actual_bytes=len(raw),byte_exact=raw==exp)
    require(raw==exp,"pixel mismatch")
    if cell=="virgl": require(re.search(r"GL_RENDERER=.*virgl",log,re.I),"VirGL identity missing")
    else:require(re.search(r"VK_DRIVER_ID=22\b",log),"Venus identity missing")
def main():
    q=["qemu-system-x86_64","-machine","q35,accel=tcg","-m","1536","-smp","2","-nodefaults","-nic","none","-monitor","none","-qmp","unix:"+sockpath+",server=on,wait=off","-serial","file:"+str(serial),"-kernel","kernel","-initrd","guest.cpio.gz","-append","console=ttyS0,115200 rdinit=/init quiet"]
    env=os.environ.copy()
    if cell=="2d":q+=["-device","virtio-vga","-display","none"]
    elif cell in ("virgl","venus"):
        q+=["-device","virtio-vga-gl" if cell=="virgl" else "virtio-vga-gl,blob=true,hostmem=256M,venus=true","-display","gtk,gl=on"]
        q=["xvfb-run","-a","-s","-screen 0 1024x768x24 +extension GLX"]+q
        env["LIBGL_ALWAYS_SOFTWARE"]="1"
        if cell=="venus":
            paths=list(pathlib.Path("/usr/share/vulkan/icd.d").glob("lvp_icd*.json"));require(len(paths)==1,"host LavaPipe ICD missing/ambiguous")
            env["VK_DRIVER_FILES"]=str(paths[0]);env["VK_ICD_FILENAMES"]=str(paths[0])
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
