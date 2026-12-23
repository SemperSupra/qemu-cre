"""One Android boot per archive. Line references are 1-based LF records."""
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path


def correlate(errors, serial):
    pending = {}
    events = []
    for line, row in enumerate(errors, 1):
        m = re.search(r'^\S+\s+\S+\s+(\d+)\s+\d+ E (crepixels|android\.hardware\.graphics\.composer3-service\.ranchu): GoldfishMapper:.*GoldfishAddressSpaceHostMemoryAllocator failed to open', row)
        if m:
            pending[m[1]] = (m[2], line)
        fatal = re.search(r'^\S+\s+\S+\s+(\d+)\s+\d+ F libc\s*: Fatal signal (\d+) .*pid (\d+) \(([^)]+)\)', row)
        if not fatal or fatal[1] not in pending:
            continue
        pid = fatal[1]
        tag, start = pending.pop(pid)
        probe = tag == 'crepixels'
        if fatal[2] != '6' or fatal[3] != pid or (probe and fatal[4] != tag):
            continue
        exits = [] if probe else [
            i for i, s in enumerate(serial, 1)
            if f"Service 'vendor.hwcomposer-3' (pid {pid}) received signal 6" in s]
        if not probe and len(exits) != 1:
            continue
        events.append(dict(role='probe' if probe else 'composer', pid=int(pid),
                           errors=[start, line], pl011=exits))
    return events


def diagnose(path, digest):
    data = Path(path).read_bytes()
    if 'sha256:' + hashlib.sha256(data).hexdigest() != digest:
        raise ValueError('archive digest mismatch')
    import io
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        def rows(name):
            if z.namelist().count(name) != 1:
                raise ValueError('missing or duplicate ' + name)
            return [s.strip() for s in z.read(name).decode(errors='replace').split('\n')]
        def hits(lines, pattern):
            return [i for i, s in enumerate(lines, 1) if re.fullmatch(pattern, s)]
        result = dict(digest=digest)
        if z.namelist() == ['log'] or 'android' in z.namelist():
            log = rows('log')
            result.update(rgb=hits(log, 'RGB_READBACK_OK'),
                          caps=hits(log, 'CAP dmabuf=0 nativebuffer=1 image=1'),
                          lifetime=hits(log, 'AHB_IMPORT_PIXELS_RELEASE_OK'))
            return result
        events = correlate(rows('errors'), rows('pl011'))
        shell = rows('transcript')
        gpu = rows('gpu')
        codes = [s for s in shell if re.fullmatch('(FIRST|SECOND)_RC=-?[0-9]+', s)]
        contexts = {name: hits(gpu, r'virtio_gpu_cmd_ctx_create ctx \w+, name ' + name)
                    for name in ('crepixels', 'crepbuf')}
        result.update(events=events, codes=codes, gpu=contexts,
                      egl=hits(shell, 'EGL 1.4 Android'), rgb=hits(shell, 'RGB_READBACK_OK'),
                      missing_device=hits(shell, r'ls: /dev/goldfish\*: No such file or directory'))
        probes = [e for e in events if e['role'] == 'probe']
        result['foreground'] = 'inconclusive'
        if (codes == ['FIRST_RC=134', 'SECOND_RC=134'] and len(probes) == 2
                and len({e['pid'] for e in probes}) == 2 and contexts['crepixels']
                and not contexts['crepbuf'] and not result['rgb']):
            result['foreground'] = 'mapper-open-abort'
        if (codes == ['FIRST_RC=0', 'SECOND_RC=0'] and not probes
                and contexts['crepbuf'] and not contexts['crepixels'] and len(result['rgb']) == 4):
            result['foreground'] = 'pbuffer-readback'
        return result


if __name__ == '__main__':
    print(json.dumps(diagnose(*sys.argv[1:]), indent=2))
