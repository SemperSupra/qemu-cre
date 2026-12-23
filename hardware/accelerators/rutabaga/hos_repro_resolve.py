"""Resolve official Ubuntu package candidates once; publish metadata only."""
import hashlib,json,pathlib,re,shlex,subprocess
def run(*a):return subprocess.check_output(a,text=True)
def need(c,msg):
    if not c:raise ValueError(msg)
def resolve(pkg):
    version=re.search(r'^\s*Candidate:\s*(\S+)',run('apt-cache','policy',pkg),re.M).group(1)
    need(version!='(none)','missing candidate')
    spec=pkg+'='+version
    rows=[shlex.split(l) for l in run('apt-get','--print-uris','download',spec).splitlines() if l.startswith("'")]
    need(len(rows)==1 and len(rows[0])>=3,'unique official URI')
    url,filename,size=rows[0][:3]
    need(url.startswith(('http://archive.ubuntu.com/ubuntu/','http://security.ubuntu.com/ubuntu/','https://archive.ubuntu.com/ubuntu/','https://security.ubuntu.com/ubuntu/','http://azure.archive.ubuntu.com/ubuntu/','https://azure.archive.ubuntu.com/ubuntu/')),'unexpected package venue: '+url)
    # SHA is from apt metadata verified by apt-get update; download once and independently hash.
    hashes=set(re.findall(r'^SHA256:\s*([0-9a-f]{64})$',run('apt-cache','show',spec),re.M))
    need(len(hashes)==1,'ambiguous package digest')
    digest=hashes.pop()
    p=pathlib.Path(filename);need(p.name==filename and not p.exists(),'unsafe or duplicate filename')
    subprocess.run(['curl','--fail','--silent','--show-error','--location','--max-time','180',url,'-o',str(p)],check=True)
    need(p.stat().st_size==int(size) and hashlib.file_digest(p.open('rb'),'sha256').hexdigest()==digest,'download identity')
    p.unlink()
    return {'package':pkg,'version':version,'url':url,'filename':filename,'size':int(size),'sha256':digest}
if __name__=='__main__':
    dep=run('apt-cache','depends','linux-image-generic')
    kernel=re.findall(r'^\s*Depends:\s*(linux-image-[^\s<>]+-generic)$',dep,re.M)
    need(len(kernel)==1,'unique kernel package: '+dep)
    out={'schema':1,'architecture':run('dpkg','--print-architecture').strip(),'packages':{'qemu':resolve('qemu-system-x86'),'kernel':resolve(kernel[0])}}
    need(out['architecture']=='amd64','host architecture')
    print(json.dumps(out,sort_keys=True,indent=2))
