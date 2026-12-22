# SPDX-License-Identifier: CC0-1.0
"""Fixed self-authored arithmetic regression, no external inputs."""
import json

CASES = (
    ("exact", ((5, 25), (6, 36)), "PASS"),
    ("incorrect", ((5, 24), (6, 36)), "FAIL"),
    ("incomplete", ((6, 36),), "UNKNOWN"),
    ("duplicate", ((5, 25), (5, 25), (6, 36)), "INVALID"),
    ("unexpected", ((5, 25), (6, 36), (7, 49)), "INVALID"),
)

def evaluate(rows):
    counts = {5: 0, 6: 0}
    correct = True
    for number, result in rows:
        if number not in counts:
            return "INVALID"
        counts[number] += 1
        if counts[number] > 1:
            return "INVALID"
        correct = correct and number * number == result
    if not all(counts.values()):
        return "UNKNOWN"
    return "PASS" if correct else "FAIL"

results = [
    dict(case=name, expected=expected, observed=evaluate(rows), rows=rows)
    for name, rows, expected in CASES
]
print(json.dumps({"scope": "fixed arithmetic fixture", "results": results}, sort_keys=True))
raise SystemExit(0 if all(row["expected"] == row["observed"] for row in results) else 1)
