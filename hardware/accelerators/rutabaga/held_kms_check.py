"""Independent raw serial/QMP/PPM held-frame ACK validator. No timing or physical claims."""
import argparse,hashlib,json,re
from pathlib import Path
from mode_cycle_check import check
from pending_kms_check import verify as verify_p1
def need(ok,msg):
    if not ok:raise ValueError(msg)
def unique(lines,pattern):
    found=[(i,m) for i,l in enumerate(lines) if (m:=re.fullmatch(pattern,l))]
    need(len(found)==1,'missing or duplicate marker '+pattern)
    return found[0]
def held_serial(serial):
    lines=serial.splitlines();cases=[]
    need(sum(l.startswith(('P2_READY ','P2_ACK ','P2_RECHECK ')) for l in lines)==6,'P2 marker count')
    for e in (0,1):
        p=e*4+2;w,h=((1280,800),(1920,1080))[e]
        i,m=unique(lines,rf'P2_READY {e} ([0-9a-f]{{32}}) {p} {w} {h}');nonce=m[1]
        a,_=unique(lines,rf'P2_ACK {e} {nonce}')
        c,rc=unique(lines,rf'P2_RECHECK {e} 0 0 0 0 1 ([1-9]\d*) ([1-9]\d*)')
        before,oc=unique(lines,rf'P1_INFO {e} OUTPUT_HELD \d+ 0 0 0 ([1-9]\d*)')
        ib,ic=unique(lines,rf'P1_INFO {e} INPUT_HELD \d+ 0 0 0 ([1-9]\d*)')
        need((rc[1],rc[2])==(ic[1],oc[1]) and ib<before,'same held fence counts')
        signal,_=unique(lines,rf'P1_SIGNAL {e} 0 0 [1-9]\d*')
        need(before<i<a<c<signal,'P2 ACK ordering')
        cases.append(dict(epoch=e,nonce=nonce,pattern=p,width=w,height=h))
    need(cases[0]['nonce']!=cases[1]['nonce'],'nonce reused')
    return cases
def qmp_capture(qlog,id,file):
    requests=[r['request'] for r in qlog if isinstance(r,dict) and 'request' in r and r['request'].get('id')==id]
    replies=[r for r in qlog if isinstance(r,dict) and r.get('id')==id]
    need(len(requests)==len(replies)==1,'QMP unique pairing')
    need(requests[0]['execute']=='screendump' and Path(requests[0]['arguments']['filename']).name==file and replies[0].get('return')=={},'QMP capture response')
    need(qlog.index({'request':requests[0]})<qlog.index(replies[0]),'QMP response ordered')
def verify(out,profile):
    out=Path(out);serial=(out/'serial').read_text();p1=verify_p1(serial);cases=held_serial(serial)
    qlog=json.loads((out/'qmp.json').read_text());frames=json.loads((out/'frames.json').read_text());held=json.loads((out/'held.json').read_text());summary=json.loads((out/'summary.json').read_text())
    need(summary.get('scope_pass') is True and summary.get('natural_exit')==summary.get('final_returncode')==0,'natural host exit')
    need(profile in ('plain','rutabaga'),'profile')
    dev='virtio-gpu-pci' if profile=='plain' else 'virtio-gpu-rutabaga-pci'
    req=[r['request'] for r in qlog if 'request' in r and r['request']['execute']=='qom-list'];need(len(req)==1,'QOM request')
    rep=[r['return'] for r in qlog if r.get('id')==req[0]['id'] and 'return' in r];need(len(rep)==1 and any(x['name']=='graphics' and x['type']==f'child<{dev}>' for x in rep[0]),'QOM actual backend')
    need(len(frames)==12 and len(held)==2,'complete capture membership')
    pixels=0
    for desc,row in zip(p1['frames'],frames):
        i,p,w,h=desc;need([row[k] for k in ('frame','pattern','width','height')]==[i,p,w,h],'regular capture identity')
        raw=(out/f'frame{i}.ppm').read_bytes();need(row['matched'] is True and row['sha256']==hashlib.sha256(raw).hexdigest() and check(raw,p,w,h)['matched'],'regular pixel proof')
        qmp_capture(qlog,row['qmp_id'],f'frame{i}.ppm');pixels+=w*h
    held_pixels=0
    for case,row in zip(cases,held):
        need(all(row.get(k)==v for k,v in case.items()),'held capture identity')
        e,p,w,h=[case[k] for k in ('epoch','pattern','width','height')]
        raw=(out/f'held{e}.ppm').read_bytes()
        need(row['matched'] is True and row['sha256']==hashlib.sha256(raw).hexdigest() and check(raw,p,w,h)['matched'],'held raw pixel proof')
        qmp_capture(qlog,row['qmp_id'],f'held{e}.ppm')
        need(frames[e*6+4]['qmp_id']<row['qmp_id']<frames[e*6+5]['qmp_id'],'QMP held capture order')
        start,cap,ack=(row[k] for k in ('request_ns','capture_ns','ack_ns'))
        need(all(type(v) is int for v in (start,cap,ack)) and 0<start<=cap<=ack and ack-start<=1_000_000_000,'held host ACK interval')
        held_pixels+=w*h
    ids=[r['qmp_id'] for r in frames+held];need(len(set(ids))==14,'reused QMP capture ID')
    return dict(scope='generic pending fence held visual capture ACK; no latency or physical claim',cases=cases,frames=12,pixels=pixels,held_pixels=held_pixels,natural_exit=0)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('out');p.add_argument('profile');a=p.parse_args();print(json.dumps(verify(a.out,a.profile),sort_keys=True,indent=2))
