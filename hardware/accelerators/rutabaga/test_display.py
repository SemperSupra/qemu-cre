import unittest
from display_check import check,events,COLORS

def ppm(i,w=64,h=64):
    a,b,c,d=COLORS[i]
    return f'P6\n{w} {h}\n255\n'.encode()+(a*(w//2)+b*(w-w//2))*(h//2)+(c*(w//2)+d*(w-w//2))*(h-h//2)

def serial(profile):
    rows=[]
    for epoch in range(2 if profile=='lifecycle' else 1):
        rows.append(f'EPOCH_BEGIN {epoch}')
        for i in range(epoch*2,epoch*2+2):
            if profile=='exchange':
                rows.extend((f'PRODUCER_RELEASE {i} 0',f'PRODUCER_EXIT {i} {i+20} 0',f'CONSUMER_IMPORT {i} {i+7}'))
            rows.append(f'FRAME_READY {i} 64 64')
        rows.append(f'EPOCH_RETIRED {epoch}')
    return '\n'.join(rows)+'\n'

class Display(unittest.TestCase):
    def test_pixels(self):
        for i in range(4):
            raw=ppm(i)
            self.assertTrue(check(raw,i,64,64)['matched'])
            self.assertFalse(check(raw,(i+1)%4,64,64)['matched'])
            self.assertEqual(check(raw[:-1]+bytes([raw[-1]^1]),i,64,64)['wrong_pixels'],1)
            self.assertFalse(check(raw[:-1],i,64,64)['matched'])

    def test_epoch(self):
        raw=serial('lifecycle')
        self.assertTrue(events(raw,'lifecycle'))
        self.assertFalse(events(raw.replace('EPOCH_RETIRED 0\n',''),'lifecycle'))
        self.assertFalse(events(raw.replace('FRAME_READY 2','FRAME_READY 1'),'lifecycle'))

    def test_exchange(self):
        raw=serial('exchange')
        self.assertTrue(events(raw,'exchange'))
        self.assertFalse(events(raw.replace('PRODUCER_EXIT 0 20 0\n',''),'exchange'))
        self.assertFalse(events(raw.replace('PRODUCER_EXIT 1 21 0','PRODUCER_EXIT 1 20 0'),'exchange'))
        self.assertFalse(events(raw.replace('PRODUCER_RELEASE 1 0','PRODUCER_RELEASE 1 1'),'exchange'))
        self.assertFalse(events(raw.replace('CONSUMER_IMPORT 0 7','CONSUMER_IMPORT 0 0'),'exchange'))
