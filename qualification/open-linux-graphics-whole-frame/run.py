# SPDX-License-Identifier: MIT
"""Bounded ordinary local VM graphics output check; fixed display-only QMP commands."""
import hashlib, json, os, pathlib, re, signal, socket, subprocess, sys, time
root=pathlib.Path("evidence").resolve()
cell=sys.argv[1]
if cell not in ("baseline","no-cursor"): raise SystemExit("unsupported fixture")
serial=root/"serial.txt"
sockpath="/tmp/cre-open-graphics-qmp.sock"
receipt={"cell":cell,"result":"FAIL","scope":"ordinary stock Linux full-frame four-quadrant scanout observations; GPU hardware not qualified","hardware_qualified":False}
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
def check_screen(index, elapsed):
    p=root/f"screen-{index}.ppm";qmp("screendump",{"filename":str(p)})
    data=p.read_bytes()
    m=re.match(rb"P6\s+(\d+)\s+(\d+)\s+255\s",data);require(m,"PPM header")
    w,h=map(int,m.groups());raw=data[m.end():];require(64<=w<=4096 and 64<=h<=4096 and len(raw)==w*h*3,"PPM size")
    red,cyan,blue,yellow=(bytes(v) for v in [(255,0,0),(0,255,255),(0,0,255),(255,255,0)])
    top=red*(w//2)+cyan*(w-w//2);bottom=blue*(w//2)+yellow*(w-w//2)
    bad=0; xmin=w; xmax=-1; ymin=h; ymax=-1
    for y in range(h):
        row=raw[y*w*3:(y+1)*w*3]; exp=top if y<h//2 else bottom
        if row==exp: continue
        for x in range(w):
            if row[x*3:x*3+3]!=exp[x*3:x*3+3]:
                bad+=1;xmin=min(xmin,x);xmax=max(xmax,x);ymin=min(ymin,y);ymax=max(ymax,y)
    return {"file":p.name,"width":w,"height":h,"checked_pixels":w*h,"mismatch_pixels":bad,"mismatch_bbox":None if bad==0 else [xmin,ymin,xmax,ymax],"elapsed_since_observed_exit_s":elapsed,"sha256":hashlib.sha256(data).hexdigest()}
def main():
    q=["qemu-system-x86_64","-machine","q35,accel=tcg","-m","1536","-smp","2","-nodefaults","-nic","none","-monitor","none","-qmp","unix:"+sockpath+",server=on,wait=off","-serial","file:"+str(serial),"-kernel","kernel","-initrd","guest.cpio.gz","-append","console=ttyS0,115200 rdinit=/init quiet"]
    if cell=="no-cursor": q[-1]+=" vt.global_cursor_default=0"
    env=os.environ.copy()
    q+=["-device","virtio-vga","-display","none"]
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
                    require("FB_GEOMETRY=" in log,"framebuffer geometry absent")
                    c=re.search(r"^GUEST_CMDLINE=(.*)$",log,re.M);require(c,"guest command line receipt missing")
                    boot=c.group(1).strip();receipt["guest_cmdline"]=boot
                    require(("vt.global_cursor_default=0" in boot.split())==(cell=="no-cursor"),"wrong guest condition")
                    start=time.monotonic();receipt["frames"]=[]
                    for index,delay in enumerate((0.25,0.50,0.50,0.75)):
                        time.sleep(delay);receipt["frames"].append(check_screen(index,time.monotonic()-start))
                    require(len(receipt["frames"])==4 and all(f["mismatch_pixels"]==0 for f in receipt["frames"]),"full-frame mismatch")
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
