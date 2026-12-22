import unittest
from diagnose import correlate

mapper = "date time 14 19 E crepixels: GoldfishMapper:102 GoldfishAddressSpaceHostMemoryAllocator failed to open"
fatal = "date time 14 19 F libc : Fatal signal 6 (SIGABRT), pid 14 (crepixels)"


class Attribution(unittest.TestCase):
    def test_isolation(self):
        for rows in ([mapper], [fatal], [fatal, mapper], [mapper, fatal.replace('14','15')],
                     [mapper, fatal.replace('pid 14','pid 15')],
                     [mapper, fatal.replace('crepixels','other')],
                     [mapper, fatal.replace('signal 6','signal 9')]):
            self.assertEqual(correlate(rows, []), [])
        self.assertEqual(correlate([mapper, fatal, fatal], []),
                         [dict(role='probe', pid=14, errors=[1, 2], pl011=[])])

    def test_worker(self):
        rows = [mapper.replace('crepixels','android.hardware.graphics.composer3-service.ranchu'),
                fatal.replace('crepixels','binder:14_2')]
        receipt = "init: Service 'vendor.hwcomposer-3' (pid 14) received signal 6"
        for serial in ([], [receipt, receipt], [receipt.replace('14','15')]):
            self.assertEqual(correlate(rows, serial), [])
        self.assertEqual(correlate(rows, [receipt])[0]['role'], 'composer')
