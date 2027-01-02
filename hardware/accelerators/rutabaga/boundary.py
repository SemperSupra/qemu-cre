from pathlib import Path
import base64,os,select,time,hashlib
rx=os.open('tty.out',os.O_RDWR)
tx=os.open('tty.in',os.O_RDWR)
def send(line):os.write(tx,line+b'\n')
def take(seconds):
    end=time.monotonic()+seconds
    b=b''
    while time.monotonic()<end:
        if select.select([rx],[],[],1)[0]:b+=os.read(rx,8192)
    return b.replace(b'\r',b'')
for i in range(50):
    send(b'id;getenforce;uname -m')
    b=take(4)
    if b'uid=2000(shell)' in b and b'Enforcing\naarch64' in b:break
else:raise SystemExit('no enforcing Android shell')
print('ARM64_SHELL_ENFORCING',flush=True)
for i in range(35):
    send(b'cd /data/local/tmp && echo READY')
    if b'\nREADY\n' in take(4):break
else:raise SystemExit('data unavailable')
p=Path('probe').read_bytes()
send(b'stty -echo')
take(2)
send(b'cat >test.b64')
take(2)
data=base64.b64encode(p)
for i in range(0,len(data),96):
    send(data[i:i+96])
    time.sleep(.035)
os.write(tx,b'\x04')
take(2)
send(b'stty echo; base64 -d test.b64 >testegl; sha256sum testegl')
if hashlib.sha256(p).hexdigest().encode() not in take(10):raise SystemExit('transfer mismatch')
print('DIGEST_OK',flush=True)
send(b'chmod 700 testegl')
take(2)
for i in range(2):
    print("ATTEMPT",i,flush=True)
    send(b'./testegl'+(b' ahb' if os.environ['lane']=='ahb' else b'')+b'; echo STATUS=$?')
    buf=b''
    for j in range(60):
        buf+=take(2)
        if any(x.startswith(b'STATUS=') and x[7:].isdigit() for x in buf.split(b'\n')[:-1]):break
    else: raise SystemExit('missing status')
    for x in buf.splitlines():
        if x.startswith((b'STEP ',b'EGL ',b'STATUS=',b'failed line')):print(x.decode(errors='replace'),flush=True)
    send(b'logcat -d -t 500 *:E | grep GoldfishMapper | tail -4')
    for x in take(5).splitlines():
        if b'GoldfishMapper:' in x:print(x.decode(errors='replace'))
