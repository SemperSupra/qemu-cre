# SPDX-License-Identifier: MIT
"""Immutable candidate manifest; no native execution or reproducibility claim."""
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile

FILES = ("Image", "cre_live.ko", "kernel.config", "Module.symvers", "module.lds",
         "kernel-candidate.patch", "release", "module-info.txt", "linux-source",
         "apt-pins.txt", "dpkg.tsv", "gcc.txt", "ld.txt", "kbuild-env.txt",
         "source.txt", "fixture-sources.sha256")
def require(value, label):
    if not value:
        raise ValueError(label)
def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def inventory(root):
    result = {}
    for name in FILES:
        p = root/name
        require(p.is_file() and p.stat().st_size > 0, "missing or empty: "+name)
        result[name] = {"size":p.stat().st_size,"sha256":digest(p)}
    return result
def validate(root, expected):
    require(digest(root/"manifest.json")==expected, "manifest identity")
    manifest = json.loads((root/"manifest.json").read_text())
    require(manifest["files"]==inventory(root), "bundle integrity")
    require((root/"linux-source").read_text().strip()=="c9052a63bb0e133439573d6eb78cfa98c36f19bf", "linux source")
    release=(root/"release").read_text().strip()
    require("cre-poll" in release and "vermagic="+release+" " in (root/"module-info.txt").read_text(), "module ABI")
    require('CONFIG_LOCALVERSION="-v8-cre-poll"' in (root/"kernel.config").read_text(), "configuration identity")
    return manifest
def main():
    mode, location = sys.argv[1:3]
    root=Path(location)
    if mode=="verify":
        print(json.dumps(validate(root,sys.argv[3]),sort_keys=True))
        return
    require(mode=="create","mode")
    manifest={"scope":"synthetic build candidate; no execution or independent rebuild","files":inventory(root)}
    with (root/"manifest.json").open("x") as f:
        f.write(json.dumps(manifest,sort_keys=True)+"\n")
    expected=digest(root/"manifest.json")
    validate(root,expected)
    rejected=[]
    for name, transformation in [("Image","tamper"),("kernel.config","wrong-config"),("cre_live.ko","missing")]:
        with tempfile.TemporaryDirectory() as d:
            copied=Path(d)/"bundle"
            shutil.copytree(root,copied)
            p=copied/name
            if transformation=="missing":
                p.unlink()
            else:
                with p.open("ab") as f: f.write(b"\nwrong\n")
            try:
                validate(copied,expected)
            except ValueError:
                rejected.append(transformation)
            else:
                raise ValueError("negative accepted "+transformation)
    print(json.dumps({"manifest_sha256":expected,"negative_rejections":rejected,"files":manifest["files"]},sort_keys=True))
if __name__=="__main__":
    main()
