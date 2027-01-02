import unittest
from hos_confirm_host import plan
from hos_confirm_audit import audit
class Test(unittest.TestCase):
 def test_balanced(self):
  self.assertEqual(sum(plan(i)[0][0]=='plain' for i in range(1,21)),10)
  for i in range(1,21):self.assertEqual(len(plan(i)[1]),3)
  for i in (0,21):
   with self.assertRaises(ValueError):plan(i)
if __name__=='__main__':unittest.main()

class AggregateTests(unittest.TestCase):
 def test_no_pseudoreplication(self):
  from hos_confirm_aggregate import summarize
  x=[dict(block=i,log_interaction=.4+i/1000,log_small=-.3,log_large=.1+i/1000,raw_frames=60,timed=36,warmup=24) for i in range(1,21)]
  s=summarize(x);self.assertEqual(s['n_allocations'],20);self.assertEqual(s['timed_within_block'],720);self.assertTrue(s['primary_interaction']['precision_met']);self.assertTrue(s['primary_interaction']['excludes_unity'])
  for y in (x[:19],x[:19]+[x[0]],x+[x[0]]):
   with self.assertRaises(ValueError):summarize(y)
