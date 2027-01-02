"""Read-only receipt oracle for real vGEM/DMA-BUF pending source (not a KMS oracle)."""
import argparse,json,re
from pathlib import Path
TAGS=('SELECTED ','PRIME_CAP ','CASE_BEGIN ','SOURCE_CREATE ','PRIME_EXPORT ','INVALID_EXPORT ','SYNC_EXPORT ','SYNC_INFO ','SYNC_POLL ','SOURCE_CLOSE ','VGEM_ATTACH ','VGEM_SIGNAL ','SOURCE_RETIRE ','CASE_END ','DEVICE_CLOSE ','SOURCE_END ','CLEANUP_SIGNAL ','SOURCE_CLEANUP ')
def need(ok,msg):
    if not ok:raise ValueError(msg)
def verify(serial):
    lines=serial.splitlines()
    rows=[line for line in lines if line.startswith(TAGS)];pos=0
    def take(pattern):
        nonlocal pos
        need(pos<len(rows),'missing '+pattern)
        m=re.fullmatch(pattern,rows[pos]);need(m is not None,'expected '+pattern+' got '+rows[pos]);pos+=1
        return m.groups()
    need(any(re.fullmatch(r'DEVICE \d+ 0 0 vgem',line) for line in lines),'actual vgem device identity')
    take('SELECTED vgem');cap,=map(int,take(r'PRIME_CAP 0 0 (\d+)'));need(cap&2,'PRIME export cap')
    reports=[]
    for e,hold in ((0,100),(1,250)):
        take(f'CASE_BEGIN {e} {hold}')
        handle,pitch,size=map(int,take(rf'SOURCE_CREATE {e} 0 0 (\d+) (\d+) (\d+)'))
        need(handle>0 and pitch>=256 and size>=pitch*64,'owned dumb buffer')
        d,=map(int,take(rf'PRIME_EXPORT {e} 0 0 (\d+)'))
        take(rf'INVALID_EXPORT {e} -1 22 -1')
        base,=map(int,take(rf'SYNC_EXPORT {e} BASE 0 0 (\d+)'));need(base!=d,'base FD distinct')
        def status(label,state):
            count,=map(int,take(rf'SYNC_INFO {e} {label} 0 0 {state} (\d+)'));need(count>0,'nonempty sync_file');return count
        def ready(label,ms):
            events,=map(int,take(rf'SYNC_POLL {e} {label} {ms} 1 0 (\d+)'));need(events&1 and not events&(8|16|32),'positive poll events')
        status('BASE',1);ready('BASE',0);take(rf'SOURCE_CLOSE {e} BASE {base}')
        fence,=map(int,take(rf'VGEM_ATTACH {e} 0 0 (\d+)'));need(fence>0,'actual fence handle')
        pending,=map(int,take(rf'SYNC_EXPORT {e} PENDING 0 0 (\d+)'));need(pending!=d,'pending FD distinct')
        pcount=status('PENDING',0);take(rf'SYNC_POLL {e} HELD {hold} 0 0 0');need(status('PRE_SIGNAL',0)==pcount,'pending fence count')
        take(rf'VGEM_SIGNAL {e} 0 0 {fence}')
        ready('RELEASED',1000);need(status('RELEASED',1)==pcount,'released fence count')
        take(rf'SOURCE_CLOSE {e} PENDING {pending} 0');take(rf'SOURCE_CLOSE {e} DMABUF {d} 0')
        take(rf'SOURCE_RETIRE {e} 0 0 {handle}');take(rf'CASE_END {e} retired 0')
        reports.append(dict(case=e,requested_hold_ms=hold,handle=handle,pitch=pitch,size=size,vgem_fence=fence,fence_count=pcount,dma_buf_fd=d,pending_sync_fd=pending,invalid_export_errno=22))
    take('DEVICE_CLOSE 0');take('SOURCE_END retired 0');need(pos==len(rows),'extra/failure marker')
    return dict(scope='stock guest vGEM pending sync_file source only, not KMS dependency or timing',prime_cap=cap,cases=reports,verdict='PASS_SCOPED')
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('serial',type=Path);a=p.parse_args()
    print(json.dumps(verify(a.serial.read_text()),indent=2,sort_keys=True))
