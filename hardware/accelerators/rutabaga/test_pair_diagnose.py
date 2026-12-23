import hashlib
import tempfile
import unittest
import zipfile
from pathlib import Path
from pair_diagnose import inventory,compare


def fixture(path,variant=''):
    guest=['kernel','ramdisk.img','system.img','probe']
    runtime=['runtime/qemu-system-aarch64','runtime/libgfxstream_backend.so.0',
             'runtime/librutabaga_gfx_ffi.so.0','vulkan/libvulkan_lvp.so',
             'vulkan/lvp_icd.json','runtime/COPYING','vulkan/copyright']
    log=''.join('a'*64+'  '+n+'\n' for n in guest)
    manifest=''.join(('b' if variant=='changed' and i==0 else 'a')*64+'  '+n+'\n' for i,n in enumerate(runtime))
    if variant=='missing':
        log=log.split('\n',1)[1]
    if variant=='duplicate':
        log+=log.splitlines()[0]+'\n'
    with zipfile.ZipFile(path,'w') as z:
        z.writestr('log',log)
        z.writestr('runtime.sha256',manifest)
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Pair(unittest.TestCase):
    def test_compare(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'a.zip'
            baseline=inventory(p,fixture(p))
            self.assertEqual(compare(baseline,baseline)['observed_identity'],'match-listed-bytes')
            changed=inventory(p,fixture(p,'changed'))
            self.assertEqual(list(compare(baseline,changed)['different']),['runtime/qemu-system-aarch64'])

    def test_reject(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'a.zip'
            for v in ('missing','duplicate'):
                expected=fixture(p,v)
                with self.assertRaises(ValueError):
                    inventory(p,expected)
            fixture(p)
            with self.assertRaises(ValueError):
                inventory(p,'0'*64)
            with self.assertRaises(ValueError):
                compare({'x':'a'},{'y':'a'})
