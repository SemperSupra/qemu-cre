import unittest
from fence_cycle_check import events

def sample():
    rows=[]
    for e in range(2):
        f,s=e*4,e*3;w,h=(64,65) if not e else (96,97);old=100+e*3
        rows.extend([f'MODE {e} {w} {h}',f'EPOCH_BEGIN {e}',f'BUFFER {f} {w} {h} {w*4} {w*4*h}',f'FENCE_PROP {e} 42 33 21 22 {old}',f'READBACK {e} {s} 42 {old} {old}',f'FRAME_READY {s} {f} {w} {h}'])
        for j in (1,2):
            n=s+j;fb=old+j;rows.extend([f'BUFFER {f+j} {w} {h} {w*4} {w*4*h}',f'FENCE_REQUEST {e} {n} {n+1} {fb}',f'ATOMIC_NONBLOCK {e} {n} 0 0',f'FENCE_FD {e} {n} 7',f'FENCE_SIGNALED {e} {n} 1 1',f'FLIP_COMPLETE {e} {n} {n+1} 33 0 1000 0',f'FENCE_CLOSED {e} {n} 7',f'READBACK {e} {n} 42 {fb} {fb}',f'FRAME_READY {n} {f+j} {w} {h}'])
        rows.append(f'EPOCH_RETIRED {e}')
    return '\n'.join(rows)+'\n'

class FenceCycle(unittest.TestCase):
    def test_receipts(self):
        s=sample()
        for b in ('plain','rutabaga'):
            self.assertTrue(events(s,b))
            for row in s.splitlines():self.assertFalse(events(s.replace(row+'\n','',1),b),row)
            for a,c in [('FENCE_SIGNALED 0 1 1 1','FENCE_SIGNALED 0 1 0 1'),('FLIP_COMPLETE 0 1 2 33','FLIP_COMPLETE 0 1 3 33'),('FENCE_CLOSED 0 1 7','FENCE_CLOSED 0 1 8'),('READBACK 0 1 42 101 101','READBACK 0 1 42 100 101')]:self.assertFalse(events(s.replace(a,c,1),b),a)
