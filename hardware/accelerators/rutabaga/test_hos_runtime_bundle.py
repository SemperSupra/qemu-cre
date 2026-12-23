import os,tempfile,unittest
from pathlib import Path
from hos_runtime_bundle import pack,restore,verify
class Test(unittest.TestCase):
 def test_deterministic(self):
  with tempfile.TemporaryDirectory() as t:
   p=Path(t);root=p/'root'
   for n in ('runtime/qemu-system-aarch64','runtime/libgfxstream_backend.so.0','runtime/librutabaga_gfx_ffi.so.0','runtime/COPYING','kernel','root.gz','reference/guest.c','vulkan/icd.json'):
    x=root/n;x.parent.mkdir(parents=True,exist_ok=True);x.write_bytes(n.encode())
   a=pack(root,p/'a.tar','fixture');m=restore(p/'a.tar',p/'restored',a['bundle_sha256'])
   os.utime(p/'restored/kernel',(123,123));b=pack(p/'restored',p/'b.tar','fixture')
   self.assertEqual(a,b);self.assertEqual((p/'a.tar').read_bytes(),(p/'b.tar').read_bytes())
   verify(p/'restored',m)
   (p/'restored/kernel').write_bytes(b'changed')
   with self.assertRaises(ValueError):verify(p/'restored',m)
   with self.assertRaises(ValueError):restore(p/'a.tar',p/'nope','0'*64)
   with self.assertRaises(ValueError):restore(p/'a.tar',p/'restored',a['bundle_sha256'])
 def test_missing(self):
  with tempfile.TemporaryDirectory() as t:
   p=Path(t)
   with self.assertRaises(ValueError):pack(p,p/'a.tar','fixture')
if __name__=='__main__':unittest.main()
