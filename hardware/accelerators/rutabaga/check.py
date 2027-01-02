from pathlib import Path
import re
def need(test):
    if not test: raise ValueError("paired GPU evidence mismatch")
def check(a,b):
    for text,positive in [(a,False),(b,True)]:
        need("reboot: Power down" in text)
        need("CAP_COUNT "+("2" if positive else "0") in text)
        for k in ("8","9"):
            rows=re.findall("^CTX "+k+r" rc (-?\d+) errno (\d+)$",text,re.M)
            need(len(rows)==1 and (rows==[('0','0')] if positive else rows[0][0]=='-1'))
            if positive:
                need(re.search("^GUEST_CAP "+k+r" rc 0 errno 0 data (?!0{32})[0-9a-f]{32}$",text,re.M))
                need(re.search("^BUFFER "+k+r" rc 0 errno 0 bo [1-9]\d* resource [1-9]\d*$",text,re.M))
            else:need("BUFFER " not in text)
a,b=(Path('out/'+x+'.serial').read_text() for x in ('plain','android'))
check(a,b)
for x,y in [(b,a),(b,b),(a,a)]+[(a,b.replace(tag,'missing')) for tag in ('CTX 8','CTX 9','BUFFER 8','BUFFER 9','GUEST_CAP 8','GUEST_CAP 9','Power down')]:
    try:check(x,y)
    except ValueError:continue
    raise RuntimeError("accepted mutation")
print('POSITIVE_AND_NEGATIVE_OK')
