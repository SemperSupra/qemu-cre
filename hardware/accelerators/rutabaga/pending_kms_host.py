"""Boot a fresh generic guest and capture ordinary QEMU display output."""
import json
import os
import re
import socket
import subprocess
import time
from pathlib import Path
from mode_cycle_check import check
from pending_kms_check import events,verify
PROFILE=os.environ["profile"]
if PROFILE not in ("plain","rutabaga"):raise ValueError("profile")
FRAMES=list(range(12))

def run(name,device):
    out=Path('out')/name
    out.mkdir()
    sock=Path.cwd()/('scanout-'+name+'.sock')
    serial=out/'serial'
    qemu=['runtime/qemu-system-aarch64','-machine','virt','-cpu','max','-smp','2','-m','2048',
          '-nodefaults','-nic','none','-display','none','-no-reboot',
          '-kernel','kernel','-initrd','root.gz','-append','console=ttyAMA0 rdinit=/init panic=1',
          '-serial','file:'+str(serial),'-device',device,
          '-trace','enable=virtio_gpu_*,file='+str(out/'gpu'),'-qmp','unix:'+str(sock)+',server=on,wait=off']
    (out/'argv.json').write_text(json.dumps(qemu,indent=2))
    results=[]
    receipts=[]
    with (out/'host').open('wb') as log:
        proc=subprocess.Popen(qemu,stdout=log,stderr=subprocess.STDOUT)
        try:
            until=time.monotonic()+240
            client=None
            while proc.poll() is None and time.monotonic()<until:
                if client is None and sock.exists():
                    client=socket.socket(socket.AF_UNIX)
                    client.settimeout(4)
                    client.connect(str(sock))
                    stream=client.makefile('rwb',buffering=0)
                    hello=json.loads(stream.readline())
                    receipts.append(hello)
                    def command(execute,arguments=None):
                        query=dict(execute=execute,id=len(receipts))
                        if arguments is not None:query['arguments']=arguments
                        receipts.append({'request':query})
                        stream.write((json.dumps(query)+'\n').encode())
                        while True:
                            answer=json.loads(stream.readline())
                            receipts.append(answer)
                            if answer.get('id')==query['id']:return answer
                    reply=command('qmp_capabilities')
                    if 'error' in reply: raise ValueError('QMP unavailable')
                s=serial.read_text(errors='replace') if serial.exists() else ''
                for m in re.finditer(r'^FRAME_READY (\d+) (\d+) (\d+) (\d+)\s*$',s,re.M):
                    frame,pattern,w,h=map(int,m.groups())
                    if any(r['frame']==frame for r in results):continue
                    record=dict(frame=frame,pattern=pattern,width=w,height=h,matched=False)
                    file=(out/f'frame{frame}.ppm').resolve()
                    if client and frame in FRAMES and 64<=w<=1920 and 64<=h<=1080:
                        for retry in range(5):
                            reply=command('screendump',{'filename':str(file)})
                            if 'error' in reply:
                                record['qmp_error']=reply['error'];break
                            try:
                                record.update(check(file.read_bytes(),pattern,w,h))
                            except (OSError,ValueError) as err:
                                record['error']=str(err)
                            if record['matched']:break
                            time.sleep(.5)
                    results.append(record)
                    print(name,record,flush=True)
                time.sleep(.1)
            if proc.poll() is None:
                proc.terminate()
                timed_out=True
                try:proc.wait(5)
                except subprocess.TimeoutExpired:proc.kill();proc.wait()
            else:timed_out=False
        except Exception as err:
            receipts.append(dict(observer_error=str(err)))
            timed_out=False
            proc.terminate()
            try:proc.wait(5)
            except subprocess.TimeoutExpired:proc.kill();proc.wait()
        finally:
            if client is not None:client.close()
    s=serial.read_text(errors='replace') if serial.exists() else ''
    terminal=re.findall(r'^SCANOUT_END (\S+) (\d+)\s*$',s,re.M)
    summary=dict(device=device,profile=PROFILE,frames=results,terminal=terminal,returncode=proc.returncode,timeout=timed_out,ordered_events=events(s,PROFILE))
    try:summary['p1_serial']=verify(s)
    except ValueError as exc:summary['p1_serial_error']=str(exc)
    summary['scope_pass']=(not timed_out and proc.returncode==0 and terminal==[('retired','0')] and
                           [r['frame'] for r in results]==FRAMES and all(r['matched'] for r in results) and summary['ordered_events'])
    (out/'qmp.json').write_text(json.dumps(receipts,indent=2)+'\n')
    (out/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    print(name,summary,flush=True)
    return summary

if __name__=='__main__':
    device={'plain':'virtio-gpu-pci','rutabaga':'virtio-gpu-rutabaga-pci,x-gfxstream-gles=on,x-gfxstream-composer=on,hostmem=256M'}[PROFILE]
    result=run('scanout-'+PROFILE,device)
    if not result['scope_pass']:raise SystemExit('pending KMS dependency not demonstrated')
