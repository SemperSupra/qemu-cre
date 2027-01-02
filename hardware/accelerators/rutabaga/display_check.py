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
    if frame not in (0,1,2,3) or not (64<=w<=1920 and 64<=h<=1080):
        raise ValueError('invalid expected shape')
    m=re.match(rb'P6[ \t\r\n]+(\d+)[ \t\r\n]+(\d+)[ \t\r\n]+255\r?\n',raw)
    if not m:
        raise ValueError('invalid PPM header')
    sw,sh=map(int,m.groups())
    if (sw,sh)!=(w,h) or len(raw)-m.end()!=w*h*3:
        return dict(width=sw,height=sh,expected=[w,h],matched=False,reason='shape')
    top=COLORS[frame][0]*(w//2)+COLORS[frame][1]*(w-w//2)
    bottom=COLORS[frame][2]*(w//2)+COLORS[frame][3]*(w-w//2)
    expected=top*(h//2)+bottom*(h-h//2)
    data=raw[m.end():]
    return dict(width=w,height=h,matched=data==expected,
                pixel_count=w*h,wrong_pixels=sum(data[i:i+3]!=expected[i:i+3] for i in range(0,len(data),3)) if data!=expected else 0)


def events(serial,profile):
    """Check ordered guest event receipts independently of pixel samples."""
    if profile not in ('lifecycle','exchange'):raise ValueError('profile')
    epochs=2 if profile=='lifecycle' else 1
    rows=serial.splitlines()
    markers=[]
    pids=[]
    for row in rows:
        words=row.split()
        if not words:continue
        tag=words[0]
        if tag in ('EPOCH_BEGIN','EPOCH_RETIRED') and len(words)==2:
            markers.append((tag,words[1]))
        elif tag=='FRAME_READY' and len(words)==4:
            markers.append((tag,words[1]))
        elif tag=='PRODUCER_RELEASE' and len(words)==3:
            if words[2]!='0':return False
            markers.append((tag,words[1]))
        elif tag=='PRODUCER_EXIT' and len(words)==4:
            if words[3]!='0' or not words[2].isdigit() or int(words[2])<=1:return False
            pids.append(words[2]);markers.append((tag,words[1]))
        elif tag=='CONSUMER_IMPORT' and len(words)==3:
            if not words[2].isdigit() or int(words[2])<=0:return False
            markers.append((tag,words[1]))
        elif tag in ('EPOCH_BEGIN','EPOCH_RETIRED','FRAME_READY','PRODUCER_RELEASE','PRODUCER_EXIT','CONSUMER_IMPORT'):
            return False
    want=[]
    for epoch in range(epochs):
        want.append(('EPOCH_BEGIN',str(epoch)))
        for frame in range(epoch*2,epoch*2+2):
            if profile=='exchange':
                want.extend((tag,str(frame)) for tag in ('PRODUCER_RELEASE','PRODUCER_EXIT','CONSUMER_IMPORT'))
            want.append(('FRAME_READY',str(frame)))
        want.append(('EPOCH_RETIRED',str(epoch)))
    return markers==want and (profile!='exchange' or len(set(pids))==2)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('ppm',type=Path)
    p.add_argument('frame',type=int)
    p.add_argument('width',type=int)
    p.add_argument('height',type=int)
    a=p.parse_args()
    print(json.dumps(check(a.ppm.read_bytes(),a.frame,a.width,a.height),sort_keys=True))
