"""Public synthetic source-package custody; never execute package contents."""
import hashlib
import io
import json
import subprocess
import sys
import zipfile
from pathlib import Path

SOURCE_COMMIT = "4c227fcabeb3e6e61745b7a88c86868b43627a5f"
SOURCE_PATH = "qualification/evidence-assurance/check.py"
SOURCE_BLOB = "07b098d704987c8068141543953c14dcb2420360"
SOURCE_SHA256 = "bf266862e133676ae81aec69aed553fde98e62e763d3cf09750be5a5bcdefd1f"
SOURCE_SIZE = 4242


def sha(data):
    return hashlib.sha256(data).hexdigest()


def source_ok(data):
    return len(data) == SOURCE_SIZE and sha(data) == SOURCE_SHA256


def manifest():
    return {
        "schema": "synthetic-source-package/v1",
        "source_commit": SOURCE_COMMIT,
        "source_path": SOURCE_PATH,
        "source_blob": SOURCE_BLOB,
        "source_sha256": SOURCE_SHA256,
        "source_size": SOURCE_SIZE,
    }


def manifest_bytes():
    return (json.dumps(manifest(), sort_keys=True, separators=(",", ":")) + "\n").encode()


def pack(data):
    if not source_ok(data):
        raise ValueError("source bytes do not match pin")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_STORED) as z:
        for name, content in (("manifest.json", manifest_bytes()), ("source/check.py", data)):
            member = zipfile.ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0))
            member.compress_type = zipfile.ZIP_STORED
            member.create_system = 3
            member.external_attr = 0o100644 << 16
            z.writestr(member, content)
    return buf.getvalue()


def valid(data):
    if data is None or len(data) > 16384:
        return False
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            infos = z.infolist()
            if [x.filename for x in infos] != ["manifest.json", "source/check.py"]:
                return False
            if any(x.compress_type != zipfile.ZIP_STORED or x.file_size > 8192 for x in infos):
                return False
            return z.read("manifest.json") == manifest_bytes() and source_ok(z.read("source/check.py"))
    except (zipfile.BadZipFile, RuntimeError, OSError):
        return False


def pinned_source():
    locator = SOURCE_COMMIT + ":" + SOURCE_PATH
    blob = subprocess.check_output(["git", "rev-parse", locator], text=True).strip()
    if blob != SOURCE_BLOB:
        raise ValueError("unexpected Git object")
    source = subprocess.check_output(["git", "show", locator])
    if not source_ok(source):
        raise ValueError("unexpected source bytes")
    return source


def main():
    panel = sys.argv[1]
    source = pinned_source()
    package = pack(source)
    if panel == "package":
        cases = {
            "pinned_blob_bytes": source_ok(source),
            "worktree_exact": Path(SOURCE_PATH).read_bytes() == source,
            "package_valid": valid(package),
            "deterministic_repack": pack(source) == package,
            "newline_variant_rejected": not source_ok(source + b"\n"),
        }
    elif panel == "recover":
        cases = {}
        # Simulate unavailable or invalid primary COPY; never delete provider data.
        for label, primary in [("missing", None), ("corrupt", package[:27]), ("wrong", b"unrelated")]:
            cases[label + "_primary_rejected"] = not valid(primary)
            recovered = pack(pinned_source())
            cases[label + "_recovery_exact"] = recovered == package and valid(recovered)
    else:
        raise SystemExit("unknown panel")
    print(json.dumps({"panel": panel, "cases": cases, "source": manifest(), "package_sha256": sha(package)}, sort_keys=True))
    if not all(cases.values()):
        raise SystemExit("case failed")
    out = Path("custody-output")
    out.mkdir(exist_ok=True)
    (out / "package.zip").write_bytes(package)
    (out / "receipt.json").write_text(json.dumps({"panel": panel, "cases": cases, "package_sha256": sha(package), "source": manifest()}, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
