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
send(b'chmod 700 testegl; ./testegl; echo STATUS=$?')
s=b''
for i in range(60):
    s+=take(2)
    if b'\nSTATUS=0\n' in s:break
for row in s.splitlines():
    if row.startswith((b'EGL ',b'renderer ',b'RGB_',b'pixels ',b'STATUS=',b'CAP ',b'failed line')):print(row.decode(errors='replace'))
if s.count(b'RGB_READBACK_OK')!=2 or b'\nSTATUS=0\n' not in s:raise SystemExit('readback unavailable')
