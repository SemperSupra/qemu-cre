"""Bounded host receipt gate: no guest ACK, physical GPU fence or DMA actuation here."""
import hashlib,json
def need(c,msg):
    if not c:raise ValueError(msg)
def digest(x):
    return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':')).encode()).hexdigest()
class Gate:
    def __init__(self,trace=False):
        self.trace=trace;self.live={};self.last={};self.ops=[];self.details=[];self.trace_rows=[];self.negatives=[]
    def record(self,kind,g,j,detail):
        self.ops.append([kind,g,j]);self.details.append([kind,g,j,*detail])
        if self.trace:self.trace_rows.append(digest([self.live,self.last,self.ops,self.details]))
    def snapshot(self):return digest([self.live,self.last,self.ops,self.details,self.trace_rows])
    def create(self,g,j,h,f,pitch,size,w,hgt):
        need(type(g) is int and 0<=g<6 and type(j) is int and 0<=j<5,'slot/range')
        need(j not in self.live and g==self.last.get(j,-1)+1,'generation')
        need(h>0 and f>0 and not any(h==x[1] or f==x[2] for x in self.live.values()),'handle/fb identity')
        need((w,hgt) in ((1280,800),(1920,1080)) and pitch>=w*4 and pitch*hgt<=size<=64*1024*1024,'buffer span')
        self.live[j]=[g,h,f,False,w,hgt,pitch,size];self.last[j]=g;self.record('create',g,j,[h,f,pitch,size,w,hgt])
    def accept_frame(self,g,j,h,f,w,hgt):
        need(j in self.live,'inactive slot')
        b=self.live[j]
        need(g==b[0],'stale generation')
        need([h,f]==b[1:3],'handle/fb mismatch')
        need(not b[3],'duplicate frame')
        need([w,hgt]==b[4:6] and 0<b[6]*hgt<=b[7],'frame range')
        b[3]=True;self.record('frame',g,j,[h,f,w,hgt])
    def stale_control(self,g,j,h,f,w,hgt):
        before=self.snapshot()
        try:self.accept_frame(g-1,j,h,f,w,hgt)
        except ValueError as e:
            need(str(e)=='stale generation','wrong denial reason')
            after=self.snapshot();need(before==after,'denial changed state')
            self.negatives.append({'generation':g-1,'current':g,'slot':j,'reason':str(e),'before':before,'after':after,'ack_sent':False})
            return
        raise ValueError('stale accepted')
    def retire(self,g,j,h,f,rc):
        need(j in self.live,'inactive slot')
        b=self.live[j];need(g==b[0],'stale generation')
        need([h,f]==b[1:3] and b[3] and rc==0,'retire witness')
        del self.live[j];self.record('retire',g,j,[h,f,rc])
    def result(self):
        need(not self.live and self.last=={j:5 for j in range(5)} and len(self.ops)==90,'incomplete lifecycle')
        need(len(self.negatives)==1,'stale control cardinality')
        need(len(self.trace_rows)==(90 if self.trace else 0),'trace cardinality')
        return dict(logical_ops=self.ops,details=self.details,trace_rows=self.trace_rows,negative=self.negatives,live_slots=0)
