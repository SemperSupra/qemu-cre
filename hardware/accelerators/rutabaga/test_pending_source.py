import unittest
from pending_source_check import verify,TAGS
def sample():
    rows=['DEVICE 0 0 0 virtio_gpu','DEVICE 1 0 0 vgem','SELECTED vgem','PRIME_CAP 0 0 3']
    for e,h in ((0,100),(1,250)):
        rows.extend([f'CASE_BEGIN {e} {h}',f'SOURCE_CREATE {e} 0 0 1 256 16384',f'PRIME_EXPORT {e} 0 0 4',f'INVALID_EXPORT {e} -1 22 -1',f'SYNC_EXPORT {e} BASE 0 0 5',f'SYNC_INFO {e} BASE 0 0 1 1',f'SYNC_POLL {e} BASE 0 1 0 1',f'SOURCE_CLOSE {e} BASE 5',f'VGEM_ATTACH {e} 0 0 1',f'SYNC_EXPORT {e} PENDING 0 0 5',f'SYNC_INFO {e} PENDING 0 0 0 1',f'SYNC_POLL {e} HELD {h} 0 0 0',f'SYNC_INFO {e} PRE_SIGNAL 0 0 0 1',f'VGEM_SIGNAL {e} 0 0 1',f'SYNC_POLL {e} RELEASED 1000 1 0 1',f'SYNC_INFO {e} RELEASED 0 0 1 1',f'SOURCE_CLOSE {e} PENDING 5 0',f'SOURCE_CLOSE {e} DMABUF 4 0',f'SOURCE_RETIRE {e} 0 0 1',f'CASE_END {e} retired 0'])
    return '\n'.join(rows+['DEVICE_CLOSE 0','SOURCE_END retired 0'])+'\n'
class Test(unittest.TestCase):
    def test_receipts(self):
        raw=sample();self.assertEqual(len(verify(raw)['cases']),2)
        for row in raw.splitlines():
            if row.startswith(TAGS) or row=='DEVICE 1 0 0 vgem':
                with self.assertRaises(ValueError,msg=row):verify(raw.replace(row+'\n','',1))
        for a,b in [('SYNC_INFO 0 PENDING 0 0 0 1','SYNC_INFO 0 PENDING 0 0 1 1'),('SYNC_POLL 0 HELD 100 0 0 0','SYNC_POLL 0 HELD 100 1 0 1'),('VGEM_SIGNAL 0 0 0 1','VGEM_SIGNAL 0 -1 110 1'),('SYNC_INFO 0 RELEASED 0 0 1 1','SYNC_INFO 0 RELEASED 0 0 0 1'),('INVALID_EXPORT 1 -1 22 -1','INVALID_EXPORT 1 0 0 5'),('SOURCE_RETIRE 1 0 0 1','SOURCE_RETIRE 1 -1 5 1')]:
            self.assertIn(a,raw)
            with self.assertRaises(ValueError,msg=a):verify(raw.replace(a,b,1))
