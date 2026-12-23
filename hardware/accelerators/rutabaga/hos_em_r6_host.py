"""One hosted allocation, both backends, same guest and executable. Serial ACK gates raw PPM capture."""
import argparse,gzip,hashlib,json,os,random,socket,subprocess,time
from pathlib import Path
from mode_cycle_check import check
from hos_observer_control import observe
from hos_em_r6_gate import Gate
DEV={'plain':'virtio-gpu-pci','rutabaga':'virtio-gpu-rutabaga-pci,x-gfxstream-gles=on,x-gfxstream-composer=on,hostmem=256M'}
SHAPES=((1280,800),(1920,1080))
def plan(block):
    if block not in range(1,5):raise ValueError('block')
    # Balanced whole-plot order, permuted once before any outcomes.
    orders=['plain','plain','rutabaga','rutabaga'];random.Random(20261223).shuffle(orders)
    first=orders[block-1];rng=random.Random(2026122300+block)
    return [first,'rutabaga' if first=='plain' else 'plain'],''.join(str(rng.randrange(2)) for _ in range(3))
def require(c,msg):
    if not c:raise ValueError(msg)
def connect(path,proc):
    deadline=time.monotonic()+30
    while time.monotonic()<deadline and proc.poll() is None:
        s=socket.socket(socket.AF_UNIX);s.settimeout(45)
        try:s.connect(str(path));return s
        except OSError:s.close();time.sleep(.1)
    raise RuntimeError('socket unavailable: '+str(path))
