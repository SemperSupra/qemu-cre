import re
from pathlib import Path
def need(test):
    if not test:raise ValueError("lifetime mismatch")
def verify(a,b,t):
    need("CAP_COUNT 0" in a and "BUFFER " not in a and "CAP_COUNT 2" in b)
    for k in ('8','9'):
        need(a.count('CTX '+k+' rc -1 errno 22')==8)
        for tag in ('PRIME '+k+' OK','RETAIN '+k+' 4096 OK','RECLOSE '+k+' -1 22'):
            need(b.count(tag)==8)
    ids=re.findall(r'BUFFER [89] rc 0 errno 0 bo \d+ resource (\d+)',b)
    need(len(ids)==len(set(ids))==16)
    for x in ids:
        h=hex(int(x))
        need(t.count('res_create_3d res '+h+',')==1)
        need(len(set(re.findall(r'ctx_res_attach ctx (0x\w+), res '+h+r'\b',t)))==2)
        need(t.splitlines().count('virtio_gpu_cmd_res_unref res '+h)==1)
    print('16 retained buffers and 16 host unrefs')
if __name__=='__main__':
    verify(*(Path('out/'+f).read_text() for f in ('plain.serial','android.serial','android.trace')))
