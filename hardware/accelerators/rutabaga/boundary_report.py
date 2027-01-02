"""Analyze one boundary.sh log. A missing return is censored."""
import json
import re
import sys
from pathlib import Path


def analyze(log, lane):
    if lane not in ('ahb', 'pbuffer'):
        raise ValueError(lane)
    blocks = re.split(r'^ATTEMPT (\d+)$', log, flags=re.M)
    if blocks[1::2] != ['0','1'] or 'DIGEST_OK' not in blocks[0]:
        raise ValueError('incomplete acquisition')
    results = []
    for block in blocks[2::2]:
        rows = re.findall(r'^STEP (\d+) (\d+) (\S+) (-?\d+)$',block,re.M)
        codes = re.findall(r'^STATUS=(\d+)$',block,re.M)
        if not rows or len(codes)!=1 or len({r[0] for r in rows})!=1:
            raise ValueError('ambiguous attempt')
        pid = rows[0][0]
        times = [int(r[1]) for r in rows]
        if times != sorted(set(times)):
            raise ValueError('clock order')
        phases = [r[2] for r in rows]
        if phases[:3]!=['/dev/goldfish_address_space','/dev/dri/renderD128','egl-enter']:
            raise ValueError('missing preflight')
        state='unknown'
        if lane=='pbuffer' and codes==['0'] and phases[3:]==['rgb-ok']*2:
            state='readback'
        if lane=='ahb' and codes==['134'] and phases[3:]==['rgb-ok','allocate-enter']:
            state='abort inside allocation interval'
        mapper = bool(re.search(r'^\S+\s+\S+\s+'+pid+r'\s+\d+ E testegl\s*: GoldfishMapper:.*failed to open',block,re.M))
        results.append(dict(pid=pid,steps=rows,status=codes[0],state=state,mapper=mapper))
    if results[0]['pid']==results[1]['pid']:
        raise ValueError('reused pid')
    return results


if __name__=='__main__':
    print(json.dumps(analyze(Path(sys.argv[1]).read_text(),sys.argv[2]),indent=2))
