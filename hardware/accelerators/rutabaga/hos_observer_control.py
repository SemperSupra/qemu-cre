"""Public generic QEMU lifecycle observation. No QMP quit or guest actuation."""
import json,select,subprocess,time
from pathlib import Path

def observe(proc,sock,out,wait_s=15,cleanup_s=5,mode="query",serial=None,serial_log=None):
    if mode not in ("passive","drain","query"):raise ValueError("observer mode")
    if not 0<wait_s<=15 or not 0<cleanup_s<=5:raise ValueError('deadline')
    start=time.monotonic_ns();deadline=start+int(wait_s*1e9);events=[];buf=b'';connected=True
    def add(kind,**data):
        events.append(dict(kind=kind,ns=time.monotonic_ns()-start,**data))
    tail_size=0
    if serial is not None:serial.setblocking(False)
    def drain_serial():
        nonlocal tail_size
        if serial is None:return
        for _ in range(8):
            try:data=serial.recv(4096)
            except BlockingIOError:break
            except OSError as e:add('serial_error',error=type(e).__name__);break
            if not data:break
            tail_size+=len(data)
            if tail_size>262144:add('serial_limit');break
            serial_log.write(data);serial_log.flush()
            add('serial_chunk',bytes=len(data))
    def census():
        try:
            status=Path(f'/proc/{proc.pid}/status').read_text()
            fields={v.split(':',1)[0]:v.split(':',1)[1].strip() for v in status.splitlines() if v.startswith(('State:','Threads:'))}
            add('proc_census',fields=fields)
            threads=[]
            for task in sorted(Path(f'/proc/{proc.pid}/task').iterdir(),key=lambda x:int(x.name))[:256]:
                try:
                    state=next(x for x in (task/'status').read_text().splitlines() if x.startswith('State:'))
                    threads.append(dict(tid=int(task.name),state=state.split(':',1)[1].strip(),wchan=(task/'wchan').read_text().strip()))
                except (OSError,StopIteration) as e:threads.append(dict(tid=int(task.name),error=type(e).__name__))
            add('thread_census',threads=threads)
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
        drain_serial()
        code=proc.poll()
        if code is not None:
            drain_serial()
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
        drain_serial()
        add('natural_exit_timeout',polled_returncode=proc.poll());census()
        send_status('retirement-after-timeout')
        # After the gate is frozen failed, allow a bounded diagnostic read only.
        end=time.monotonic()+.5
        while time.monotonic()<end and connected:
            drain_serial()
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
