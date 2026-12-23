"""Independent ordered raw serial oracle for genuine pending KMS dependency, not timing."""
import argparse,json,re
from pathlib import Path
TAGS=('P1_BEGIN ','P1_CREATE ','P1_PRIME ','P1_ATTACH ','P1_EXPORT ','P1_INFO ','P1_ATOMIC ','P1_HELD ','P1_SIGNAL ','P1_FLIP ','P1_CLOSE ','P1_RETIRE ','P1_END ','P1_CLEANUP_SIGNAL ')
def need(ok,msg):
    if not ok:raise ValueError(msg)
def verify(s):
    lines=s.splitlines();rows=[x for x in lines if x.startswith(TAGS)];idx=0
    def take(pattern):
        nonlocal idx
        need(idx<len(rows),'missing '+pattern);m=re.fullmatch(pattern,rows[idx]);need(m is not None,'expected '+pattern+' got '+rows[idx]);idx+=1;return tuple(map(int,m.groups()))
    for driver in ('virtio_gpu','vgem'):need(any(re.fullmatch(r'P1_DEVICE \d+ 0 0 '+driver,l) for l in lines),'actual device '+driver)
    cap=[int(m.group(1)) for l in lines if (m:=re.fullmatch(r'P1_DRIVERS virtio_gpu vgem (\d+)',l))];need(len(cap)==1 and cap[0]&2,'vgem PRIME export cap')
    need(lines.count('P1_DEVICE_CLOSE 0')==1 and lines.count('SCANOUT_END retired 0')==1,'retirement terminal')
    frames=[tuple(map(int,m.groups())) for l in lines if (m:=re.fullmatch(r'FRAME_READY (\d+) (\d+) (\d+) (\d+)',l))];need(len(frames)==12,'12 frame candidates')
    reports=[]
    for e,hold in ((0,100),(1,250)):
        start=e*6;f=e*4;plane,crtc,fb=take(rf'P1_BEGIN {e} {start+5} {hold} (\d+) (\d+) (\d+)');need(min(plane,crtc,fb)>0,'KMS identity')
        handle,pitch,size=take(rf'P1_CREATE {e} 0 0 (\d+) (\d+) (\d+)');need(handle>0 and pitch>=256 and size>=pitch*64,'owned source buffer');dmabuf,=take(rf'P1_PRIME {e} 0 0 (\d+)');fence,=take(rf'P1_ATTACH {e} 0 0 (\d+)');need(fence>0,'vgem fence');inp,=take(rf'P1_EXPORT {e} 0 0 (\d+)');need(inp!=dmabuf,'distinct input')
        count,=take(rf'P1_INFO {e} INPUT_INITIAL {inp} 0 0 0 (\d+)');need(count>0,'pending source')
        out,=take(rf'P1_ATOMIC {e} 0 0 {inp} (\d+) {start+6}');need(out not in (inp,dmabuf),'distinct returned output')
        take(rf'P1_HELD {e} {hold} 0 0 0 0 0');count2,=take(rf'P1_INFO {e} INPUT_HELD {inp} 0 0 0 (\d+)');need(count2==count,'held source count')
        oc,=take(rf'P1_INFO {e} OUTPUT_HELD {out} 0 0 0 (\d+)');need(oc>0,'pending output')
        take(rf'P1_SIGNAL {e} 0 0 {fence}');rc,=take(rf'P1_INFO {e} INPUT_RELEASED {inp} 0 0 1 (\d+)');need(rc==count,'released source count');rc,=take(rf'P1_INFO {e} OUTPUT_RELEASED {out} 0 0 1 (\d+)');need(rc==oc,'released output count');seq,secs,usec=take(rf'P1_FLIP {e} {start+6} {crtc} (\d+) (\d+) (\d+)');need(usec<1000000,'flip event timestamp')
        take(rf'P1_CLOSE {e} OUTPUT {out} 0');take(rf'P1_CLOSE {e} INPUT {inp} 0');take(rf'P1_CLOSE {e} DMABUF {dmabuf} 0');take(rf'P1_RETIRE {e} 0 0 {handle}');take(rf'P1_END {e} retired 0')
        desc=[(i,p,w,h) for i,p,w,h in frames if start<=i<start+6];need(len(desc)==6,'frame sequence');w,h=desc[0][2:];need((w,h)==((1280,800) if e==0 else (1920,1080)) and desc==[(start+i,p,w,h) for i,p in enumerate((f,f+1,f+1,f+1,f+2,f+3))],'frame shape/pattern sequence')
        def locate(pattern):
            hits=[i for i,l in enumerate(lines) if re.fullmatch(pattern,l)];need(len(hits)==1,'missing or duplicate '+pattern);return hits[0]
        # Control fence tokens and exact errno/unchanged framebuffer before the held dependency.
        olds=[]
        for i in range(6):
            hit=[m for l in lines if (m:=re.fullmatch(rf'READBACK {e} {start+i} {plane} (\d+) (\d+)',l))];need(len(hit)==1 and hit[0][1]==hit[0][2],'KMS framebuffer equality');olds.append(int(hit[0][1]))
        need(len(set((olds[0],olds[1],olds[4],olds[5])))==4 and olds[1]==olds[2]==olds[3] and olds[5]==fb,'old/new distinct framebuffer identities')
        ordered=[locate(rf'FRAME_READY {start} {f} {w} {h}'),locate(rf'FENCE_SIGNALED {e} {start+1} 1 [1-9]\d*'),locate(rf'REJECTED {e} {start+2} -1 22 -1'),locate(rf'NO_EVENT {e} {start+2} 0'),locate(rf'REJECTED {e} {start+3} -1 22 -1'),locate(rf'NO_EVENT {e} {start+3} 0'),locate(rf'INPUT_VALID {e} {start+4} \d+ 1 [1-9]\d*'),locate(rf'FENCE_SIGNALED {e} {start+4} 1 [1-9]\d*'),locate(rf'FRAME_READY {start+4} {f+2} {w} {h}'),locate(rf'P1_BEGIN {e} {start+5} {hold} {plane} {crtc} {fb}'),locate(rf'P1_END {e} retired 0'),locate(rf'READBACK {e} {start+5} {plane} {fb} {fb}'),locate(rf'FRAME_READY {start+5} {f+3} {w} {h}'),locate(rf'EPOCH_RETIRED {e}')];need(ordered==sorted(ordered) and len(set(ordered))==len(ordered),'control/pending/frame ordering')
        reports.append(dict(epoch=e,sample=start+5,hold_requested_ms=hold,vgem_handle=handle,vgem_fence=fence,input_fd=inp,output_fd=out,framebuffer=fb,crtc=crtc,flip_token=start+6,flip_seq=seq))
    need(idx==len(rows),'extra P1 markers');need([x[0] for x in frames]==list(range(12)),'frame order');return dict(scope='generic KMS pending input dependency; requested poll, not latency or held visual observation',cases=reports,frames=frames)
def events(s,profile):
    try:verify(s);return profile in ('plain','rutabaga')
    except ValueError:return False
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('serial',type=Path);a=p.parse_args();print(json.dumps(verify(a.serial.read_text()),indent=2,sort_keys=True))
