"""Hash-only build provenance; no executable, object, generated source or env export."""
import argparse,hashlib,json,os
from pathlib import Path
SKIP={'pyvenv','meson-private','meson-logs','meson-info','__pycache__'}
GENERATED={'.c','.h','.inc','.s','.S','.cc','.cpp','.hpp','.rs'}
def need(c,msg):
    if not c:raise ValueError(msg)
def hash_file(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def canon(o):return json.dumps(o,sort_keys=True,separators=(',',':'),ensure_ascii=True)
def digest(o):return hashlib.sha256(canon(o).encode()).hexdigest()
def rows(root,scope):
    root=root.resolve();need(root.is_dir(),'missing '+str(root))
    result={}
    for current,dirs,files in os.walk(root,followlinks=False):
        if scope in ('objects','generated'):
            dirs[:]=sorted(x for x in dirs if x not in SKIP)
        for f in sorted(files):
            p=Path(current)/f;n=p.relative_to(root).as_posix()
            if scope=='objects' and not (p.suffix in ('.o','.a','.so') or '.so.' in f):continue
            if scope=='generated' and p.suffix not in GENERATED:continue
            if p.is_symlink():result[n]={'kind':'symlink','sha256':digest(os.readlink(p))}
            elif p.is_file():result[n]={'kind':'file','size':p.stat().st_size,'sha256':hash_file(p)}
    need(bool(result),'empty '+scope);return result
def config(root,work):
    p=root/'meson-info/intro-buildoptions.json'
    data=json.loads(p.read_bytes());need(isinstance(data,list),'options list')
    def norm(x):
        if isinstance(x,str):return x.replace(str(work),'/build/cre')
        if isinstance(x,list):return [norm(v) for v in x]
        if isinstance(x,dict):return {k:norm(v) for k,v in x.items()}
        return x
    values={}
    for opt in data:
        name=opt['name'];need(name not in values,'duplicate option')
        out={k:norm(v) for k,v in opt.items() if k!='description'}
        values[name]=digest(out)
    addr={str(x.relative_to(root)):hash_file(x) for x in (root/'config-host.h',root/'config-host.mak',root/'config-poison.h',root/'compile_commands.json') if x.is_file()}
    need('compile_commands.json' in addr and 'config-host.h' in addr,'essential config receipt')
    return {'option_file_sha256':hash_file(p),'normalized_options':values,'config_and_compiler_commands':addr}
def capture(base):
    root=base/'qb';obj=rows(root,'objects');gen=rows(root,'generated')
    return dict(schema=1,objects=obj,generated=gen,source=rows(base/'qemu-10.2.0','all'),stage=rows(base/'stage','all'),
                qemu_tar_sha256=hash_file(base/'q.tar.xz'),config=config(root,base),
                linked={'sha256':hash_file(root/'qemu-system-aarch64'),'size':(root/'qemu-system-aarch64').stat().st_size})
def compare(a,b):
    need(a['schema']==b['schema']==1,'schema mismatch')
    def diff(x,y):return sorted(k for k in x.keys()|y.keys() if x.get(k)!=y.get(k))
    diffmap={k:diff(a[k],b[k]) for k in ('objects','generated','source','stage')}
    for k in ('normalized_options','config_and_compiler_commands'):diffmap[k]=diff(a['config'][k],b['config'][k])
    return {'linked_same':a['linked']==b['linked'],'qemu_tar_same':a['qemu_tar_sha256']==b['qemu_tar_sha256'],'raw_option_file_same':a['config']['option_file_sha256']==b['config']['option_file_sha256'],'counts':{k:len(v) for k,v in diffmap.items()},'differences':diffmap}
if __name__=='__main__':
    p=argparse.ArgumentParser();sub=p.add_subparsers(dest='cmd',required=True)
    s=sub.add_parser('capture');s.add_argument('base',type=Path)
    s=sub.add_parser('compare');s.add_argument('first',type=Path);s.add_argument('second',type=Path)
    a=p.parse_args()
    print(canon(capture(a.base.resolve()) if a.cmd=='capture' else compare(json.loads(a.first.read_bytes()),json.loads(a.second.read_bytes()))))
