"""Public generic P3 fixture: wrong or missing ACK, bounded denial and separate cleanup."""
import hashlib
import json
import re
import socket
import subprocess
import time
from pathlib import Path
from mode_cycle_check import check
from negative_kms_check import verify
from hos_doe_host import connect
DEV={'plain':'virtio-gpu-pci','rutabaga':'virtio-gpu-rutabaga-pci,x-gfxstream-gles=on,x-gfxstream-composer=on,hostmem=256M'}
def need(ok,msg):
    if not ok: raise ValueError(msg)
def capture(profile):
    out=Path('out')/('scanout-'+profile);out.mkdir()
    cwd=Path.cwd();serial=cwd/('held-'+profile+'-serial.sock');qmp=cwd/('held-'+profile+'-qmp.sock')
    argv=['runtime/qemu-system-aarch64','-machine','virt','-cpu','max','-smp','2','-m','2048','-nodefaults','-nic','none','-display','none','-no-reboot','-kernel','kernel','-initrd','root.gz','-append','console=ttyAMA0 rdinit=/init panic=1','-serial',f'unix:{serial},server=on,wait=on','-qmp',f'unix:{qmp},server=on,wait=off','-device',DEV[profile]+',id=graphics','-trace','enable=virtio_gpu_*,file='+str(out/'gpu')]
    (out/'argv.json').write_text(json.dumps(argv));qlog=[];frames=[];held=[];result={};ss=qs=sf=qf=None
    with (out/'host').open('wb') as log,(out/'serial').open('wb') as slog:
        proc=subprocess.Popen(argv,stdout=log,stderr=subprocess.STDOUT)
        try:
            ss=connect(serial,proc);qs=connect(qmp,proc);sf=ss.makefile('rb');qf=qs.makefile('rwb',buffering=0);qs.settimeout(4)
            greeting=json.loads(qf.readline());qlog.append(greeting);need('QMP' in greeting,'QMP greeting')
            def call(name,args=None):
                req={'execute':name,'id':len(qlog)}
                if args is not None:req['arguments']=args
                qlog.append({'request':req});qf.write((json.dumps(req)+'\n').encode())
                while True:
                    line=qf.readline();need(line,'QMP EOF');rep=json.loads(line);qlog.append(rep)
                    if rep.get('id')==req['id']:need('return' in rep,'QMP error');return req['id'],rep['return']
            call('qmp_capabilities');_,dev=call('qom-list',{'path':'/machine/peripheral'});need(any(x['name']=='graphics' and x['type']==f'child<{DEV[profile].split(",")[0]}>' for x in dev),'QOM backend')
            deadline=time.monotonic()+240;terminal=False;nonces=set()
            while time.monotonic()<deadline:
                raw=sf.readline()
                if not raw:break
                slog.write(raw);slog.flush();line=raw.decode(errors='replace').strip()
                if m:=re.fullmatch(r'FRAME_READY (\d+) (\d+) (\d+) (\d+)',line):
                    i,p,w,h=map(int,m.groups());need(i==len(frames) and i<12,'frame order')
                    file=(out/f'frame{i}.ppm').resolve();rec=dict(frame=i,pattern=p,width=w,height=h)
                    for attempt in range(5):
                        req,_=call('screendump',{'filename':str(file)});data=file.read_bytes()
                        if check(data,p,w,h)['matched']:break
                        time.sleep(.25)
                    rec.update(qmp_id=req,sha256=hashlib.sha256(data).hexdigest(),matched=check(data,p,w,h)['matched']);frames.append(rec);need(rec['matched'],'regular pixel mismatch')
                if m:=re.fullmatch(r'P2_READY (\d+) ([0-9a-f]{32}) (\d+) (\d+) (\d+)',line):
                    arrival=time.monotonic_ns();e=int(m[1]);nonce=m[2];p,w,h=map(int,m.groups()[2:])
                    need(e==len(held) and e in (0,1) and nonce not in nonces and p==e*4+2 and (w,h)==((1280,800) if e==0 else (1920,1080)),'held identity')
                    nonces.add(nonce);file=(out/f'held{e}.ppm').resolve()
                    rec=dict(epoch=e,nonce=nonce,pattern=p,width=w,height=h,request_ns=arrival);held.append(rec)
                    qs.settimeout(1)
                    req,_=call('screendump',{'filename':str(file)});data=file.read_bytes();match=check(data,p,w,h)['matched'];captured=time.monotonic_ns()
                    rec.update(qmp_id=req,sha256=hashlib.sha256(data).hexdigest(),matched=match,capture_ns=captured)
                    need(match and captured-arrival<=1_000_000_000,'held pixel/ACK deadline')
                    # The serial peer may only receive ACK after the actual QMP pixel proof.
                    if e==0:
                        wrong=('0' if nonce[0]!='0' else '1')+nonce[1:]
                        ss.settimeout(1);ss.sendall(('A'+wrong).encode());rec['sent_nonce']=wrong;rec['action_ns']=time.monotonic_ns()
                        need(rec['action_ns']-arrival<=1_000_000_000,'wrong ACK write deadline')
                    else:
                        rec['sent_nonce']=None;rec['action_ns']=time.monotonic_ns()
                    rec['policy']='WRONG' if e==0 else 'TIMEOUT'
                    ss.settimeout(45);qs.settimeout(4)
                if line=='SCANOUT_END retired 0':terminal=True;break
                if line.startswith('SCANOUT_END '):raise ValueError(line)
            need(terminal,'guest terminal');result['natural_exit']=proc.wait(timeout=15);need(result['natural_exit']==0,'host exit')
            result['scope_pass']=True
        except Exception as exc:
            result.update(scope_pass=False,error=str(exc));print(profile,'FAIL',repr(exc),flush=True)
        finally:
            (out/'qmp.json').write_text(json.dumps(qlog,indent=2));(out/'frames.json').write_text(json.dumps(frames,indent=2));(out/'held.json').write_text(json.dumps(held,indent=2))
            for handle in (sf,qf,ss,qs):
                if handle is not None:handle.close()
            if proc.poll() is None:
                proc.terminate()
                try:proc.wait(5)
                except subprocess.TimeoutExpired:proc.kill();proc.wait()
            result['final_returncode']=proc.returncode
            for path in (serial,qmp):path.unlink(missing_ok=True)
    (out/'summary.json').write_text(json.dumps(result,indent=2))
    if result.get('scope_pass'):
        try:report=verify(out,profile);(out/'p3.json').write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
        except Exception as exc:print(profile,'AUDIT FAIL',repr(exc),flush=True);return False
    return result.get('scope_pass',False)
if __name__=='__main__':
    outcomes=[capture(profile) for profile in ('plain','rutabaga')]
    if not all(outcomes):raise SystemExit('P3 negative ACK not demonstrated for both backends')
