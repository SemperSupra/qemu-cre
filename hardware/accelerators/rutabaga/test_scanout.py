import unittest
from scanout_check import check,COLORS

def fixture(frame,w=64,h=64):
    a,b,c,d=COLORS[frame]
    return f'P6\n{w} {h}\n255\n'.encode()+(a*(w//2)+b*(w-w//2))*(h//2)+(c*(w//2)+d*(w-w//2))*(h-h//2)

class Oracle(unittest.TestCase):
    def test_patterns(self):
        for frame in (0,1):
            ppm=fixture(frame)
            self.assertTrue(check(ppm,frame,64,64)['matched'])
            self.assertFalse(check(ppm,1-frame,64,64)['matched'])
            self.assertEqual(check(ppm[:-1]+b'\x11',frame,64,64)['wrong_pixels'],1)
            self.assertFalse(check(ppm,frame,65,64)['matched'])

    def test_invalid(self):
        with self.assertRaises(ValueError):check(b'invalid',0,64,64)
        with self.assertRaises(ValueError):check(fixture(0),2,64,64)
        self.assertFalse(check(fixture(0)[:-1],0,64,64)['matched'])
