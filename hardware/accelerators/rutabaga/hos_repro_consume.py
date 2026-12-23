"""Download exact metadata-pinned official .deb files; no binary uploaded."""
import hashlib,json,pathlib,subprocess,sys
def need(c,msg):
    if not c:raise ValueError(msg)
m=json.load(open(sys.argv[1]));need(m['schema']==1 and m['architecture']=='amd64' and set(m['packages'])=={'qemu','kernel'},'pin schema')
for key,v in m['packages'].items():
    url=v['url']
    need(url.startswith(('http://archive.ubuntu.com/ubuntu/','http://security.ubuntu.com/ubuntu/','https://archive.ubuntu.com/ubuntu/','https://security.ubuntu.com/ubuntu/','http://azure.archive.ubuntu.com/ubuntu/','https://azure.archive.ubuntu.com/ubuntu/')),'unexpected venue')
    p=pathlib.Path(key+'.deb');need(not p.exists(),'duplicate package path')
    subprocess.run(['curl','--fail','--silent','--show-error','--location','--max-time','180',v['url'],'-o',str(p)],check=True)
    need(p.stat().st_size==v['size'] and hashlib.file_digest(p.open('rb'),'sha256').hexdigest()==v['sha256'],'package bytes')
    for field,want in [('Package',v['package']),('Version',v['version']),('Architecture','amd64')]:
        need(subprocess.check_output(['dpkg-deb','-f',str(p),field],text=True).strip()==want,'package field '+field)
