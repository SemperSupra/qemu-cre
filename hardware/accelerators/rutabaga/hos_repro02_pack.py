"""Canonical generic initramfs, independent of source metadata or enumeration."""
import gzip,hashlib,io,json,stat,sys
from pathlib import Path
def pack(root,dest):
    root=Path(root); paths=[root]+sorted(root.rglob('*'),key=lambda p:p.relative_to(root).as_posix())
    rows=[]
    with open(dest,'wb') as out,gzip.GzipFile(filename='',mode='wb',fileobj=out,mtime=0,compresslevel=1) as gz:
        def entry(name,mode,body,ino):
            n=name.encode()+b'\0'
            fields=(ino,mode,0,0,1,0,len(body),0,0,0,0,len(n),0)
            header=b'070701'+b''.join(f'{v:08x}'.encode() for v in fields)
            gz.write(header+n+b'\0'*(-(len(header)+len(n))%4)+body+b'\0'*(-len(body)%4))
        for i,p in enumerate(paths,1):
            rel='.' if p==root else './'+p.relative_to(root).as_posix()
            st=p.lstat()
            if stat.S_ISDIR(st.st_mode):mode=stat.S_IFDIR|0o755;body=b''
            elif stat.S_ISREG(st.st_mode):mode=stat.S_IFREG|(0o755 if rel=='./init' else 0o644);body=p.read_bytes()
            else:raise ValueError('unsupported file type: '+rel)
            rows.append(dict(path=rel,mode=mode,size=len(body),sha256=hashlib.sha256(body).hexdigest()))
            entry(rel,mode,body,i)
        entry('TRAILER!!!',0,b'',len(paths)+1)
    return rows
if __name__=='__main__':print(json.dumps(pack(sys.argv[1],sys.argv[2]),sort_keys=True,indent=2))
