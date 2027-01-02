"""Masked-copy factorial: synthetic observation bytes, no actual provider operations."""
import hashlib
import itertools
import json
import random
from pathlib import Path

OBSERVATION=b"synthetic experiment observation, not reconstructible from the source fixture\x00"
SOURCE=b"unrelated synthetic source fixture\n"
STALE=b"stale observation"
PIN=hashlib.sha256(OBSERVATION).hexdigest()

def recover(primary, retained, reference, source):
    # Source availability cannot recreate historical observation identity.
    if reference is None:
        return None
    for candidate in (primary,retained):
        if candidate is not None and hashlib.sha256(candidate).hexdigest()==reference:
            return candidate
    return None

def main():
    rows=[]
    # Predeclared outcome table: for each copy condition, expected result
    # when reference is available; without a reference always refuse.
    with_pin={
        (True,"valid"):True,(True,"stale"):True,(True,"absent"):True,
        (False,"valid"):True,(False,"stale"):False,(False,"absent"):False
    }
    cells=list(itertools.product((False,True),("valid","stale","absent"),(False,True),(False,True)))
    for rep in range(2):
        order=list(cells)
        random.Random(20261221+rep).shuffle(order)
        for primary,retained,reference,source in order:
            choices={"valid":OBSERVATION,"stale":STALE,"absent":None}
            actual=recover(OBSERVATION if primary else None,choices[retained],PIN if reference else None,SOURCE if source else None)
            expected=with_pin[(primary,retained)] if reference else False
            ok=actual==OBSERVATION if expected else actual is None
            if not ok:
                raise ValueError((primary,retained,reference,source,rep))
            rows.append({"rep":rep+1,"primary_available":primary,"retained":retained,"receipt_available":reference,"source_available":source,"expected":"RESTORE" if expected else "REFUSE","actual":"RESTORE" if actual is not None else "REFUSE","pass":True})
    if len(rows)!=48:
        raise ValueError("matrix size")
    return {"panel":"doe","scope":"modeled copy masking only; not actual provider outage or independence","fixture_sha256":PIN,"cases":rows}

if __name__=="__main__":
    result=main()
    print(json.dumps(result,sort_keys=True))
    out=Path("archive-output")
    out.mkdir(exist_ok=True)
    (out/"doe.json").write_text(json.dumps(result,sort_keys=True)+"\n")
