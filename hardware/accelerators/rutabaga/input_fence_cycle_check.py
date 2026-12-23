"""Producer receipt oracle for ordinary input fence rejection and signaled-fence recovery."""
TAGS=('MODE','EPOCH_BEGIN','BUFFER','FENCE_PROP','READBACK','FRAME_READY','FENCE_REQUEST','ATOMIC_NONBLOCK','FENCE_FD','FENCE_SIGNALED','FLIP_COMPLETE','FENCE_RETAINED','FENCE_CLOSED','INPUT_CLOSED','INPUT_VALID','NON_SYNC_FD','CLOSED_SYNC_FD','INVALID_INPUT','REJECTED','NO_EVENT','EPOCH_RETIRED','SCANOUT_END')
def events(serial,profile):
    if profile not in ('plain','rutabaga'):raise ValueError('profile')
    rows=[row.split() for row in serial.splitlines() if row.split() and row.split()[0] in TAGS]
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
            e=str(epoch);f=epoch*4;s=epoch*5;w,h=map(int,take('MODE',e));shapes.append((w,h))
            if not (64<=w<=1920 and 64<=h<=1080):return False
            exact('EPOCH_BEGIN',e)
            def buffer(p):
                pitch,size=map(int,take('BUFFER',str(p),str(w),str(h)));pitches.append(pitch)
                if pitch<w*4 or size<pitch*h:raise ValueError('pitch')
            def frame(sample,pattern,fb):
                exact('READBACK',e,str(sample),str(plane),str(fb),str(fb));exact('FRAME_READY',str(sample),str(pattern),str(w),str(h))
            def success(sample,fb,inputfd,keep):
                n=str(sample);token=str(sample+1)
                exact('FENCE_REQUEST',e,n,token,str(fb),str(inputfd));exact('ATOMIC_NONBLOCK',e,n,'0','0')
                if inputfd>=0:exact('INPUT_CLOSED',e,n,str(inputfd))
                fd,=map(int,take('FENCE_FD',e,n))
                if fd<0 or fd==inputfd:raise ValueError('output fd')
                count,=map(int,take('FENCE_SIGNALED',e,n,'1'))
                if count<=0:raise ValueError('count')
                seq,sec,usec=map(int,take('FLIP_COMPLETE',e,n,token,str(cid)))
                if not (0<=seq<=0xffffffff and 0<=sec<=0xffffffff and 0<=usec<1000000):raise ValueError('event')
                exact('FENCE_RETAINED' if keep else 'FENCE_CLOSED',e,n,str(fd))
                return fd
            buffer(f);plane,cid,fbprop,inprop,outprop,old=map(int,take('FENCE_PROP',e))
            if min(plane,cid,fbprop,inprop,outprop,old)<=0 or len({fbprop,inprop,outprop})!=3:return False
            frame(s,f,old)
            buffer(f+1)
            seedfb,inputfd=map(int,take('FENCE_REQUEST',e,str(s+1),str(s+2)));pos-=1
            if seedfb<=0 or seedfb==old or inputfd!=-1:return False
            seed=success(s+1,seedfb,-1,True);frame(s+1,f+1,seedfb)
            buffer(f+2)
            candidate=None
            for sample,tag,kind,fixture_errno in ((s+2,'NON_SYNC_FD','NON_SYNC',25),(s+3,'CLOSED_SYNC_FD','CLOSED_SYNC',9)):
                bad,err=map(int,take(tag,e,str(sample)))
                if bad<0 or bad==seed or err!=fixture_errno:return False
                fb,token=map(int,take('INVALID_INPUT',e,str(sample),kind,str(bad)))
                if fb<=0 or fb in (old,seedfb) or token!=sample+1 or (candidate is not None and fb!=candidate):return False
                candidate=fb
                exact('REJECTED',e,str(sample),'-1','22','-1');exact('NO_EVENT',e,str(sample),'0');frame(sample,f+1,seedfb)
            count,=map(int,take('INPUT_VALID',e,str(s+4),str(seed),'1'))
            if count<=0:return False
            success(s+4,candidate,seed,False);frame(s+4,f+2,candidate);exact('EPOCH_RETIRED',e)
        exact('SCANOUT_END','retired','0')
        return pos==len(rows) and shapes[0]!=shapes[1] and len(set(pitches))>=2
    except (ValueError,IndexError):return False
