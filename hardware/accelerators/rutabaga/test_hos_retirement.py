import json,socket,subprocess,sys,tempfile,threading,time,unittest
from pathlib import Path
from hos_retirement_observer import observe
class Test(unittest.TestCase):
    def run_case(self,code,wait):
        a,b=socket.socketpair();p=subprocess.Popen([sys.executable,'-c',code])
        def peer():
            try:
                f=b.makefile('rb')
                while raw:=f.readline():
                    r=json.loads(raw);b.sendall((json.dumps({'return':{'status':'running'},'id':r['id']})+'\n').encode())
                    if r['id']=='retirement-before':b.sendall(b'{"event":"SHUTDOWN","data":{"guest":true}}\n')
            except OSError:pass
            finally:b.close()
        th=threading.Thread(target=peer,daemon=True);th.start()
        try:
            with tempfile.TemporaryDirectory() as t:
                path=Path(t)/'receipt.json';r=observe(p,a,path,wait_s=wait,cleanup_s=.1)
                self.assertEqual(r,json.loads(path.read_text()));return r
        finally:
            a.close()
            if p.poll() is None:p.kill();p.wait()
            th.join(.5)
    def test_exit(self):
        r=self.run_case('import time;time.sleep(.12)',1);self.assertTrue(r['natural_exit_pass']);self.assertEqual(r['shutdown_events'],1)
    def test_timeout(self):
        r=self.run_case('import time;time.sleep(20)',.15);self.assertFalse(r['natural_exit_pass']);self.assertTrue(any(x['kind']=='natural_exit_timeout' for x in r['events']));self.assertTrue(any(x['kind']=='cleanup_exit' for x in r['events']))
    def test_nonzero(self):self.assertFalse(self.run_case('raise SystemExit(4)',1)['natural_exit_pass'])
    def test_bounds(self):
        with self.assertRaises(ValueError):observe(None,None,None,16)
if __name__=='__main__':unittest.main()
