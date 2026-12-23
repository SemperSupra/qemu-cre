import gzip,os,tempfile,unittest
from pathlib import Path
from hos_repro02_pack import pack
class Tests(unittest.TestCase):
 def test_deterministic(self):
  with tempfile.TemporaryDirectory() as t:
   p=Path(t);a=p/'a';b=p/'b';a.mkdir();b.mkdir()
   for x,names in ((a,['z','init']),(b,['init','z'])):
    for n in names:(x/n).write_bytes(n.encode())
   os.utime(a/'init',(123,123));os.chmod(a/'init',0o700)
   self.assertEqual(pack(a,p/'a.gz'),pack(b,p/'b.gz'))
   self.assertEqual((p/'a.gz').read_bytes(),(p/'b.gz').read_bytes())
   raw=gzip.decompress((p/'a.gz').read_bytes());i=0;names=[]
   while i<len(raw):
    self.assertEqual(raw[i:i+6],b'070701')
    fields=[int(raw[i+6+j*8:i+14+j*8],16) for j in range(13)]
    n=raw[i+110:i+110+fields[11]-1].decode();names.append(n)
    i=(i+110+fields[11]+3)//4*4;i=(i+fields[6]+3)//4*4
   self.assertEqual(names,['.','./init','./z','TRAILER!!!'])
   (b/'z').write_bytes(b'changed');self.assertNotEqual(pack(a,p/'a.gz'),pack(b,p/'b.gz'))
   (b/'link').symlink_to('z')
   with self.assertRaises(ValueError):pack(b,p/'b.gz')
if __name__=='__main__':unittest.main()
