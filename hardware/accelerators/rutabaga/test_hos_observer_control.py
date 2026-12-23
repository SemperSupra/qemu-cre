import io,json,socket,subprocess,sys,tempfile,threading,time,unittest
from pathlib import Path
from hos_observer_control import observe
class Test(unittest.TestCase):
 def run_case(self,mode,timeout=False):
  a,b=socket.socketpair();p=subprocess.Popen([sys.executable,'-c','import time;time.sleep('+('20' if timeout else '.12')+')'])
  def peer():
   try:
    time.sleep(.02);b.sendall(b'{"event":"SHUTDOWN"}\n')
    f=b.makefile('rb')
    while raw:=f.readline():
     req=json.loads(raw);b.sendall((json.dumps({'return':{'status':'running'},'id':req['id']})+'\n').encode())
   except OSError:pass
   finally:b.close()
  th=threading.Thread(target=peer,daemon=True);th.start()
  try:
   with tempfile.TemporaryDirectory() as t:
    path=Path(t)/'receipt.json';r=observe(p,a,path,wait_s=.15 if timeout else 1,cleanup_s=.1,mode=mode)
    self.assertEqual(r,json.loads(path.read_text()));return r
  finally:
   a.close()
   if p.poll() is None:p.kill();p.wait()
   th.join(.5)
 def test_modes(self):
  for mode in ('passive','drain','query'):
   r=self.run_case(mode);self.assertTrue(r['natural_exit_pass']);self.assertEqual(r['observer_mode'],mode);self.assertEqual(r['shutdown_events'],1)
   self.assertEqual(sum(e['kind']=='qmp_request' for e in r['events']),int(mode=='query'))
   events=r['events'];shutdown=next(i for i,e in enumerate(events) if e['kind']=='qmp_row' and e['row'].get('event')=='SHUTDOWN');natural=next(i for i,e in enumerate(events) if e['kind']=='natural_exit')
   self.assertEqual(shutdown>natural,mode=='passive')
 def test_timeout(self):
  for mode in ('passive','drain','query'):
   r=self.run_case(mode,True);self.assertFalse(r['natural_exit_pass']);self.assertTrue(any(e['kind']=='natural_exit_timeout' for e in r['events']))
 def test_serial_witness(self):
  a,b=socket.socketpair();c,d=socket.socketpair()
  p=subprocess.Popen([sys.executable,'-c','import time;time.sleep(.12)'])
  try:
   d.sendall(b'POWER_OFF_ENTER\n');log=io.BytesIO()
   with tempfile.TemporaryDirectory() as t:
    r=observe(p,a,Path(t)/'receipt.json',wait_s=1,mode='passive',serial=c,serial_log=log)
    self.assertTrue(r['natural_exit_pass']);self.assertEqual(log.getvalue(),b'POWER_OFF_ENTER\n')
    self.assertTrue(any(x['kind']=='thread_census' for x in r['events']))
  finally:
   for sock in (a,b,c,d):sock.close()
   if p.poll() is None:p.kill();p.wait()
 def test_bad_mode(self):
  with self.assertRaises(ValueError):observe(None,None,None,mode='bad')
if __name__=='__main__':unittest.main()