def capture(backend,order,root,trace):
    o=root/backend;o.mkdir();p=Path.cwd();serial=p/f'pilot-{backend}-serial.sock';qmp=p/f'pilot-{backend}-qmp.sock'
    argv=['runtime/qemu-system-aarch64','-machine','virt','-accel','tcg','-cpu','max','-smp','2','-m','2048','-nodefaults','-nic','none','-display','none','-no-reboot','-kernel','kernel','-initrd','root.gz','-append',f'console=ttyAMA0 rdinit=/init panic=1 pilot_order={order}','-serial',f'unix:{serial},server=on,wait=on','-qmp',f'unix:{qmp},server=on,wait=off','-device',DEV[backend]+',id=graphics']
    (o/'argv.json').write_text(json.dumps(argv));records=[];qlog=[];ss=qs=None;gate=Gate(trace);ident=None;kms=[];acks=[]
    with (o/'host.log').open('wb') as log,(o/'serial.log').open('wb') as slog:
        proc=subprocess.Popen(argv,stdout=log,stderr=subprocess.STDOUT)
        try:
            ss=connect(serial,proc);qs=connect(qmp,proc);sf=ss.makefile('rb',buffering=0);qf=qs.makefile('rwb',buffering=0)
            qlog.append(json.loads(qf.readline()));require('QMP' in qlog[-1],'QMP greeting')
            def call(name,args=None):
                req=dict(execute=name,id=len(qlog));req.update({'arguments':args} if args is not None else {})
                qlog.append({'request':req});qf.write((json.dumps(req)+'\n').encode())
                while True:
                    rep=json.loads(qf.readline());qlog.append(rep)
                    if rep.get('id')==req['id']:
                        require('return' in rep,'QMP '+name+': '+str(rep));return rep['return']
            call('qmp_capabilities');dev=call('qom-list',{'path':'/machine/peripheral'});require(any(x['name']=='graphics' and x['type']==f'child<{DEV[backend].split(",")[0]}>' for x in dev),'actual QOM backend identity')
            (o/'qom.json').write_text(json.dumps(dev,indent=2));start=time.monotonic();done=False;ready=False;retired=[]
            while time.monotonic()-start<600:
                raw=sf.readline()
                if not raw:break
                slog.write(raw);slog.flush();line=raw.decode(errors='replace').strip()
                if line=='PILOT_DRIVER virtio_gpu':ready=True
                if ready and line.startswith('KMS '):
                    v=line.split();require(len(v)==4 and v[2:]==['0','0'],'guest operation return');kms.append(v[1])
                if line.startswith('EM_CREATE '):
                    v=list(map(int,line.split()[1:]));require(ready and len(v)==8 and kms==['create','map','addfb'],'create return witnesses');kms.clear();gate.create(*v)
                if line.startswith('EM_FRAME_ID '):
                    require(ident is None and not kms,'frame identifier sequence');ident=list(map(int,line.split()[1:]));require(len(ident)==4,'frame identifier')
                if line.startswith('EM_RETIRE '):
                    v=list(map(int,line.split()[1:]));require(len(v)==5 and kms==(['disable','rmfb','destroy'] if v[1]==0 else ['rmfb','destroy']),'retire return witnesses');kms.clear();gate.retire(*v)

                if line.startswith('PILOT_FRAME '):
                    received=time.monotonic_ns();v=list(map(int,line.split()[1:]));require(len(v)==14,'frame receipt shape')
                    id,r,slot,j,pat,w,h,a,b,c,rc,err,rc2,err2=v;require(id==len(records) and (r,j)==(id//10,id%5) and slot==(int(order[r])^((id//5)%2)) and (w,h)==SHAPES[slot] and pat==id%16 and 0<a<=b<=c and a<c and not any((rc,err,rc2,err2)) and ready,'frame order/receipt')
                    require(ident is not None and ident[:2]==[id//5,j],'real frame identity')
                    gen,sample,handle,fb=ident
                    if id==5:gate.stale_control(gen,sample,handle,fb,w,h)
                    gate.accept_frame(gen,sample,handle,fb,w,h);ident=None
                    ppm=(o/f'frame{id}.ppm').resolve();attempts=0
                    for attempts in range(1,6):
                        call('screendump',{'filename':str(ppm)});data=ppm.read_bytes()
                        if check(data,pat,w,h)['matched']:break
                        time.sleep(.2)
                    require(check(data,pat,w,h)['matched'],'pixel mismatch');completed=time.monotonic_ns();hsh=hashlib.sha256(data).hexdigest()
                    with gzip.GzipFile(filename=str(ppm)+'.gz',mode='wb',mtime=0) as g:g.write(data)
                    ppm.unlink();records.append(dict(id=id,round=r,slot=slot,sample=j,pattern=pat,width=w,height=h,start_ns=a,set_end_ns=b,end_ns=c,host_marker_ns=received,host_ppm_ns=completed,sha256=hsh,attempts=attempts));ss.sendall(b'G');acks.append(id)
                    print(backend,id,'measured' if j>=2 else 'warm',c-a,flush=True)
                if line.startswith('PILOT_RETIRED '):retired.append(tuple(map(int,line.split()[1:])))
                if line=='SCANOUT_END retired 0':done=True;break
                if line.startswith('SCANOUT_END '):raise ValueError(line)
            require(ident is None and not kms and acks==list(range(30)),'gate/ACK sequence');gate.result();require(done and ready and len(records)==30 and retired==[(r,int(order[r])^k) for r in range(3) for k in range(2)],'incomplete retirement/frame sequence');require(observe(proc,qs,o/'retirement.json',mode='passive',serial=ss,serial_log=slog)['natural_exit_pass'],'natural host exit gate')
        finally:
            (o/'gate.json').write_text(json.dumps(dict(logical_ops=gate.ops,details=gate.details,trace_rows=gate.trace_rows,negative=gate.negatives,live_slots=len(gate.live),ack_ids=acks),indent=2))
            (o/'records.json').write_text(json.dumps(records,indent=2));(o/'qmp.json').write_text(json.dumps(qlog,indent=2))
            if ss:ss.close()
            if qs:qs.close()
            if proc.poll() is None:
                proc.terminate()
                try:proc.wait(5)
                except subprocess.TimeoutExpired:proc.kill();proc.wait(5)
            for path in (serial,qmp):path.unlink(missing_ok=True)
def main():
    p=argparse.ArgumentParser();p.add_argument('block',type=int);a=p.parse_args()
    require(a.block in (1,2),'diagnostic block')
    root=Path('out/live-gate');root.mkdir()
    cells=[('plain',False),('plain',True),('rutabaga',False),('rutabaga',True)]
    if a.block==2:cells.reverse()
    order='110'
    (root/'plan.json').write_text(json.dumps(dict(block=a.block,cells=cells,order=order),indent=2));fail=[]
    for backend,trace in cells:
        cell=root/(backend+('-on' if trace else '-off'));cell.mkdir()
        try:capture(backend,order,cell,trace)
        except Exception as e:fail.append([backend,trace,str(e)]);print(backend,trace,'FAIL',repr(e),flush=True)
    pairs=[]
    for backend in DEV:
        try:
            def read(trace):
                d=root/(backend+('-on' if trace else '-off'))/backend
                g=json.loads((d/'gate.json').read_text());r=json.loads((d/'records.json').read_text())
                require(g['live_slots']==0 and g['ack_ids']==list(range(30)) and len(g['trace_rows'])==(90 if trace else 0) and len(g['negative'])==1,'gate coverage')
                require(g['negative'][0]['ack_sent'] is False and g['negative'][0]['before']==g['negative'][0]['after'],'negative state')
                return dict(logical_ops=g['logical_ops'],frames=[x['sha256'] for x in r],acks=g['ack_ids'],negative={k:v for k,v in g['negative'][0].items() if k not in ('before','after')})
            off,on=read(False),read(True);require(off==on,'trace equivalence')
            pairs.append({'backend':backend,'equivalent':True,'frames':len(off['frames']),'logical_ops':len(off['logical_ops'])})
        except Exception as e:fail.append([backend,'equivalence',str(e)])
    (root/'pairs.json').write_text(json.dumps(pairs,indent=2));(root/'failures.json').write_text(json.dumps(fail));require(not fail,'live gate diagnostic failure')
if __name__=='__main__':main()
