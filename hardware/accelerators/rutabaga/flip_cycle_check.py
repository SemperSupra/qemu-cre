"""Ordered event and framebuffer receipt checks for ordinary page-flips."""

def events(serial,profile):
    if profile not in ('plain','rutabaga'):raise ValueError('profile')
    tags=('MODE','EPOCH_BEGIN','BUFFER','MODESET','FLIP_REQUEST','FLIP_COMPLETE','FRAME_READY','EPOCH_RETIRED')
    rows=[row.split() for row in serial.splitlines() if row.split() and row.split()[0] in tags]
    pos=0;shapes=[];pitches=[];crtc=None
    def take(*prefix):
        nonlocal pos
        row=rows[pos];pos+=1
        if row[:len(prefix)]!=list(prefix):raise ValueError('marker')
        return row[len(prefix):]
    def exact(*words):
        if take(*words):raise ValueError('extra fields')
    try:
        for epoch in range(2):
            w,h=map(int,take('MODE',str(epoch)));shapes.append((w,h))
            if not (64<=w<=1920 and 64<=h<=1080):return False
            exact('EPOCH_BEGIN',str(epoch))
            for i in range(4):
                f=epoch*4+i
                pitch,size=map(int,take('BUFFER',str(f),str(w),str(h)));pitches.append(pitch)
                if pitch<w*4 or size<pitch*h:return False
                if i==0:
                    cid,=map(int,take('MODESET',str(f)))
                    if cid<=0 or (crtc is not None and cid!=crtc):return False
                    crtc=cid
                else:
                    exact('FLIP_REQUEST',str(f),str(f+1),str(crtc))
                    seq,sec,usec=map(int,take('FLIP_COMPLETE',str(f),str(f+1),str(crtc)))
                    if not (0<=seq<=0xffffffff and 0<=sec<=0xffffffff and 0<=usec<1000000):return False
                exact('FRAME_READY',str(f),str(w),str(h))
            exact('EPOCH_RETIRED',str(epoch))
        return pos==len(rows) and shapes[0]!=shapes[1] and len(set(pitches))>=2
    except (ValueError,IndexError):return False
