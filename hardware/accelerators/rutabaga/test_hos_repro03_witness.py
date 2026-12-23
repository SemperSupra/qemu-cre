import copy,tempfile,unittest
from pathlib import Path
from hos_repro03_witness import rows,compare
class Tests(unittest.TestCase):
 def test_hash_controls(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td);(p/'x.o').write_bytes(b'old');(p/'a.h').write_bytes(b'header');(p/'meson-private').mkdir();(p/'meson-private'/'probe.o').write_bytes(b'probe')
   a=rows(p,'objects');self.assertEqual(set(a),{'x.o'})
   (p/'x.o').write_bytes(b'new');b=rows(p,'objects');self.assertNotEqual(a,b);self.assertEqual(set(rows(p,'generated')),{'a.h'})
 def test_pair_controls(self):
  a=dict(schema=1,objects={'o':1},generated={'g':2},source={'s':3},stage={'t':4},qemu_tar_sha256='a',linked={'sha256':'b'},config={'option_file_sha256':'c','normalized_options':{'foo':'d'},'config_and_compiler_commands':{'bar':'e'}})
  self.assertTrue(compare(a,a)['linked_same']);self.assertEqual(sum(compare(a,a)['counts'].values()),0)
  b=copy.deepcopy(a);b['objects']['o']=2;b['linked']['sha256']='x';b['config']['normalized_options']['foo']='y'
  d=compare(a,b);self.assertFalse(d['linked_same']);self.assertEqual(d['differences']['objects'],['o']);self.assertEqual(d['differences']['normalized_options'],['foo'])
