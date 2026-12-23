import unittest
from atomic_cycle_check import events

def sample():
    rows=[]
    for e in range(2):
        f=e*4;w,h=(64,65) if not e else (96,97);old,new=100+e*2,101+e*2
        rows.extend([f'MODE {e} {w} {h}',f'EPOCH_BEGIN {e}',f'BUFFER {f} {w} {h} {w*4} {w*4*h}',f'PLANE {e} 42 21 22 {old} 10',f'READBACK {e} INITIAL 42 {old} {old}',f'FRAME_READY {f} {f} {w} {h}',f'BUFFER {f+1} {w} {h} {w*4} {w*4*h}',f'CANDIDATE {e} {new}',f'ATOMIC {e} VALID_TEST 0 0',f'READBACK {e} VALID_TEST 42 {old} {old}',f'FRAME_READY {f+1} {f} {w} {h}',f'ATOMIC {e} INVALID_TEST -1 22',f'READBACK {e} INVALID_TEST 42 {old} {old}',f'FRAME_READY {f+2} {f} {w} {h}',f'ATOMIC {e} COMMIT 0 0',f'READBACK {e} COMMIT 42 {new} {new}',f'FRAME_READY {f+3} {f+1} {w} {h}',f'EPOCH_RETIRED {e}'])
    return '\n'.join(rows)+'\n'

class AtomicCycle(unittest.TestCase):
    def test_receipts(self):
        s=sample()
        for b in ('plain','rutabaga'):
            self.assertTrue(events(s,b))
            self.assertTrue(events(s.replace('INVALID_TEST -1 22','INVALID_TEST -1 28'),b))
            for row in s.splitlines():self.assertFalse(events(s.replace(row+'\n','',1),b),row)
            for a,c in [('INVALID_TEST -1 22','INVALID_TEST 0 0'),('VALID_TEST 42 100 100','VALID_TEST 42 101 100'),('COMMIT 42 101 101','COMMIT 42 100 101'),('FRAME_READY 3 1','FRAME_READY 3 0')]:
                self.assertFalse(events(s.replace(a,c,1),b),a)
