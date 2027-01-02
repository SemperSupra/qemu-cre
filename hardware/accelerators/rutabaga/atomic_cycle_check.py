"""Ordered atomic plane validation/commit plus independent property readback receipt checks."""
def events(serial,profile):
    if profile not in ('plain','rutabaga'):raise ValueError('profile')
    tags=('MODE','EPOCH_BEGIN','BUFFER','PLANE','READBACK','FRAME_READY','CANDIDATE','ATOMIC','EPOCH_RETIRED')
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
            e=str(epoch);f=epoch*4;w,h=map(int,take('MODE',e));shapes.append((w,h))
            if not (64<=w<=1920 and 64<=h<=1080):return False
            exact('EPOCH_BEGIN',e)
            pitch,size=map(int,take('BUFFER',str(f),str(w),str(h)));pitches.append(pitch)
            if pitch<w*4 or size<pitch*h:return False
            plane,fbprop,widthprop,old,cid=map(int,take('PLANE',e))
            if min(plane,fbprop,widthprop,old,cid)<=0 or fbprop==widthprop:return False
            def rb(phase,fb):exact('READBACK',e,phase,str(plane),str(fb),str(fb))
            def frame(sample,pattern):exact('FRAME_READY',str(sample),str(pattern),str(w),str(h))
            rb('INITIAL',old);frame(f,f)
            pitch,size=map(int,take('BUFFER',str(f+1),str(w),str(h)));pitches.append(pitch)
            if pitch<w*4 or size<pitch*h:return False
            new,=map(int,take('CANDIDATE',e));
            if new<=0 or new==old:return False
            exact('ATOMIC',e,'VALID_TEST','0','0');rb('VALID_TEST',old);frame(f+1,f)
            err,=take('ATOMIC',e,'INVALID_TEST','-1')
            if err not in ('22','28'):return False
            rb('INVALID_TEST',old);frame(f+2,f)
            exact('ATOMIC',e,'COMMIT','0','0');rb('COMMIT',new);frame(f+3,f+1)
            exact('EPOCH_RETIRED',e)
        return pos==len(rows) and shapes[0]!=shapes[1] and len(set(pitches))>=2
    except (ValueError,IndexError):return False
