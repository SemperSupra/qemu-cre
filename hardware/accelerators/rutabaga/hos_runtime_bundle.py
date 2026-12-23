"""Deterministic local-only QEMU fixture bundle. Never upload runtime binaries."""
import argparse,hashlib,io,json,os,tarfile
from pathlib import Path,PurePosixPath
MAX_TOTAL=1024**3
def need(c,msg):
    if not c:raise ValueError(msg)
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def names(root):
    required=['runtime/qemu-system-aarch64','runtime/libgfxstream_backend.so.0','runtime/librutabaga_gfx_ffi.so.0','runtime/COPYING','kernel','root.gz','reference/guest.c']
    optional=[str(p.relative_to(root)) for p in (root/'vulkan').glob('*')]
    return sorted(required+optional)
def allowed(n):
    p=PurePosixPath(n)
    return not p.is_absolute() and '..' not in p.parts and '\\' not in n and (n in ('kernel','root.gz','reference/guest.c') or len(p.parts)==2 and p.parts[0] in ('runtime','vulkan'))
def inventory(root):
    rows=[]
    for n in names(root):
        p=root/n;need(allowed(n) and p.is_file() and not p.is_symlink(),'regular payload '+n)
        mode=0o755 if n=='runtime/qemu-system-aarch64' else 0o644
        rows.append(dict(path=n,size=p.stat().st_size,sha256=sha(p),mode=mode))
    need(sum(r['size'] for r in rows)<MAX_TOTAL,'payload size')
    return rows
def canonical(obj):return (json.dumps(obj,sort_keys=True,separators=(',',':'))+'\n').encode()
def pack(root,out,source):
    rows=inventory(root);manifest=canonical(dict(schema=1,source=source,files=rows))
    with tarfile.open(out,'w',format=tarfile.USTAR_FORMAT) as t:
        for r in [{'path':'manifest.json','size':len(manifest),'mode':0o644}]+rows:
            n=r['path'];i=tarfile.TarInfo(n);i.size=r['size'];i.mode=r['mode'];i.uid=i.gid=i.mtime=0;i.uname=i.gname=''
            if n=='manifest.json':t.addfile(i,io.BytesIO(manifest))
            else:
                with (root/n).open('rb') as f:t.addfile(i,f)
    return dict(bundle_sha256=sha(out),bundle_size=out.stat().st_size,manifest=json.loads(manifest))
def restore(archive,dest,expected):
    need(sha(archive)==expected,'archive digest');need(not dest.exists(),'destination must be fresh')
    with tarfile.open(archive,'r:') as t:
        members=t.getmembers();need(members and members[0].name=='manifest.json' and members[0].size<65536,'manifest')
        need(len(members)==len({x.name for x in members}) and all(x.isfile() and x.uid==x.gid==x.mtime==0 for x in members),'member type/metadata')
        need(sum(x.size for x in members)<MAX_TOTAL,'size bound')
        m=json.loads(t.extractfile(members[0]).read());rows=m['files'];need(m['schema']==1 and [x.name for x in members[1:]]==[x['path'] for x in rows] and [x['path'] for x in rows]==sorted(x['path'] for x in rows),'manifest membership')
        need(all(allowed(r['path']) and r['mode'] in (0o644,0o755) for r in rows),'path/mode')
        need([r['path'] for r in rows]==names_for_rows(rows),'payload scope')
        dest.mkdir()
        for x,r in zip(members[1:],rows):
            need(x.size==r['size'] and x.mode==r['mode'],'member metadata');p=dest/r['path'];p.parent.mkdir(parents=True,exist_ok=True)
            with t.extractfile(x) as f,p.open('xb') as w:
                while data:=f.read(1024**2):w.write(data)
            os.chmod(p,r['mode']);need(sha(p)==r['sha256'],'member digest')
        need(inventory(dest)==rows,'restored tree')
    return m
def names_for_rows(rows):
    required=['runtime/qemu-system-aarch64','runtime/libgfxstream_backend.so.0','runtime/librutabaga_gfx_ffi.so.0','runtime/COPYING','kernel','root.gz','reference/guest.c']
    return sorted(required+[r['path'] for r in rows if r['path'].startswith('vulkan/')])
def verify(root,manifest):need(inventory(root)==manifest['files'],'tree digest mismatch')
def main():
    a=argparse.ArgumentParser();sub=a.add_subparsers(dest='cmd',required=True)
    p=sub.add_parser('pack');p.add_argument('root',type=Path);p.add_argument('archive',type=Path);p.add_argument('source')
    p=sub.add_parser('restore');p.add_argument('archive',type=Path);p.add_argument('dest',type=Path);p.add_argument('digest')
    p=sub.add_parser('verify');p.add_argument('root',type=Path);p.add_argument('manifest',type=Path)
    x=a.parse_args()
    if x.cmd=='pack':print(json.dumps(pack(x.root,x.archive,x.source),indent=2,sort_keys=True))
    elif x.cmd=='restore':print(json.dumps(restore(x.archive,x.dest,x.digest),indent=2,sort_keys=True))
    else:verify(x.root,json.loads(x.manifest.read_text())['manifest']);print('VERIFIED_TREE')
if __name__=='__main__':main()
