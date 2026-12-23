"""Ordinary atomic output-fence completion / event / frame receipt oracle."""
def events(serial,profile):
    if profile not in ('plain','rutabaga'):raise ValueError('profile')
    tags=('MODE','EPOCH_BEGIN','BUFFER','FENCE_PROP','READBACK','FRAME_READY','FENCE_REQUEST','ATOMIC_NONBLOCK','FENCE_FD','FENCE_SIGNALED','FLIP_COMPLETE','FENCE_CLOSED','EPOCH_RETIRED')
    rows=[row.split() for row in serial.splitlines() if row.split() and row.split()[0] in tags]
    pos=0;shapes=[];pitches=[]
    def take(*prefix):
        nonlocal pos
        x=rows[pos];pos+=1
        if x[:len(prefix)]!=list(prefix):raise ValueError('marker')
        return x[len(prefix):]
    def exact(*words):
        if take(*words):raise ValueError('extra fields')
    try:
        for epoch in range(2):
            e=str(epoch);f=epoch*4;s=epoch*3;w,h=map(int,take('MODE',e));shapes.append((w,h))
            if not (64<=w<=1920 and 64<=h<=1080):return False
            exact('EPOCH_BEGIN',e)
            def buffer(p):
                pitch,size=map(int,take('BUFFER',str(p),str(w),str(h)));pitches.append(pitch)
                if pitch<w*4 or size<pitch*h:raise ValueError('pitch')
            buffer(f);plane,cid,fbprop,outprop,old=map(int,take('FENCE_PROP',e))
            if min(plane,cid,fbprop,outprop,old)<=0 or fbprop==outprop:return False
            exact('READBACK',e,str(s),str(plane),str(old),str(old));exact('FRAME_READY',str(s),str(f),str(w),str(h)); seen={old}
            for j in (1,2):
                sample=s+j;token=sample+1;buffer(f+j)
                fb,=map(int,take('FENCE_REQUEST',e,str(sample),str(token)))
                if fb<=0 or fb in seen:return False
                seen.add(fb);exact('ATOMIC_NONBLOCK',e,str(sample),'0','0')
                fd,=map(int,take('FENCE_FD',e,str(sample)))
                if fd<0:return False
                n,=map(int,take('FENCE_SIGNALED',e,str(sample),'1'))
                if n<=0:return False
                seq,sec,usec=map(int,take('FLIP_COMPLETE',e,str(sample),str(token),str(cid)))
                if not (0<=seq<=0xffffffff and 0<=sec<=0xffffffff and 0<=usec<1000000):return False
                exact('FENCE_CLOSED',e,str(sample),str(fd));exact('READBACK',e,str(sample),str(plane),str(fb),str(fb));exact('FRAME_READY',str(sample),str(f+j),str(w),str(h))
            exact('EPOCH_RETIRED',e)
        return pos==len(rows) and shapes[0]!=shapes[1] and len(set(pitches))>=2
    except (ValueError,IndexError):return False
