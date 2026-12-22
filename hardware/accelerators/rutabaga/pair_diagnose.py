"""Compare reported build identities in two stock SDK fixture archives.

A match describes listed bytes only, not host identity or causal equivalence.
The comparison neither executes binaries nor trusts a missing field as a match.
"""
import argparse
import hashlib
import io
import json
import re
import zipfile
from pathlib import Path


def inventory(path, expected):
    raw=Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=expected.removeprefix('sha256:'):
        raise ValueError('archive digest mismatch')
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        def entry(name):
            matches=[i for i in z.infolist() if i.filename==name]
            if len(matches)!=1 or matches[0].file_size>8*1024*1024:
                raise ValueError('missing, duplicate, or oversized '+name)
            return z.read(matches[0])
        def collect(raw, classify, required):
            fields={}
            for line in raw.decode('utf-8',errors='replace').splitlines():
                m=re.fullmatch(r'([a-f0-9]{64})\s+(.+)',line)
                if not m:
                    continue
                name=classify(m[2])
                if name is None:
                    continue
                if name in fields:
                    raise ValueError('duplicate '+name)
                fields[name]=m[1]
            if set(fields)!=set(required):
                raise ValueError('incomplete identity set')
            return fields
        guest_names=('kernel','ramdisk.img','system.img','probe')
        guest=collect(entry('log'),lambda n: n.split('/')[-1] if n.split('/')[-1] in guest_names else None,guest_names)
        runtime_names=('runtime/qemu-system-aarch64','runtime/libgfxstream_backend.so.0',
                       'runtime/librutabaga_gfx_ffi.so.0','vulkan/libvulkan_lvp.so',
                       'vulkan/lvp_icd.json','runtime/COPYING','vulkan/copyright')
        runtime=collect(entry('runtime.sha256'),lambda n:n if n in runtime_names else None,runtime_names)
        return dict(guest,**runtime)


def compare(first,second):
    if not first or first.keys()!=second.keys():
        raise ValueError('incomparable identity fields')
    equal=sorted(k for k in first if first[k]==second[k])
    different={k:[first[k],second[k]] for k in sorted(first) if k not in equal}
    return dict(observed_identity='different' if different else 'match-listed-bytes',
                equal=equal,different=different)


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('first')
    cli.add_argument('first_digest')
    cli.add_argument('second')
    cli.add_argument('second_digest')
    args=cli.parse_args()
    print(json.dumps(compare(inventory(args.first,args.first_digest),
                             inventory(args.second,args.second_digest)),indent=2,sort_keys=True))
