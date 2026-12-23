import unittest
from boundary_report import analyze


def fixture():
    log='DIGEST_OK\n'
    for i in range(2):
        log+=f'ATTEMPT {i}\n'
        for j,p in enumerate(['/dev/goldfish_address_space','/dev/dri/renderD128','egl-enter','rgb-ok','allocate-enter']):
            log+=f'STEP {i+1} {j} {p} 0\n'
        log+='STATUS=134\n'
    return log


class TestBoundary(unittest.TestCase):
    def test_abort(self):
        for result in analyze(fixture(),'ahb'):
            self.assertEqual(result['state'],'abort inside allocation interval')
            self.assertFalse(result['mapper'])

    def test_missing(self):
        log=fixture()
        self.assertEqual(analyze(log.replace('allocate-enter','lost'),'ahb')[0]['state'],'unknown')
        for x in ['STEP 2','DIGEST_OK','STATUS=134','ATTEMPT 1']:
            with self.assertRaises(ValueError):
                analyze(log.replace(x,'lost'),'ahb')

    def test_control(self):
        log=fixture().replace('allocate-enter','rgb-ok').replace('134','0')
        self.assertEqual(analyze(log,'pbuffer')[1]['state'],'readback')
        self.assertEqual(analyze(log,'ahb')[1]['state'],'unknown')
