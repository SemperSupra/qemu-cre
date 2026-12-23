import copy,hashlib,json,tempfile,unittest
from pathlib import Path
from held_kms_check import held_serial,verify
from mode_cycle_check import COLORS
from test_pending_kms import fixture
def raw_serial():
    s=fixture()
    for e in (0,1):
        p=e*4+2;w,h=((1280,800),(1920,1080))[e];n=str(e+1)*32
        sig=f'P1_SIGNAL {e} 0 0 {e+1}'
        s=s.replace(sig,f'P2_READY {e} {n} {p} {w} {h}\nP2_ACK {e} {n}\nP2_RECHECK {e} 0 0 0 0 1 1 1\n'+sig)
    return s
def ppm(p,w,h):
    pal=tuple(bytes(v^((p//4)*17) for v in x) for x in COLORS[p%4]);top=pal[0]*(w//2)+pal[1]*(w-w//2);bottom=pal[2]*(w//2)+pal[3]*(w-w//2)
    return f'P6\n{w} {h}\n255\n'.encode()+top*(h//2)+bottom*(h-h//2)
class Test(unittest.TestCase):
    def test_serial(self):
        s=raw_serial();self.assertEqual(len(held_serial(s)),2)
        for bad in (s.replace('P2_ACK 0 ','P2_ACK 2 '),s.replace('P2_RECHECK 0 0 0 0 0 1','P2_RECHECK 0 0 1 0 0 1'),s.replace('P2_RECHECK 0 0 0 0 0 1','P2_RECHECK 0 0 0 0 0 0'),s.replace('2'*32,'1'*32),s.replace('P1_SIGNAL 0 0 0 1',''),s.replace('P2_READY 0 ','P2_READY 2 '),s+'\nP2_ACK 0 '+'1'*32):
            with self.assertRaises(ValueError):held_serial(bad)
    def test_raw(self):
        s=raw_serial()
        with tempfile.TemporaryDirectory() as t:
            out=Path(t);(out/'serial').write_text(s);q=[{'request':{'execute':'qom-list','id':0}},{'id':0,'return':[{'name':'graphics','type':'child<virtio-gpu-pci>'}]}];frames=[];held=[]
            def cap(file,p,w,h):
                raw=ppm(p,w,h);(out/file).write_bytes(raw);i=len(q)
                q.extend([{'request':{'execute':'screendump','id':i,'arguments':{'filename':file}}},{'return':{},'id':i}])
                return dict(pattern=p,width=w,height=h,matched=True,sha256=hashlib.sha256(raw).hexdigest(),qmp_id=i)
            for e in (0,1):
                w,h=((1280,800),(1920,1080))[e]
                for i,p in enumerate((0,1,1,1,2,3)):
                    if i==5:held.append(dict(epoch=e,nonce=str(e+1)*32,request_ns=1,capture_ns=2,ack_ns=3,**cap(f'held{e}.ppm',e*4+2,w,h)))
                    frames.append(dict(frame=e*6+i,**cap(f'frame{e*6+i}.ppm',e*4+p,w,h)))
            def write(n,o):(out/n).write_text(json.dumps(o))
            write('qmp.json',q);write('frames.json',frames);write('held.json',held);write('summary.json',dict(scope_pass=True,natural_exit=0,final_returncode=0))
            self.assertEqual(verify(out,'plain')['held_pixels'],3097600)
            for k,v in (('nonce','3'*32),('matched',False),('sha256','0'*64),('ack_ns',1_000_000_002),('qmp_id',frames[0]['qmp_id'])):
                bad=copy.deepcopy(held);bad[0][k]=v;write('held.json',bad)
                with self.assertRaises(ValueError):verify(out,'plain')
            write('held.json',held)
            raw=(out/'held0.ppm').read_bytes();(out/'held0.ppm').write_bytes(raw[:-1]+bytes([raw[-1]^1]))
            with self.assertRaises(ValueError):verify(out,'plain')
if __name__=='__main__':unittest.main()
