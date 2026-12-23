import unittest
from flip_cycle_check import events

def sample():
    rows=[]
    for e in range(2):
        w,h=(64,65) if e==0 else (96,97)
        rows.extend([f'MODE {e} {w} {h}',f'EPOCH_BEGIN {e}'])
        for j in range(4):
            f=e*4+j;rows.append(f'BUFFER {f} {w} {h} {w*4} {w*4*h}')
            if not j:rows.append(f'MODESET {f} 42')
            else:rows.extend([f'FLIP_REQUEST {f} {f+1} 42',f'FLIP_COMPLETE {f} {f+1} 42 {f} 1000 0'])
            rows.append(f'FRAME_READY {f} {w} {h}')
        rows.append(f'EPOCH_RETIRED {e}')
    return '\n'.join(rows)+'\n'

class FlipCycle(unittest.TestCase):
    def test_receipts(self):
        s=sample()
        for backend in ('plain','rutabaga'):
            self.assertTrue(events(s,backend))
            for row in s.splitlines():
                self.assertFalse(events(s.replace(row+'\n','',1),backend),row)
            self.assertFalse(events(s.replace('FLIP_COMPLETE 1 2 42','FLIP_COMPLETE 1 3 42'),backend))
            self.assertFalse(events(s.replace('FLIP_COMPLETE 1 2 42','FLIP_COMPLETE 1 2 43'),backend))
            self.assertFalse(events(s.replace('FLIP_COMPLETE 1 2 42 1 1000 0','FLIP_COMPLETE 1 2 42 1 1000 1000000'),backend))
            self.assertFalse(events(s.replace('FLIP_REQUEST 1 2 42\n','FLIP_REQUEST 1 2 42\nFLIP_REQUEST 1 2 42\n'),backend))
