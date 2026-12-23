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
# Start a bounded, ordinary shell-owned logcat reader before either probe.
send(b"stty -echo; chmod 700 testegl; logcat -b main -b system -b crash -v threadtime -T 1 '*:E' >cre-m4m-errors 2>&1 & observer=$!; sleep 1; kill -0 \"$observer\" && printf '\\nLOGGER_READY\\n'")
if b'\nLOGGER_READY\n' not in take(8):
    raise SystemExit('error observer unavailable')
print('LOGGER_READY',flush=True)
for i in range(2):
    print("ATTEMPT",i,flush=True)
    send(b'./testegl'+(b' ahb' if os.environ['lane']=='ahb' else b'')+b'; echo STATUS=$?')
    buf=b''
    for j in range(60):
        buf+=take(2)
        if any(x.startswith(b'STATUS=') and x[7:].isdigit() for x in buf.split(b'\n')[:-1]):break
    else:
        Path('out/incomplete-attempt.bin').write_bytes(buf)
        raise SystemExit('missing status')
    for x in buf.splitlines():
        if x.startswith((b'STEP ',b'EGL ',b'STATUS=',b'failed line')):print(x.decode(errors='replace'),flush=True)
# Close only the shell-owned observer. Collect the bounded filtered records.
send(b"sleep 2; kill -0 \"$observer\" && printf '\\nLOGGER_ALIVE\\n'; kill \"$observer\"; wait \"$observer\"; printf '\\nCAPTURE_BEGIN\\n'; grep -E 'GoldfishMapper:|Fatal signal' cre-m4m-errors; printf '\\nCAPTURE_END\\n'; stty echo")
buf=b''
for j in range(12):
    buf+=take(2)
    if b'\nCAPTURE_END\n' in buf:break
Path('out/capture-response.bin').write_bytes(buf)
if b'\nLOGGER_ALIVE\n' not in buf or buf.count(b'\nCAPTURE_BEGIN\n')!=1 or buf.count(b'\nCAPTURE_END\n')!=1:
    raise SystemExit('incomplete observer receipt')
records=buf.split(b'\nCAPTURE_BEGIN\n')[1].split(b'\nCAPTURE_END\n')[0]
Path('out/errors.log').write_bytes(records+b'\n')
print('LOGGER_ALIVE',flush=True)
print('CAPTURE_COMPLETE',flush=True)
