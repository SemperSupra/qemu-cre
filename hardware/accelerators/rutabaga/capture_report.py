"""Read-only receipt correlation for a single fresh stock SDK fixture boot.

Separate guest probe markers, logcat, init and host context records.
No cross-boot join, cross-clock ordering or inference of an internal syscall.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path
from boundary_report import analyze


def observations(attempts, errors, serial, gpu, lane):
    if (attempts.count('LOGGER_READY\n') != 1
            or attempts.count('LOGGER_ALIVE\n') != 1
            or attempts.count('CAPTURE_COMPLETE\n') != 1
            or not attempts.index('LOGGER_READY\n') < attempts.index('ATTEMPT 0\n')
            or not attempts.index('ATTEMPT 1\n') < attempts.index('LOGGER_ALIVE\n')
            < attempts.index('CAPTURE_COMPLETE\n')):
        raise ValueError('incomplete observer lifecycle')
    results = analyze(attempts, lane)
    errors_rows = errors.splitlines()
    for attempt in results:
        pid = re.escape(attempt['pid'])
        mapper = []
        fatal = []
        for i, row in enumerate(errors_rows, 1):
            if re.search(r'^\S+\s+\S+\s+'+pid+r'\s+\d+ E testegl\s*: GoldfishMapper:.*GoldfishAddressSpaceHostMemoryAllocator failed to open', row):
                mapper.append(i)
            if re.search(r'^\S+\s+\S+\s+'+pid+r'\s+\d+ F libc\s*: Fatal signal 6 .*pid '+pid+r' \(testegl\)', row):
                fatal.append(i)
        attempt.pop('mapper', None)
        attempt['mapper_lines'] = mapper
        attempt['fatal_lines'] = fatal
        attempt['attribution'] = 'unknown'
        if (attempt['state'] == 'abort inside allocation interval'
                and len(mapper) == len(fatal) == 1 and mapper[0] < fatal[0]):
            attempt['attribution'] = 'mapper-abort-observed'
        elif attempt['state'] == 'readback' and not mapper and not fatal:
            attempt['attribution'] = 'readback-observed'
    service_exits = []
    for i, row in enumerate(serial.splitlines(),1):
        m = re.search(r"init: Service '(vendor.hwcomposer-3|surfaceflinger)' \(pid (\d+)\) received signal (\d+)",row)
        if m:
            service_exits.append(dict(line=i,service=m[1],pid=int(m[2]),signal=int(m[3])))
    ctx_pending = {}
    ctx_records = []
    for i,row in enumerate(gpu.splitlines(),1):
        create = re.search(r'^virtio_gpu_cmd_ctx_create ctx (\w+), name (\S+)',row)
        destroy = re.search(r'^virtio_gpu_cmd_ctx_destroy ctx (\w+)',row)
        if create:
            prev = ctx_pending.pop(create[1], None)
            if prev is not None and prev['name']=='testegl':
                ctx_records.append(dict(prev,state='ambiguous-reuse'))
            ctx_pending[create[1]] = dict(context=create[1],name=create[2],create=i)
        elif destroy:
            prev = ctx_pending.pop(destroy[1], None)
            if prev is not None and prev['name']=='testegl':
                ctx_records.append(dict(prev,destroy=i,state='paired'))
    ctx_records.extend(dict(p,state='missing-destroy') for p in ctx_pending.values() if p['name']=='testegl')
    return dict(lane=lane,attempts=results,services=service_exits,contexts=ctx_records)


def report(folder,lane):
    names=('attempts.log','errors.log','serial','gpu')
    raw={n:(folder/n).read_bytes() for n in names}
    result=observations(*(raw[n].decode('utf-8',errors='replace') for n in names),lane)
    result['sha256']={n:hashlib.sha256(raw[n]).hexdigest() for n in names}
    return result


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('folder',type=Path)
    cli.add_argument('lane',choices=['pbuffer','ahb'])
    args=cli.parse_args()
    print(json.dumps(report(args.folder,args.lane),indent=2,sort_keys=True))
