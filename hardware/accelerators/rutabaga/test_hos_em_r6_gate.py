import unittest
from hos_em_r6_gate import Gate
class Test(unittest.TestCase):
 def run_arm(self,trace):
  g=Gate(trace)
  for gen in range(6):
   for j in range(5):g.create(gen,j,j+1,j+100,5120,4096000,1280,800)
   for j in range(5):
    if (gen,j)==(1,0):g.stale_control(gen,j,j+1,j+100,1280,800)
    g.accept_frame(gen,j,j+1,j+100,1280,800)
   for j in range(5):g.retire(gen,j,j+1,j+100,0)
  return g.result()
 def test_arm(self):
  a,b=self.run_arm(False),self.run_arm(True)
  self.assertEqual(a['logical_ops'],b['logical_ops']);self.assertEqual(len(b['trace_rows']),90)
  self.assertEqual(len(a['trace_rows']),0);self.assertEqual(a['live_slots'],0)
 def test_refusals(self):
  g=Gate(True);g.create(0,0,1,100,5120,4096000,1280,800)
  for f,msg in [(lambda:g.create(0,0,2,101,5120,4096000,1280,800),'generation'),(lambda:g.create(0,1,1,101,5120,4096000,1280,800),'handle/fb identity'),(lambda:g.accept_frame(1,0,1,100,1280,800),'stale generation'),(lambda:g.accept_frame(0,0,2,100,1280,800),'handle/fb mismatch'),(lambda:g.accept_frame(0,0,1,100,1920,1080),'frame range'),(lambda:g.retire(0,0,1,100,0),'retire witness'),(lambda:g.create(0,1,2,101,1,1,1280,800),'buffer span')]:
   before=g.snapshot()
   with self.assertRaisesRegex(ValueError,msg):f()
   self.assertEqual(before,g.snapshot())
  g.accept_frame(0,0,1,100,1280,800);g.retire(0,0,1,100,0)
  with self.assertRaisesRegex(ValueError,'inactive slot'):g.accept_frame(0,0,1,100,1280,800)
if __name__=='__main__':unittest.main()
