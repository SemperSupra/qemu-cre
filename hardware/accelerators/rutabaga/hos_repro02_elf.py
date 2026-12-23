"""Hash ELF sections by exact offset; no runtime executable is retained in receipts."""
import hashlib,json,struct,sys
from pathlib import Path
def report(p):
 b=Path(p).read_bytes()
 if b[:6]!=b'\x7fELF\x02\x01':raise ValueError('expected ELF64 little-endian')
 h=struct.unpack_from('<16sHHIQQQIHHHHHH',b)
 off,sz,num,st=h[6],h[11],h[12],h[13]
 if sz!=64 or not 0<st<num or off+sz*num>len(b):raise ValueError('section table')
 rows=[struct.unpack_from('<IIQQQQIIQQ',b,off+sz*i) for i in range(num)]
 s=rows[st];strings=b[s[4]:s[4]+s[5]]
 result=[]
 for r in rows:
  start,size=r[4],r[5];name=strings[r[0]:].split(b'\0',1)[0].decode()
  if r[1]!=8 and start+size>len(b):raise ValueError('section range')
  result.append(dict(name=name,type=r[1],size=size,sha256=None if r[1]==8 else hashlib.sha256(b[start:start+size]).hexdigest()))
 return dict(size=len(b),sha256=hashlib.sha256(b).hexdigest(),sections=result)
if __name__=='__main__':print(json.dumps(report(sys.argv[1]),sort_keys=True,indent=2))
