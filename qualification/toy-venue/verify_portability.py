# SPDX-License-Identifier: CC0-1.0
"""Receipt byte-boundary check for the two fixed public toy scripts only."""
import hashlib
import json
import pathlib
import subprocess
import sys

EXPECTED = {
    "output": ("75afb8884c926a195c8fb673e1ea13806de5e9649900e0b701ed57f3a6651ba2",
               "9223ff69f3423bd5247c3418ade97a8e8cb999e2908f9db73ed5f863b125cfe2", 5),
    "receipts": ("71236c5e426aad499e31422b14f391218eec8d4400faf1571bae8a904fd87fc5",
                 "5062e26d0aa4fb6d95029df9733bf2600630ed51df0855f9abe0da7c66f547e1", 9),
}

def sha(data):
    return hashlib.sha256(data).hexdigest()

def one_line(data):
    # Only a single trailing LF or CRLF is normalized. No other changes.
    if data.endswith(b"\r\n"):
        line, ending = data[:-2], "CRLF"
    elif data.endswith(b"\n"):
        line, ending = data[:-1], "LF"
    else:
        raise ValueError("missing terminal newline")
    if b"\n" in line or b"\r" in line:
        raise ValueError("embedded or extra line ending")
    json.loads(line.decode("utf-8", errors="strict"))
    return line + b"\n", ending

def exact_receipt(data, expected):
    try:
        canonical, ending = one_line(data)
    except (ValueError, UnicodeError):
        return False, None, None
    return sha(canonical) == expected, ending, sha(canonical)

def controls():
    expected = sha(b'{"x":1}\n')
    cases = (
        ("lf", b'{"x":1}\n', True),
        ("crlf", b'{"x":1}\r\n', True),
        ("missing-newline", b'{"x":1}', False),
        ("extra-newline", b'{"x":1}\n\n', False),
        ("embedded-newline", b'{"x":\n1}\n', False),
        ("invalid-utf8", b'{"x":"\xff"}\n', False),
        ("changed-content", b'{"x":2}\n', False),
    )
    return [{"case": name, "expected": expected_ok,
             "observed": exact_receipt(raw, expected)[0]}
            for name, raw, expected_ok in cases]

def main():
    if len(sys.argv) != 2 or sys.argv[1] not in EXPECTED:
        raise SystemExit("use fixed cell output or receipts")
    cell = sys.argv[1]
    source_expected, canonical_expected, count = EXPECTED[cell]
    source = pathlib.Path(__file__).with_name(f"cell_{cell}.py")
    source_hash = sha(source.read_bytes())
    if source_hash != source_expected:
        raise SystemExit("fixed source mismatch")
    normal = subprocess.run([sys.executable, str(source)], capture_output=True, check=False)
    optimized = subprocess.run([sys.executable, "-O", str(source)], capture_output=True, check=False)
    records = []
    for mode, process in (("normal", normal), ("optimized", optimized)):
        matches, ending, digest = exact_receipt(process.stdout, canonical_expected)
        records.append({"mode": mode, "exit": process.returncode, "raw_sha256": sha(process.stdout),
                        "canonical_sha256": digest, "ending": ending, "matches_fixed": matches,
                        "stderr_empty": not process.stderr})
    boundary = controls()
    ok = (all(r["exit"] == 0 and r["matches_fixed"] and r["stderr_empty"] for r in records)
          and normal.stdout == optimized.stdout
          and all(c["expected"] == c["observed"] for c in boundary))
    print(json.dumps({"scope": "fixed public toy receipts only", "cell": cell,
                      "expected_fixture_verdicts": count, "source_sha256": source_hash,
                      "canonical_expected": canonical_expected,
                      "normal_optimized_raw_equal": normal.stdout == optimized.stdout,
                      "records": records, "boundary_controls": boundary, "pass": ok},
                     sort_keys=True))
    raise SystemExit(0 if ok else 1)

if __name__ == "__main__":
    main()
