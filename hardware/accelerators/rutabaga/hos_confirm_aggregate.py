"""Independent exact per-allocation ZIP replay and exploratory twenty-block conditional confirmation summary.
No imputation, selective exclusion, or confirmatory inference."""
import argparse,hashlib,json,math,re,statistics,tempfile,zipfile
from pathlib import Path,PurePosixPath
from hos_confirm_audit import audit,need
SOURCE_SHA='24137d3a10e76676a6b59d3b39d96f6b44d0a553ebc60b35ef4fe40982c4e4c0'
BLOCKS=set(range(1,21))
def summarize(blocks):
    need(len(blocks)==20 and {x['block'] for x in blocks}==BLOCKS,'twenty exact unique blocks required')
    blocks=sorted(blocks,key=lambda b:b['block']);effects=[x['log_interaction'] for x in blocks];need(all(math.isfinite(x) for x in effects),'nonfinite interaction')
    def estimate(values):
        n=len(values);need(n==20 and all(math.isfinite(x) for x in values),'effect values');m=statistics.mean(values);sd=statistics.stdev(values);h=2.093024054408263*sd/math.sqrt(n)
        return dict(n_allocations=n,geometric_mean_ratio=math.exp(m),ci95=[math.exp(m-h),math.exp(m+h)],log_sd=sd,log_halfwidth=h,precision_met=h<=math.log(1.15),excludes_unity=abs(m)>h)
    return dict(n_allocations=20,physical_host_independence='UNKNOWN',block_log_interactions=effects,primary_interaction=estimate(effects),small_descriptive=estimate([x['log_small'] for x in blocks]),large_descriptive=estimate([x['log_large'] for x in blocks]),raw_frames=sum(x['raw_frames'] for x in blocks),timed_within_block=sum(x['timed'] for x in blocks),warmups=sum(x['warmup'] for x in blocks),interpretation='conditional sampled hosted TCG legacy guest ioctl window; prespecified interaction primary; secondary unadjusted descriptive; physical host independence UNKNOWN; no architecture acceptance or layer-tax inference')
def qmp_audit(d):
    rows=json.loads((d/'qmp.json').read_text());need(rows and 'QMP' in rows[0],'greeting');req={};replies={}
    for r in rows[1:]:
        if 'request' in r:
            x=r['request'];i=x['id'];need(i not in req,'duplicate QMP request');req[i]=x
        elif 'id' in r:
            i=r['id'];need(i in req and i not in replies and 'return' in r,'bad QMP reply');replies[i]=r['return']
        else:need('event' in r,'unknown QMP row')
    need(req.keys()==replies.keys(),'missing QMP reply');qom=[replies[i] for i,r in req.items() if r['execute']=='qom-list' and r.get('arguments')=={'path':'/machine/peripheral'}];need(qom==[json.loads((d/'qom.json').read_text())],'QOM receipt mismatch');files=[Path(r['arguments']['filename']).name for r in req.values() if r['execute']=='screendump'];records=json.loads((d/'records.json').read_text());need(files==[f'frame{x["id"]}.ppm' for x in records for _ in range(x['attempts'])],'screendump order/count')
    return len(files)
def verify_archive(archive,digest,size,block):
    archive=Path(archive);need(archive.stat().st_size==size,'archive size');need(hashlib.sha256(archive.read_bytes()).hexdigest()==digest,'archive SHA256');need(block in BLOCKS,'block identity')
    with tempfile.TemporaryDirectory() as t,zipfile.ZipFile(archive) as z:
        names=z.namelist();need(len(names)==len(set(names)) and z.testzip() is None,'ZIP duplicate or damaged');need(all(not PurePosixPath(n).is_absolute() and '..' not in PurePosixPath(n).parts and '\\' not in n for n in names),'archive path');need(sum(x.file_size for x in z.infolist())<100_000_000,'archive uncompressed bound');z.extractall(t);p=Path(t);report=audit(p/'pilot',block);need(report==json.loads((p/'pilot-result.json').read_text()),'producer replay mismatch');manifest=(p/'pilot-inputs.sha256').read_text();hashes={line.split(maxsplit=1)[1]:line.split()[0] for line in manifest.splitlines()};need(hashes.get('reference/guest.c')==SOURCE_SHA,'guest exact candidate source');need(all(re.fullmatch('[a-f0-9]{64}',hashes.get(k,'')) for k in ('runtime/qemu-system-aarch64','kernel','root.gz')),'input identity');log=(p/'log').read_text();need(all(f'{k}: OK' in log for k in ('runtime/qemu-system-aarch64','kernel','root.gz','reference/guest.c')),'post-run hash recheck')
        census=(p/'census.txt').read_text();need(all(x in census for x in ('AFFINITY','CGROUP','VIRTUALIZATION')),'missing census');p0=p/'pilot/plain';p1=p/'pilot/rutabaga';args=[];counts=[]
        for d in (p0,p1):
            v=json.loads((d/'argv.json').read_text());need(v[v.index('-smp')+1]=='2' and v[v.index('-m')+1]=='2048','resource settings');counts.append(qmp_audit(d));
            for k in ('-serial','-qmp','-device'):v[v.index(k)+1]='TREATMENT_OR_OBSERVER_ENDPOINT'
            args.append(v)
        need(args[0]==args[1],'unmatched arguments');report.update(archive_sha256=digest,archive_size=size,runtime_sha256=hashes['runtime/qemu-system-aarch64'],guest_kernel_sha256=hashes['kernel'],guest_initrd_sha256=hashes['root.gz'],qmp_screendumps=counts,census_sha256=hashlib.sha256(census.encode()).hexdigest())
    return report
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('manifest',type=Path,help='JSON list of block,archive (path),digest,size from exact provider metadata, twenty distinct entries');a=p.parse_args();m=json.loads(a.manifest.read_text());need(len(m)==20 and {x['block'] for x in m}==BLOCKS,'incomplete or duplicate provider blocks');results=[verify_archive(x['archive'],x['digest'],x['size'],x['block']) for x in m];print(json.dumps(dict(blocks=results,summary=summarize(results)),indent=2,sort_keys=True))
