# SPDX-License-Identifier: MIT
"""Verify an original generic Vulkan clear fixture with an independent byte oracle."""
import hashlib
import json
from pathlib import Path
import sys

CASES = {"A": (17, 11, bytes((255, 0, 0, 255))), "B": (31, 13, bytes((0, 255, 255, 255)))}

def matches(raw, expected):
    return len(raw) == len(expected) and raw == expected

def evaluate(cell, root):
    w, h, pixel = CASES[cell]
    expected = pixel * (w * h)
    p = root / "image.rgba"
    if not p.is_file():
        return {"cell": cell, "result": "FAIL", "reason": "missing_output", "hardware_qualified": False}
    raw = p.read_bytes()
    diagnostic = {
        "cell": cell, "width": w, "height": h, "actual_bytes": len(raw),
        "expected_bytes": len(expected), "sha256": hashlib.sha256(raw).hexdigest(),
        "expected_sha256": hashlib.sha256(expected).hexdigest(),
        "matching_pixels": sum(raw[i:i + 4] == pixel for i in range(0, min(len(raw), len(expected)), 4)),
        "scope": "CPU-reference Vulkan transfer clear and readback only",
        "hardware_qualified": False,
    }
    negative = [expected[:-1], expected + b"\x00", bytes([expected[0] ^ 1]) + expected[1:]]
    diagnostic["negative_refused"] = sum(not matches(x, expected) for x in negative)
    diagnostic["result"] = "PASS" if matches(raw, expected) and diagnostic["negative_refused"] == 3 else "FAIL"
    return diagnostic

if __name__ == "__main__":
    report = evaluate(sys.argv[1], Path(sys.argv[2]))
    print(json.dumps(report, sort_keys=True))
    sys.exit(0 if report["result"] == "PASS" else 1)
