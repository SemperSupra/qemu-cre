import unittest
from capture_report import observations
from test_boundary import fixture


def receipts():
    return fixture().replace('DIGEST_OK\n','DIGEST_OK\nLOGGER_READY\n')+'LOGGER_ALIVE\nCAPTURE_COMPLETE\n'


def rows(pid):
    return (f'date time {pid} {pid} E testegl: GoldfishMapper:102 GoldfishAddressSpaceHostMemoryAllocator failed to open\n'
            f'date time {pid} {pid} F libc : Fatal signal 6 (SIGABRT), pid {pid} (testegl)\n')


class Capture(unittest.TestCase):
    def get(self, log=None, errors=None, serial='', gpu='', lane='ahb'):
        return observations(receipts() if log is None else log, rows(1)+rows(2) if errors is None else errors, serial,gpu,lane)

    def test_exact(self):
        r=self.get()
        self.assertEqual([x['attribution'] for x in r['attempts']],['mapper-abort-observed']*2)

    def test_channel_loss_and_process_identity(self):
        for errors in (rows(3),rows(1).replace('testegl','other'),rows(1).replace('pid 1','pid 2'),
                       '\n'.join(reversed(rows(1).splitlines())), rows(1)*2, rows(1).splitlines()[0]):
            self.assertEqual(self.get(errors=errors)['attempts'][0]['attribution'],'unknown')
        self.assertEqual(self.get(errors=rows(1))['attempts'][1]['attribution'],'unknown')

    def test_lifecycle_and_pid_reuse(self):
        for log in (receipts().replace('LOGGER_READY\n',''),receipts().replace('CAPTURE_COMPLETE\n',''),
                    receipts().replace('LOGGER_ALIVE\n',''),receipts().replace('STEP 2 ','STEP 1 ')):
            with self.assertRaises(ValueError):
                self.get(log=log)

    def test_independent_channels(self):
        log=receipts().replace('allocate-enter','rgb-ok').replace('134','0')
        r=self.get(log=log,errors='',lane='pbuffer',
                   serial="init: Service 'surfaceflinger' (pid 19) received signal 9",
                   gpu='virtio_gpu_cmd_ctx_create ctx 0x1, name testegl\nvirtio_gpu_cmd_ctx_destroy ctx 0x1')
        self.assertEqual([x['attribution'] for x in r['attempts']],['readback-observed']*2)
        self.assertEqual(r['services'][0]['signal'],9)
        self.assertEqual(r['contexts'][0]['state'],'paired')
        r=self.get(gpu='virtio_gpu_cmd_ctx_create ctx 0x1, name testegl\nvirtio_gpu_cmd_ctx_create ctx 0x1, name other')
        self.assertEqual(r['contexts'][0]['state'],'ambiguous-reuse')
        r=self.get(gpu='virtio_gpu_cmd_ctx_create ctx 0x1, name testegl')
        self.assertEqual(r['contexts'][0]['state'],'missing-destroy')
