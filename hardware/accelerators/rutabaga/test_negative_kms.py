import copy,hashlib,json,re,tempfile,unittest
from pathlib import Path
from test_held_kms import raw_serial,ppm
from negative_kms_check import negative_serial,verify
def fixture():
    s=raw_serial()
    for e,policy in ((0,'WRONG'),(1,'TIMEOUT')):
        s=re.sub(rf'^P2_ACK {e} ([0-9a-f]{{32}})$',rf'P3_REJECT {e} \1 {policy}',s,flags=re.M)
        s=s.replace(f'P1_SIGNAL {e} ',f'P3_DENY {e} {policy}\nP3_CLEANUP_SIGNAL {e} ')
    return s
class Test(unittest.TestCase):
    def test_denial_lifecycle(self):
        cases,lifecycle=negative_serial(fixture());self.assertEqual([x['policy'] for x in cases],['WRONG','TIMEOUT']);self.assertEqual(len(lifecycle['frames']),12)
    def test_fail_closed(self):
        s=fixture()
        for bad in (s.replace('P3_DENY 0 WRONG','P3_DENY 0 TIMEOUT'),s.replace('P3_REJECT 0 ','P2_ACK 0 '),s.replace('P3_CLEANUP_SIGNAL 0 ','P1_SIGNAL 0 '),s.replace('P3_CLEANUP_SIGNAL 0 ','P1_CLEANUP_SIGNAL 0 '),s.replace('P2_RECHECK 0 0 0 0 0 1','P2_RECHECK 0 0 0 0 1 1'),s.replace('P2_RECHECK 0 0 0 0 0 1','P2_RECHECK 0 0 0 0 0 0'),s.replace('P3_DENY 1 TIMEOUT\n',''),s.replace('P3_CLEANUP_SIGNAL 0 0 0 1','P3_CLEANUP_SIGNAL 0 0 0 2'),s.replace('P3_DENY 0 WRONG\nP3_CLEANUP_SIGNAL 0 0 0 1','P3_CLEANUP_SIGNAL 0 0 0 1\nP3_DENY 0 WRONG')):
            with self.assertRaises(ValueError):negative_serial(bad)
    def test_raw(self):
        with tempfile.TemporaryDirectory() as t:
            out=Path(t);(out/'serial').write_text(fixture());q=[{'request':{'execute':'qom-list','id':0}},{'id':0,'return':[{'name':'graphics','type':'child<virtio-gpu-pci>'}]}];frames=[];held=[]
            def cap(file,p,w,h):
                raw=ppm(p,w,h);(out/file).write_bytes(raw);i=len(q)
                q.extend([{'request':{'execute':'screendump','id':i,'arguments':{'filename':file}}},{'return':{},'id':i}])
                return dict(pattern=p,width=w,height=h,matched=True,sha256=hashlib.sha256(raw).hexdigest(),qmp_id=i)
            for e in (0,1):
                w,h=((1280,800),(1920,1080))[e]
                for i,p in enumerate((0,1,1,1,2,3)):
                    if i==5:held.append(dict(epoch=e,nonce=str(e+1)*32,request_ns=1,capture_ns=2,action_ns=3,policy='WRONG' if e==0 else 'TIMEOUT',sent_nonce='0'+'1'*31 if e==0 else None,**cap(f'held{e}.ppm',e*4+2,w,h)))
                    frames.append(dict(frame=e*6+i,**cap(f'frame{e*6+i}.ppm',e*4+p,w,h)))
            def write(n,o):(out/n).write_text(json.dumps(o))
            write('qmp.json',q);write('frames.json',frames);write('held.json',held);write('summary.json',dict(scope_pass=True,natural_exit=0,final_returncode=0))
            self.assertEqual(verify(out,'plain')['held_pixels'],3097600)
            for e,k,v in ((0,'sent_nonce','1'*32),(1,'sent_nonce','2'*32),(0,'policy','TIMEOUT'),(0,'action_ns',1_000_000_002)):
                bad=copy.deepcopy(held);bad[e][k]=v;write('held.json',bad)
                with self.assertRaises(ValueError):verify(out,'plain')
            write('held.json',held)
            raw=(out/'held0.ppm').read_bytes();(out/'held0.ppm').write_bytes(raw[:-1]+bytes([raw[-1]^1]))
            with self.assertRaises(ValueError):verify(out,'plain')
if __name__=='__main__':unittest.main()
