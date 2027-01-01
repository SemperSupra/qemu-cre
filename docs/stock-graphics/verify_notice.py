# SPDX-License-Identifier: MIT
"""Check scoped notice against exact original Git objects. Offline, Python 3."""
import hashlib
from pathlib import Path
import re
import subprocess

BASE = "ff9e6e451a631acca62b525b8cbdfa4ed885b1d7"
HEADS = {"90": "145b79bccce7eff85dee287c271db1c7ff872103", "92": "f05f4cf3a459a47f7a58ddb45ad3be40e570c9f6"}


def git(*args):
    return subprocess.check_output(["git", *args])


def verify(notice, read):
    rows = re.findall(r"^(90|92) ([0-9a-f]{64}) (\S+)$", notice, re.M)
    inventory = "\n".join(" ".join(row) for row in rows).encode()
    if hashlib.sha256(inventory).hexdigest() != "27999718540ec6923e7688e229377ad5cc5cff44bf0dac6194f8cc7c8ae6fa67":
        raise ValueError("changed scope")
    for pr, digest, path in rows:
        if hashlib.sha256(read(HEADS[pr], path)).hexdigest() != digest:
            raise ValueError(path)
    original = read(HEADS["90"], "qualification/open-linux-graphics/LICENSE")
    if not notice.endswith("\n\n" + original.decode().rstrip() + "\n"):
        raise ValueError("MIT text")
    return len(rows)


if __name__ == "__main__":
    def source(head, path):
        if git("diff", "--name-status", BASE, head, "--", path) != f"A\t{path}\n".encode():
            raise ValueError("expected addition: " + path)
        return git("show", head + ":" + path)

    count = verify(Path(__file__).with_name("LICENSE.md").read_text(), source)
    print(f"{count} scoped file identities verified. Rights review and release remain separate.")
