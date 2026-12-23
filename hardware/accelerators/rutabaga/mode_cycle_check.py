"""PPM oracle and ordered guest lifecycle for the generic display fixtures."""
import argparse
import json
import re
from pathlib import Path

COLORS=((b'\xff\0\0',b'\0\xff\0',b'\0\0\xff',b'\xff\xff\xff'),
        (b'\0\xff\xff',b'\xff\0\xff',b'\xff\xff\0',b'\0\0\0'),
        (b'\0\0\xff',b'\xff\xff\xff',b'\xff\0\0',b'\0\xff\0'),
        (b'\xff\xff\0',b'\0\0\0',b'\0\xff\xff',b'\xff\0\xff'))

def check(raw,frame,w,h):
    if frame not in range(16) or not (64<=w<=1920 and 64<=h<=1080):
        raise ValueError('invalid expected shape')
    m=re.match(rb'P6[ \t\r\n]+(\d+)[ \t\r\n]+(\d+)[ \t\r\n]+255\r?\n',raw)
    if not m:
        raise ValueError('invalid PPM header')
    sw,sh=map(int,m.groups())
    if (sw,sh)!=(w,h) or len(raw)-m.end()!=w*h*3:
        return dict(width=sw,height=sh,expected=[w,h],matched=False,reason='shape')
    pal=tuple(bytes(v^((frame//4)*17) for v in rgb) for rgb in COLORS[frame%4])
    top=pal[0]*(w//2)+pal[1]*(w-w//2)
    bottom=pal[2]*(w//2)+pal[3]*(w-w//2)
    expected=top*(h//2)+bottom*(h-h//2)
    data=raw[m.end():]
    return dict(width=w,height=h,matched=data==expected,
                pixel_count=w*h,wrong_pixels=sum(data[i:i+3]!=expected[i:i+3] for i in range(0,len(data),3)) if data!=expected else 0)


def events(serial,profile):
    if profile not in ('plain','rutabaga'):raise ValueError('profile')
    rows=[row.split() for row in serial.splitlines() if row.split() and row.split()[0] in ('MODE','EPOCH_BEGIN','BUFFER','FRAME_READY','EPOCH_RETIRED')]
    pos=0;shapes=[];pitches=[]
    try:
        for epoch in range(8):
            mode=rows[pos];pos+=1
            if len(mode)!=4 or mode[:2]!=['MODE',str(epoch)]:return False
            w,h=map(int,mode[2:]);shapes.append((w,h))
            if not (64<=w<=1920 and 64<=h<=1080):return False
            if rows[pos]!=['EPOCH_BEGIN',str(epoch)]:return False
            pos+=1
            for frame in range(epoch*2,epoch*2+2):
                b=rows[pos];pos+=1
                if len(b)!=6 or b[:4]!=['BUFFER',str(frame),str(w),str(h)]:return False
                pitch,size=map(int,b[4:]);pitches.append(pitch)
                if pitch<w*4 or size<pitch*h:return False
                if rows[pos]!=['FRAME_READY',str(frame),str(w),str(h)]:return False
                pos+=1
            if rows[pos]!=['EPOCH_RETIRED',str(epoch)]:return False
            pos+=1
        return pos==len(rows) and shapes[0]!=shapes[1] and all(s==shapes[i%2] for i,s in enumerate(shapes)) and len(set(pitches))>=2
    except (ValueError,IndexError):return False
