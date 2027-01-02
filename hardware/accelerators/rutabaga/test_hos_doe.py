import unittest,sys,tempfile,gzip,hashlib,json
from pathlib import Path
from hos_doe_audit import oracle,audit,PALETTES
from hos_doe_host import plan,SHAPES
class Tests(unittest.TestCase):
 def test_schedule(self):
  self.assertEqual(sorted(plan(i)[0][0] for i in range(1,5)),['plain','plain','rutabaga','rutabaga'])
  for i in range(1,5):self.assertEqual(len(plan(i)[1]),3)
 def test_oracle(self):
  raw=b'P6\n2 2\n255\n'+bytes.fromhex('ff000000ff000000ffffffff')
  oracle(raw,0,2,2)
  for mutant in (raw[:-1],raw[:-1]+b'\0',raw.replace(b'2 2',b'3 2')):
   with self.assertRaises(ValueError):oracle(mutant,0,2,2)
 def test_incomplete(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);b,o=plan(1);(p/'plan.json').write_text(json.dumps(dict(block=1,backends=b,order=o)));(p/'failures.json').write_text('["FAIL"]')
   with self.assertRaisesRegex(ValueError,'failure recorded'):audit(p,1)
if __name__=='__main__':unittest.main()
