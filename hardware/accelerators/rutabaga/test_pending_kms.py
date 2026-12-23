import unittest
from pending_kms_check import verify

def fixture():
    lines=['P1_DEVICE 0 0 0 virtio_gpu','P1_DEVICE 1 0 0 vgem','P1_DRIVERS virtio_gpu vgem 3']
    for e,hold in ((0,100),(1,250)):
        start=e*6;f=e*4;w,h=((1280,800),(1920,1080))[e];base=10*(e+1);fb=base+3;plane=31;crtc=33;token=start+6
        for i,pat,b in ((0,f,base),(1,f+1,base+1),(2,f+1,base+1),(3,f+1,base+1),(4,f+2,base+2)):
            if i==1:lines.append(f'FENCE_SIGNALED {e} {start+i} 1 1')
            if i in (2,3):lines.extend([f'REJECTED {e} {start+i} -1 22 -1',f'NO_EVENT {e} {start+i} 0'])
            if i==4:lines.extend([f'INPUT_VALID {e} {start+i} 4 1 1',f'FENCE_SIGNALED {e} {start+i} 1 1'])
            lines.extend([f'READBACK {e} {start+i} {plane} {b} {b}',f'FRAME_READY {start+i} {pat} {w} {h}'])
        lines.extend([f'P1_BEGIN {e} {start+5} {hold} {plane} {crtc} {fb}',f'P1_CREATE {e} 0 0 1 256 16384',f'P1_PRIME {e} 0 0 5',f'P1_ATTACH {e} 0 0 {e+1}',f'P1_EXPORT {e} 0 0 6',f'P1_INFO {e} INPUT_INITIAL 6 0 0 0 1',f'P1_ATOMIC {e} 0 0 6 7 {token}',f'P1_HELD {e} {hold} 0 0 0 0 0',f'P1_INFO {e} INPUT_HELD 6 0 0 0 1',f'P1_INFO {e} OUTPUT_HELD 7 0 0 0 1',f'P1_SIGNAL {e} 0 0 {e+1}',f'P1_INFO {e} INPUT_RELEASED 6 0 0 1 1',f'P1_INFO {e} OUTPUT_RELEASED 7 0 0 1 1',f'P1_FLIP {e} {token} {crtc} 0 1 2',f'P1_CLOSE {e} OUTPUT 7 0',f'P1_CLOSE {e} INPUT 6 0',f'P1_CLOSE {e} DMABUF 5 0',f'P1_RETIRE {e} 0 0 1',f'P1_END {e} retired 0',f'READBACK {e} {start+5} {plane} {fb} {fb}',f'FRAME_READY {start+5} {f+3} {w} {h}',f'EPOCH_RETIRED {e}'])
    return '\n'.join(lines+['P1_DEVICE_CLOSE 0','SCANOUT_END retired 0'])
class Test(unittest.TestCase):
 def test_valid(self):self.assertEqual(len(verify(fixture())['cases']),2)
 def test_fail_closed(self):
  raw=fixture()
  for a,b in [('P1_HELD 0 100 0 0 0 0 0','P1_HELD 0 100 1 0 0 1 0'),('P1_INFO 0 OUTPUT_HELD 7 0 0 0 1','P1_INFO 0 OUTPUT_HELD 7 0 0 1 1'),('P1_SIGNAL 0 0 0 1','P1_SIGNAL 0 0 0 2'),('P1_INFO 1 INPUT_RELEASED 6 0 0 1 1','P1_INFO 1 INPUT_RELEASED 6 0 0 0 1'),('P1_FLIP 1 12 33 0 1 2','P1_FLIP 1 11 33 0 1 2'),('P1_CLOSE 0 OUTPUT 7 0','P1_CLOSE 0 OUTPUT 7 -1'),('P1_RETIRE 0 0 0 1','P1_RETIRE 0 -1 1 1'),('P1_DRIVERS virtio_gpu vgem 3','P1_DRIVERS virtio_gpu vgem 1'),('REJECTED 0 2 -1 22 -1','REJECTED 0 2 0 0 7'),('FRAME_READY 5 3 1280 800','FRAME_READY 5 2 1280 800'),('P1_END 1 retired 0','P1_END 1 retired 0\nP1_END 1 retired 0')]:
   self.assertIn(a,raw)
   with self.subTest(a=a),self.assertRaises(ValueError):verify(raw.replace(a,b,1))
if __name__=='__main__':unittest.main()
