# SPDX-License-Identifier: MIT
"""Disposable synthetic ext4 reproducibility experiment. Never reads guest media."""
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import time

UUID = "8e33f49a-d7a0-4bfc-a0d4-67139d7622af"
OFFSET = 4194304
SIZE = 512 * 1024**2
EPOCH = "1700000000"


def require(ok, label):
    if not ok:
        raise ValueError(label)


def build(root, name, fixed, payload):
    src = root / (name + "-src")
    src.mkdir()
    (src / "data").mkdir()
    (src / "data/marker").write_bytes(payload)
    (src / "alias").symlink_to("data/marker")
    image = root / name
    env = dict(os.environ, LC_ALL="C")
    ext = "lazy_itable_init=0,lazy_journal_init=0"
    if fixed:
        env["E2FSPROGS_FAKE_TIME"] = EPOCH
        ext += ",hash_seed=" + UUID
    subprocess.run(["mkfs.ext4","-q","-F","-b","4096","-L","crearm","-d",str(src),
                    "-U",UUID,"-E",ext,str(image),"130048"],check=True,env=env)
    if fixed:
        cmds = "".join(f"set_inode_field {path} {field} @{EPOCH}\n"
                       for path in ("/", "/data", "/data/marker", "/alias")
                       for field in ("atime","ctime","mtime","crtime"))
        out = subprocess.run(["debugfs","-w","-f","-",str(image)],input=cmds,
                             text=True,capture_output=True,check=True,env=env)
        require(not any(x for x in out.stderr.splitlines() if not x.startswith("debugfs ")),out.stderr)
    subprocess.run(["e2fsck","-fn",str(image)],check=True,stdout=subprocess.DEVNULL)
    got = subprocess.check_output(["debugfs","-R","cat /data/marker",str(image)],stderr=subprocess.DEVNULL)
    require(got==payload, "payload")
    mbr = bytearray(OFFSET)
    struct.pack_into("<B3sB3sII",mbr,462,0,bytes(3),0x83,bytes(3),8192,1048576-8192)
    mbr[510:512]=b"\x55\xaa"
    require(image.stat().st_size+OFFSET==SIZE,"geometry")
    h=hashlib.sha256(mbr)
    chunks=[]
    with image.open("rb") as f:
        while block:=f.read(1024**2):
            h.update(block)
            chunks.append(hashlib.sha256(block).digest())
    image.unlink()
    return h.hexdigest(),chunks


def main():
    with tempfile.TemporaryDirectory() as tmp:
        rows={}
        for i in range(2):
            for fixed in (False,True):
                name=("fixed" if fixed else "stock")+str(i)
                rows[name]=build(Path(tmp),name,fixed,b"alpha\n")
            if i==0:
                time.sleep(2)
        rows["mutation"]=build(Path(tmp),"mutation",True,b"alphb\n")
        result={"sha256":{k:v[0] for k,v in rows.items()},
                "changed_mib":{k:[i+4 for i,(a,b) in enumerate(zip(rows[k+"0"][1],rows[k+"1"][1])) if a!=b]
                               for k in ("stock","fixed")},
                "scope":"synthetic MBR plus ext4 stream, no board or full distro claim"}
        print(json.dumps(result,sort_keys=True))
        Path("receipt.json").write_text(json.dumps(result,indent=2)+"\n")
        require(rows["fixed0"]==rows["fixed1"],"fixed build drift")
        require(rows["fixed0"]!=rows["mutation"],"payload change missed")


if __name__=="__main__":
    main()
