#!/usr/bin/env python3
"""Build/check a deterministic *offline* CRE candidate. Not a release admission tool."""
import argparse
import hashlib
import json
import re
import stat
import zipfile
from pathlib import Path

FIXED_TIME = (1980, 1, 1, 0, 0, 0)
SCHEMA = "cre.offline-candidate/v1"
SCOPE = "offline registry validator only; NOT_CONNECTED; NOT_RELEASED"
MAX_BYTES = 16 * 1024 * 1024
BASE = {"bin/crectl": 0o755, "build-info.txt": 0o644, "components.txt": 0o644}
META = "manifest.json"


def insist(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def source_valid(source):
    return re.fullmatch(r"[0-9a-f]{40}", source) is not None


def canonical(obj):
    return (json.dumps(obj, sort_keys=True, indent=2) + "\n").encode()


def registry_paths(root):
    paths = sorted(root.glob("*.json"))
    insist(paths, "empty registry")
    insist(all(p.is_file() and not p.is_symlink() and re.fullmatch(r"[A-Za-z0-9_.-]+\.json", p.name)
               for p in paths), "invalid registry input")
    return {"registry/" + p.name: p.read_bytes() for p in paths}


def pack(binary, build_info, components, registry, output, source, toolchain):
    insist(source_valid(source), "invalid source SHA")
    insist(re.fullmatch(r"go[0-9]+\.[0-9]+(?:\.[0-9]+)?", toolchain) is not None, "invalid Go version")
    payload = {"bin/crectl": binary.read_bytes(), "build-info.txt": build_info.read_bytes(),
               "components.txt": components.read_bytes(), **registry_paths(registry)}
    insist(all(0 < len(b) <= MAX_BYTES for b in payload.values()), "invalid payload size")
    manifest = {"schema": SCHEMA, "scope": SCOPE, "source": source, "go": toolchain,
                "platform": "linux/amd64", "rights": "NOASSERTION; release review required",
                "files": {p: {"sha256": digest(b), "size": len(b), "mode": BASE.get(p, 0o644)}
                          for p, b in payload.items()}}
    payload[META] = canonical(manifest)
    with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_STORED) as z:
        for path, data in sorted(payload.items()):
            info = zipfile.ZipInfo(path, FIXED_TIME)
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | BASE.get(path, 0o644)) << 16
            z.writestr(info, data)
    return manifest


def verify(archive, source, registry, output=None):
    insist(source_valid(source), "invalid expected source SHA")
    expected = registry_paths(registry)
    names = set(BASE) | set(expected) | {META}
    with zipfile.ZipFile(archive) as z:
        entries = z.infolist()
        insist(len(entries) == len(names) and set(z.namelist()) == names, "unexpected, missing or duplicate entry")
        insist(all(0 < i.file_size <= MAX_BYTES and i.compress_type == zipfile.ZIP_STORED and
                   i.date_time == FIXED_TIME and i.create_system == 3 and
                   i.external_attr >> 16 == stat.S_IFREG | BASE.get(i.filename, 0o644)
                   for i in entries), "invalid ZIP metadata")
        manifest = json.loads(z.read(META))
        insist(manifest.get("schema") == SCHEMA and manifest.get("scope") == SCOPE and
               manifest.get("source") == source and manifest.get("platform") == "linux/amd64"
               and manifest.get("rights") == "NOASSERTION; release review required", "invalid provenance/scope")
        insist(re.fullmatch(r"go[0-9]+\.[0-9]+(?:\.[0-9]+)?", manifest.get("go", "")) is not None,
               "invalid toolchain")
        insist(set(manifest["files"]) == names - {META}, "manifest file census mismatch")
        data = {}
        for path in sorted(names - {META}):
            b = z.read(path)
            insist(manifest["files"][path] == {"sha256": digest(b), "size": len(b),
                                             "mode": BASE.get(path, 0o644)}, "file digest/mode mismatch: " + path)
            if path in expected:
                insist(b == expected[path], "registry source mismatch: " + path)
            data[path] = b
        insist(z.read(META) == canonical(manifest), "noncanonical manifest")
    if output is not None:
        output.mkdir(parents=True, exist_ok=False)
        for path, contents in data.items():
            dest = output / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(contents)
            dest.chmod(BASE.get(path, 0o644))
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    p = subs.add_parser("pack")
    for arg in ("binary", "build-info", "components", "registry", "output"):
        p.add_argument("--" + arg, required=True, type=Path)
    p.add_argument("--source", required=True)
    p.add_argument("--toolchain", required=True)
    v = subs.add_parser("verify")
    v.add_argument("--archive", required=True, type=Path)
    v.add_argument("--source", required=True)
    v.add_argument("--registry", required=True, type=Path)
    v.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.action == "pack":
        m = pack(args.binary, args.build_info, args.components, args.registry,
                 args.output, args.source, args.toolchain)
    else:
        m = verify(args.archive, args.source, args.registry, args.output)
    print(json.dumps(m, sort_keys=True))


if __name__ == "__main__":
    main()
