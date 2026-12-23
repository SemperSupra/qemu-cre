"""Independent confirmatory allocation plan; reuse frozen pilot workload and capture."""
import argparse,json,random
from pathlib import Path
from hos_doe_host import capture,require

def plan(block):
    if block not in range(1,21):raise ValueError('confirm block')
    orders=['plain']*10+['rutabaga']*10;random.Random(2026122317).shuffle(orders)
    first=orders[block-1];rng=random.Random(2026122400+block)
    return [first,'rutabaga' if first=='plain' else 'plain'],''.join(str(rng.randrange(2)) for _ in range(3))
def main():
    p=argparse.ArgumentParser();p.add_argument('block',type=int);a=p.parse_args();root=Path('out/pilot');root.mkdir();backends,order=plan(a.block)
    (root/'plan.json').write_text(json.dumps(dict(block=a.block,backends=backends,order=order),indent=2));fail=[]
    for backend in backends:
        try:capture(backend,order,root)
        except Exception as e:fail.append([backend,str(e)]);print(backend,'FAIL',repr(e),flush=True)
    (root/'failures.json').write_text(json.dumps(fail));require(not fail,'incomplete confirmation block')
if __name__=='__main__':main()
