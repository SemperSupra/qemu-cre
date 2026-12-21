"""Disposable synthetic archive lifecycle checks. No external storage, no targets."""
import hashlib
import json
import os
import tempfile
from pathlib import Path

FIXTURE=b"synthetic archive fixture 2026-12-21\n"
PIN=hashlib.sha256(FIXTURE).hexdigest()

def demand(ok, label):
    if not ok:
        raise ValueError(label)

def matches(path):
    return path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest()==PIN

def intake(source, output, stage):
    if matches(output):
        return "NOOP"
    if not matches(source):
        return "REFUSED"
    stage.write_bytes(source.read_bytes())
    demand(matches(stage), "staged fixity")
    os.replace(stage, output)
    return "STORED"

def main():
    rows=[]
    with tempfile.TemporaryDirectory() as d:
        root=Path(d)
        source=root/"original"; copy=root/"custody"; stage=root/"partial"
        source.write_bytes(FIXTURE)
        def record(name, cond):
            demand(cond,name)
            rows.append({"case":name,"pass":True})
        record("first intake",intake(source,copy,stage)=="STORED" and matches(copy))
        before=copy.stat()
        record("equivalent rerun",intake(source,copy,stage)=="NOOP" and matches(copy))
        record("already converged unchanged",copy.stat().st_ino==before.st_ino and copy.stat().st_mtime_ns==before.st_mtime_ns and not stage.exists())
        copy.unlink()
        stage.write_bytes(FIXTURE[:5])
        record("interrupted staging not accepted",not matches(stage) and not copy.exists())
        record("resume with correct bytes",intake(source,copy,stage)=="STORED" and matches(copy) and not stage.exists())
        copy.unlink()
        source.write_bytes(FIXTURE+b"stale")
        record("stale source refusal",intake(source,copy,stage)=="REFUSED" and not copy.exists())
        source.write_bytes(FIXTURE[:-1])
        record("corrupted source refusal",intake(source,copy,stage)=="REFUSED" and not copy.exists())
        source.unlink()
        record("missing source refusal",intake(source,copy,stage)=="REFUSED" and not copy.exists())
        source.write_bytes(FIXTURE)
        record("restore from exact source",intake(source,copy,stage)=="STORED" and matches(copy))
        pointer=root/"pointer.json"
        original=json.dumps({"version":1,"sha256":PIN},sort_keys=True).encode()
        pointer.write_bytes(original)
        migrated=json.dumps({"version":2,"artifact":{"sha256":PIN}},sort_keys=True).encode()
        pointer.write_bytes(migrated)
        record("metadata migration preserves artifact",json.loads(pointer.read_bytes())["artifact"]["sha256"]==PIN and matches(copy))
        pointer.write_bytes(original)
        record("reversible metadata rollback",pointer.read_bytes()==original and matches(copy) and matches(source))
    return {"panel":"lifecycle","scope":"local disposable synthetic files; simulated partial write, not power-loss proof","fixture_sha256":PIN,"cases":rows}

if __name__=="__main__":
    result=main()
    print(json.dumps(result,sort_keys=True))
    out=Path("archive-output")
    out.mkdir(exist_ok=True)
    (out/"lifecycle.json").write_text(json.dumps(result,sort_keys=True)+"\n")
