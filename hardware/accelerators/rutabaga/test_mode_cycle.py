import unittest
from mode_cycle_check import check, events

def expected(i,w,h):
    colors=((0xff0000,0x00ff00,0x0000ff,0xffffff),(0x00ffff,0xff00ff,0xffff00,0),(0x0000ff,0xffffff,0xff0000,0x00ff00),(0xffff00,0,0x00ffff,0xff00ff))
    pal=[(c^(i//4*0x111111)).to_bytes(3,'big') for c in colors[i%4]]
    return f'P6\n{w} {h}\n255\n'.encode()+b''.join(pal[2*(y>=h//2)+(x>=w//2)] for y in range(h) for x in range(w))

def sample():
    rows=[]
    for e in range(8):
        w,h=(64,65) if e%2==0 else (96,97)
        rows.extend([f'MODE {e} {w} {h}',f'EPOCH_BEGIN {e}'])
        for f in (2*e,2*e+1):
            rows.extend([f'BUFFER {f} {w} {h} {w*4} {w*4*h}',f'FRAME_READY {f} {w} {h}'])
        rows.append(f'EPOCH_RETIRED {e}')
    return '\n'.join(rows)+'\n'

class ModeCycle(unittest.TestCase):
    def test_patterns(self):
        raw=[]
        for i in range(16):
            pic=expected(i,65,67);raw.append(pic)
            self.assertTrue(check(pic,i,65,67)['matched'])
            self.assertFalse(check(pic,(i+1)%16,65,67)['matched'])
            self.assertEqual(check(pic[:-1]+bytes([pic[-1]^1]),i,65,67)['wrong_pixels'],1)
            self.assertFalse(check(pic[:-1],i,65,67)['matched'])
        self.assertEqual(len(set(raw)),16)
    def test_receipts(self):
        s=sample()
        for p in ('plain','rutabaga'):
            self.assertTrue(events(s,p))
            for row in s.splitlines():self.assertFalse(events(s.replace(row+'\n','',1),p),row)
            self.assertFalse(events(s.replace('BUFFER 0 64 65 256 16640','BUFFER 0 64 65 255 16640'),p))
            self.assertFalse(events(s.replace('FRAME_READY 0 64 65','FRAME_READY 0 96 97'),p))
