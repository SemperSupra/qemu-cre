"""Independent pilot raw evidence reconstruction. Reports block summaries, not confirmatory inference."""
import argparse,gzip,hashlib,json,math,random,re,statistics
from pathlib import Path
PALETTES=((0xff0000,0x00ff00,0x0000ff,0xffffff),(0x00ffff,0xff00ff,0xffff00,0),(0x0000ff,0xffffff,0xff0000,0x00ff00),(0xffff00,0,0x00ffff,0xff00ff))
SHAPES=((1280,800),(1920,1080))
def need(ok,msg):
    if not ok:raise ValueError(msg)
def oracle(raw,pat,w,h):
    m=re.match(rb'P6\s+(\d+)\s+(\d+)\s+255\r?\n',raw);need(m and tuple(map(int,m.groups()))==(w,h),'PPM header');need(len(raw)-m.end()==w*h*3,'PPM length')
    palette=[(v^((pat//4)*0x111111)).to_bytes(3,'big') for v in PALETTES[pat%4]]
    for y in range(h):
        expected=palette[2*(y>=h//2)]*(w//2)+palette[2*(y>=h//2)+1]*(w-w//2)
        need(raw[m.end()+y*w*3:m.end()+(y+1)*w*3]==expected,'PPM pixel mismatch')
def audit(root,number):
    root=Path(root);plan=json.loads((root/'plan.json').read_text());need(plan['block']==number,'identity');orders=['plain']*10+['rutabaga']*10;random.Random(2026122317).shuffle(orders);first=orders[number-1];rng=random.Random(2026122400+number);order=''.join(str(rng.randrange(2)) for _ in range(3));need(plan['order']==order and plan['backends']==[first,'plain' if first=='rutabaga' else 'rutabaga'],'plan mismatch');need(json.loads((root/'failures.json').read_text())==[],'failure recorded')
    out={};full=0
    for backend in ('plain','rutabaga'):
        d=root/backend;serial=(d/'serial.log').read_text();need(serial.splitlines().count('PILOT_DRIVER virtio_gpu')==1 and serial.splitlines().count('SCANOUT_END retired 0')==1,'driver/terminal');need([tuple(map(int,l.split()[1:])) for l in serial.splitlines() if l.startswith('PILOT_RETIRED ')]==[(r,int(order[r])^k) for r in range(3) for k in range(2)],'retirements');records=json.loads((d/'records.json').read_text());rows=[list(map(int,l.split()[1:])) for l in serial.splitlines() if l.startswith('PILOT_FRAME ')];need(len(rows)==len(records)==30,'row count');need(set(x.name for x in d.glob('frame*.ppm.gz'))=={f'frame{i}.ppm.gz' for i in range(30)},'archive frame membership');qom=json.loads((d/'qom.json').read_text());expected='virtio-gpu-pci' if backend=='plain' else 'virtio-gpu-rutabaga-pci';need(any(x['name']=='graphics' and x['type']==f'child<{expected}>' for x in qom),'QOM actual backend');argv=json.loads((d/'argv.json').read_text());need(argv[0]=='runtime/qemu-system-aarch64' and argv[argv.index('-accel')+1]=='tcg' and argv[argv.index('-device')+1].split(',')[0]==expected,'argv');need('pilot_order='+order in argv[argv.index('-append')+1],'argv plan');cells={0:[],1:[]}
        for i,(r,hrow) in enumerate(zip(rows,records)):
            need(len(r)==14,'receipt shape');id,round,slot,j,pat,w,h,a,b,c,rc,err,rc2,err2=r;need(id==i and round==i//10 and slot==int(order[round])^((i//5)%2) and j==i%5 and pat==i%16 and (w,h)==SHAPES[slot] and 0<a<=b<=c and a<c and not any((rc,err,rc2,err2)),'serial receipt');need([hrow[k] for k in ('id','round','slot','sample','pattern','width','height','start_ns','set_end_ns','end_ns')]==r[:10],'host/serial mismatch');need(1<=hrow['attempts']<=5 and hrow['host_marker_ns']<hrow['host_ppm_ns'],'host observer');raw=gzip.decompress((d/f'frame{i}.ppm.gz').read_bytes());need(hashlib.sha256(raw).hexdigest()==hrow['sha256'],'raw digest');oracle(raw,pat,w,h);full+=1
            if j>=2:cells[slot].append(c-a)
        need(all(len(v)==9 for v in cells.values()),'timed counts');out[backend]={str(k):statistics.median(v) for k,v in cells.items()}
    level=[math.log(out['rutabaga'][str(k)]/out['plain'][str(k)]) for k in range(2)];log_effect=statistics.mean(level);return dict(log_interaction=level[1]-level[0],log_small=level[0],log_large=level[1],block=number,raw_frames=full,timed=36,warmup=24,median_ns=out,log_backend_contrast=log_effect,scope='hosted TCG legacy KMS SETCRTC+DIRTYFB guest-clock window; confirmation block, aggregate required')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root');p.add_argument('block',type=int);a=p.parse_args();print(json.dumps(audit(a.root,a.block),sort_keys=True,indent=2))
