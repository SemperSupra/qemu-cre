"""P3 negative ACK proof: reject intentional authorization, distinguish explicit cleanup release."""
import argparse,hashlib,json,re
from pathlib import Path
from held_kms_check import need,unique,qmp_capture
from mode_cycle_check import check
from pending_kms_check import verify as verify_p1
def negative_serial(serial):
    lines=serial.splitlines()
    need(not any(l.startswith(('P2_ACK ','P1_SIGNAL ','P1_CLEANUP_SIGNAL ')) for l in lines),'unexpected ACK, intentional signal, or fallback cleanup')
    need(sum(l.startswith(('P2_READY ','P3_REJECT ','P2_RECHECK ','P3_DENY ','P3_CLEANUP_SIGNAL ')) for l in lines)==10,'negative marker roster')
    cases=[]
    for e in (0,1):
        p=e*4+2;w,h=((1280,800),(1920,1080))[e];policy='WRONG' if e==0 else 'TIMEOUT'
        i,m=unique(lines,rf'P2_READY {e} ([0-9a-f]{{32}}) {p} {w} {h}');nonce=m[1]
        a,_=unique(lines,rf'P3_REJECT {e} {nonce} {policy}')
        c,rc=unique(lines,rf'P2_RECHECK {e} 0 0 0 0 1 ([1-9]\d*) ([1-9]\d*)')
        output,oc=unique(lines,rf'P1_INFO {e} OUTPUT_HELD \d+ 0 0 0 ([1-9]\d*)')
        inp,ic=unique(lines,rf'P1_INFO {e} INPUT_HELD \d+ 0 0 0 ([1-9]\d*)')
        d,_=unique(lines,rf'P3_DENY {e} {policy}')
        sig,_=unique(lines,rf'P3_CLEANUP_SIGNAL {e} 0 0 [1-9]\d*')
        need((rc[1],rc[2])==(ic[1],oc[1]) and inp<output<i<a<c<d<sig,'denial before separate cleanup order/count')
        cases.append(dict(epoch=e,nonce=nonce,pattern=p,width=w,height=h,policy=policy))
    need(cases[0]['nonce']!=cases[1]['nonce'],'nonce reused')
    # Explicit projection for shared P1 lifecycle oracle ONLY: actual raw denial check above
    # requires absence of P1_SIGNAL and presence of P3_CLEANUP_SIGNAL. Cleanup is not permission.
    lifecycle=verify_p1(re.sub(r'^P3_CLEANUP_SIGNAL ', 'P1_SIGNAL ',serial,flags=re.M))
    return cases,lifecycle
def verify(out,profile):
    out=Path(out);cases,p1=negative_serial((out/'serial').read_text())
    qlog=json.loads((out/'qmp.json').read_text());frames=json.loads((out/'frames.json').read_text());held=json.loads((out/'held.json').read_text());summary=json.loads((out/'summary.json').read_text())
    need(summary.get('scope_pass') is True and summary.get('natural_exit')==summary.get('final_returncode')==0,'natural host exit')
    need(profile in ('plain','rutabaga'),'profile');dev='virtio-gpu-pci' if profile=='plain' else 'virtio-gpu-rutabaga-pci'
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
        need(all(row.get(k)==v for k,v in case.items()),'held capture identity and policy')
        e,p,w,h=[case[k] for k in ('epoch','pattern','width','height')]
        raw=(out/f'held{e}.ppm').read_bytes();need(row['matched'] is True and row['sha256']==hashlib.sha256(raw).hexdigest() and check(raw,p,w,h)['matched'],'held raw pixel proof')
        qmp_capture(qlog,row['qmp_id'],f'held{e}.ppm')
        need(frames[e*6+4]['qmp_id']<row['qmp_id']<frames[e*6+5]['qmp_id'],'QMP held capture order')
        start,cap,action=(row[k] for k in ('request_ns','capture_ns','action_ns'))
        need(all(type(v) is int for v in (start,cap,action)) and 0<start<=cap<=action and action-start<=1_000_000_000,'host capture/action interval')
        nonce=case['nonce'];wrong=('0' if nonce[0]!='0' else '1')+nonce[1:]
        need('sent_nonce' in row and row['sent_nonce']==(wrong if e==0 else None),'host intentionally wrong or absent ACK')
        held_pixels+=w*h
    ids=[r['qmp_id'] for r in frames+held];need(len(set(ids))==14,'reused QMP capture ID')
    return dict(scope='generic denial of intentional signal on negative ACK; explicit cleanup releases submitted commit, not rollback or no-effect denial',cases=cases,frames=12,pixels=pixels,held_pixels=held_pixels,natural_exit=0)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('out');p.add_argument('profile');a=p.parse_args();print(json.dumps(verify(a.out,a.profile),sort_keys=True,indent=2))
