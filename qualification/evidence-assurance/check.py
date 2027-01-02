"""Synthetic evidence-file assurance; no target data or runtime operations."""
import hashlib
import io
import json
import sys
import tempfile
import warnings
import zipfile
from pathlib import Path

RECORD = b"example evidence record\n"
PREVIOUS = b"previous evidence record\n"
PIN = "36b3b83a6930e2fbe1b00167bdab5c8c6a56c5532e7bb6bba8b2583aeddf91af"
NAME = "evidence.txt"


def matches(data):
    return data is not None and len(data) == 24 and hashlib.sha256(data).hexdigest() == PIN


def package(entries):
    buf = io.BytesIO()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_STORED) as archive:
            for name, payload in entries:
                archive.writestr(name, payload)
    return buf.getvalue()


def exact_archive(data):
    if len(data) > 4096:
        return False
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            infos = archive.infolist()
            if len(infos) != 1 or infos[0].filename != NAME or infos[0].file_size != 24:
                return False
            if infos[0].compress_type != zipfile.ZIP_STORED:
                return False
            return matches(archive.read(infos[0]))
    except (zipfile.BadZipFile, RuntimeError, OSError):
        return False


def recovery(primary, retained):
    # Read-only selection against a fixed reference: do not infer validity
    # from copy agreement, source location, or normalization.
    for name, path in (("primary", primary), ("retained", retained)):
        try:
            if path.stat().st_size != 24:
                continue
            with path.open("rb") as stream:
                data = stream.read(25)
        except OSError:
            continue
        if matches(data):
            return name
    return "unavailable"


def provenance():
    exact = package([(NAME, RECORD)])
    return [
        ("reference_literal", matches(RECORD)),
        ("exact_member", exact_archive(exact)),
        ("terminal_newline_refused", not exact_archive(package([(NAME, RECORD + b"\n")]))),
        ("same_length_change_refused", not exact_archive(package([(NAME, b"X" + RECORD[1:])]))),
        ("missing_member_refused", not exact_archive(package([]))),
        ("unexpected_member_refused", not exact_archive(package([(NAME, RECORD), ("extra.txt", b"extra")]))),
        ("duplicate_member_refused", not exact_archive(package([(NAME, RECORD), (NAME, RECORD)]))),
        ("malformed_archive_refused", not exact_archive(exact[:20])),
    ]


def availability():
    results = []
    cases = [
        ("valid_primary", RECORD, None, "primary"),
        ("missing_primary", None, RECORD, "retained"),
        ("changed_primary", b"X" + RECORD[1:], RECORD, "retained"),
        ("stale_primary", PREVIOUS, RECORD, "retained"),
        ("both_absent", None, None, "unavailable"),
        ("both_stale", PREVIOUS, PREVIOUS, "unavailable"),
        ("newline_only_copy", None, RECORD + b"\n", "unavailable"),
        ("one_valid_primary", RECORD, PREVIOUS, "primary"),
    ]
    for name, left, right, expected in cases:
        with tempfile.TemporaryDirectory() as root:
            a, b = Path(root) / "primary", Path(root) / "retained"
            for path, data in ((a, left), (b, right)):
                if data is not None:
                    path.write_bytes(data)
            before = [p.read_bytes() if p.exists() else None for p in (a, b)]
            got = recovery(a, b)
            after = [p.read_bytes() if p.exists() else None for p in (a, b)]
            results.append((name, got == expected and before == after))
    return results


def main():
    panel = sys.argv[1]
    if panel not in ("provenance", "availability"):
        raise SystemExit("unknown panel")
    cases = provenance() if panel == "provenance" else availability()
    for name, passed in cases:
        print(json.dumps({"panel": panel, "case": name, "pass": passed}, sort_keys=True))
    count = sum(passed for _, passed in cases)
    print(json.dumps({"panel": panel, "passed": count, "total": len(cases)}, sort_keys=True))
    if count != len(cases):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
