import unittest
from input_fence_cycle_check import events

def fixture():
    rows=[]
    for e,(w,h) in enumerate(((64,64),(96,96))):
        f,s=e*4,e*5;old=e*10+10;seedfb=old+1;new=old+2
        rows.extend([f'MODE {e} {w} {h}',f'EPOCH_BEGIN {e}',f'BUFFER {f} {w} {h} {w*4} {w*4*h}',f'FENCE_PROP {e} 31 33 17 18 19 {old}',f'READBACK {e} {s} 31 {old} {old}',f'FRAME_READY {s} {f} {w} {h}',f'BUFFER {f+1} {w} {h} {w*4} {w*4*h}',f'FENCE_REQUEST {e} {s+1} {s+2} {seedfb} -1',f'ATOMIC_NONBLOCK {e} {s+1} 0 0',f'FENCE_FD {e} {s+1} 4',f'FENCE_SIGNALED {e} {s+1} 1 1',f'FLIP_COMPLETE {e} {s+1} {s+2} 33 0 10 100',f'FENCE_RETAINED {e} {s+1} 4',f'READBACK {e} {s+1} 31 {seedfb} {seedfb}',f'FRAME_READY {s+1} {f+1} {w} {h}',f'BUFFER {f+2} {w} {h} {w*4} {w*4*h}'])
        for i,tag,kind,err in ((s+2,'NON_SYNC_FD','NON_SYNC',25),(s+3,'CLOSED_SYNC_FD','CLOSED_SYNC',9)):
            rows.extend([f'{tag} {e} {i} 5 {err}',f'INVALID_INPUT {e} {i} {kind} 5 {new} {i+1}',f'REJECTED {e} {i} -1 22 -1',f'NO_EVENT {e} {i} 0',f'READBACK {e} {i} 31 {seedfb} {seedfb}',f'FRAME_READY {i} {f+1} {w} {h}'])
        i=s+4
        rows.extend([f'INPUT_VALID {e} {i} 4 1 1',f'FENCE_REQUEST {e} {i} {i+1} {new} 4',f'ATOMIC_NONBLOCK {e} {i} 0 0',f'INPUT_CLOSED {e} {i} 4',f'FENCE_FD {e} {i} 5',f'FENCE_SIGNALED {e} {i} 1 1',f'FLIP_COMPLETE {e} {i} {i+1} 33 0 20 100',f'FENCE_CLOSED {e} {i} 5',f'READBACK {e} {i} 31 {new} {new}',f'FRAME_READY {i} {f+2} {w} {h}',f'EPOCH_RETIRED {e}'])
    return '\n'.join(rows+['SCANOUT_END retired 0'])+'\n'
class Controls(unittest.TestCase):
    def test_receipts(self):
        raw=fixture()
        for b in ('plain','rutabaga'):
            self.assertTrue(events(raw,b))
            for row in raw.splitlines():self.assertFalse(events(raw.replace(row+'\n','',1),b),row)
            for x,y in [('REJECTED 0 2 -1 22 -1','REJECTED 0 2 0 0 5'),('NO_EVENT 0 3 0','NO_EVENT 0 3 1'),('INPUT_VALID 0 4 4 1 1','INPUT_VALID 0 4 5 1 1'),('READBACK 0 3 31 11 11','READBACK 0 3 31 12 11'),('FENCE_SIGNALED 0 4 1 1','FENCE_SIGNALED 0 4 0 1'),('INPUT_CLOSED 0 4 4','INPUT_CLOSED 0 4 5')]:
                self.assertIn(x,raw);self.assertFalse(events(raw.replace(x,y,1),b),x)
