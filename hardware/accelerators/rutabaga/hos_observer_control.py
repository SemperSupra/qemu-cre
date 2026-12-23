"""Public generic QEMU lifecycle observation. No QMP quit or guest actuation."""
import json,select,subprocess,time
from pathlib import Path

def observe(proc,sock,out,wait_s=15,cleanup_s=5,mode="query"):
    if mode not in ("passive","drain","query"):raise ValueError("observer mode")
    if not 0<wait_s<=15 or not 0<cleanup_s<=5:raise ValueError('deadline')
    start=time.monotonic_ns();deadline=start+int(wait_s*1e9);events=[];buf=b'';connected=True
    def add(kind,**data):
        events.append(dict(kind=kind,ns=time.monotonic_ns()-start,**data))
    def census():
        try:
            status=Path(f'/proc/{proc.pid}/status').read_text()
            fields={v.split(':',1)[0]:v.split(':',1)[1].strip() for v in status.splitlines() if v.startswith(('State:','Threads:'))}
            add('proc_census',fields=fields)
        except OSError as e:add('proc_census_unavailable',error=type(e).__name__)
    def send_status(tag):
        nonlocal connected
        if not connected:return
        try:
            req={'execute':'query-status','id':tag};sock.sendall((json.dumps(req)+'\n').encode());add('qmp_request',request=req)
        except OSError as e:connected=False;add('qmp_send_error',error=type(e).__name__)
    def receive(seconds):
        nonlocal buf,connected
        if not connected:
            time.sleep(seconds);return
        readable,_,_=select.select([sock],[],[],seconds)
        if not readable:return
        try:data=sock.recv(65536)
        except BlockingIOError:return
        except OSError as e:connected=False;add('qmp_receive_error',error=type(e).__name__);return
        if not data:
            connected=False;add('qmp_eof');return
        buf+=data
        if len(buf)>131072:connected=False;add('qmp_buffer_limit');return
        while b'\n' in buf:
            row,buf=buf.split(b'\n',1)
            try:add('qmp_row',row=json.loads(row))
            except (ValueError,UnicodeError):add('qmp_invalid_row');connected=False;return
    sock.setblocking(False)
    add('guest_retired_marker_observed',pid=proc.pid,deadline_ns=int(wait_s*1e9),observer_mode=mode);census()
    if mode=='query':send_status('retirement-before')
    while time.monotonic_ns()<deadline:
        code=proc.poll()
        if code is not None:
            add('natural_exit',returncode=code)
            # Drain available shutdown/EOF receipts only; do not extend the exit gate.
            for _ in range(8):
                if not connected or not select.select([sock],[],[],0)[0]:break
                receive(0)
            break
        remaining=min(.05,max(0,(deadline-time.monotonic_ns())/1e9))
        if mode=='passive':time.sleep(remaining)
        else:receive(remaining)
    else:
        add('natural_exit_timeout',polled_returncode=proc.poll());census()
        send_status('retirement-after-timeout')
        # After the gate is frozen failed, allow a bounded diagnostic read only.
        end=time.monotonic()+.5
        while time.monotonic()<end and connected:
            receive(min(.05,max(0,end-time.monotonic())))
        if proc.poll() is None:
            try:proc.terminate();add('terminate_requested')
            except ProcessLookupError:add('terminate_race')
        try:code=proc.wait(timeout=cleanup_s);add('cleanup_exit',returncode=code)
        except subprocess.TimeoutExpired:
            add('terminate_timeout')
            try:proc.kill();add('kill_requested')
            except ProcessLookupError:add('kill_race')
            try:code=proc.wait(timeout=cleanup_s);add('cleanup_exit',returncode=code)
            except subprocess.TimeoutExpired:code=None;add('cleanup_unconfirmed')
    natural=[x for x in events if x['kind']=='natural_exit']
    result={'natural_exit_pass':len(natural)==1 and natural[0]['returncode']==0 and natural[0]['ns']<=int(wait_s*1e9),
            'observer_mode':mode,'shutdown_events':sum(x['kind']=='qmp_row' and x['row'].get('event')=='SHUTDOWN' for x in events),
            'events':events,'scope':'host process lifecycle diagnostic; no timing, reliability or hardware inference'}
    Path(out).write_text(json.dumps(result,indent=2)+'\n')
    return result
