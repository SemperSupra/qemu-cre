# SPDX-License-Identifier: CC0-1.0
"""Fixed invented digest and measurement records, not system telemetry."""
import hashlib
import json
from decimal import Decimal

KNOWN = "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824"
DIGESTS = (
    ("exact", b"hello", True),
    ("changed", b"hellp", False),
    ("short", b"hell", False),
)
MEASUREMENTS = (
    ("milliseconds", "125", "ms", "mean", 20, "COMPARABLE", "125"),
    ("seconds", "0.125", "s", "mean", 20, "COMPARABLE", "125"),
    ("missing-unit", "125", None, "mean", 20, "UNKNOWN", None),
    ("unsupported-unit", "125", "ticks", "mean", 20, "INVALID", None),
    ("different-count", "125", "ms", "mean", 10, "NOT_COMPARABLE", None),
    ("different-statistic", "125", "ms", "median", 20, "NOT_COMPARABLE", None),
)

def evaluate(value, unit, statistic, samples):
    if unit is None:
        return "UNKNOWN", None
    if unit not in ("ms", "s"):
        return "INVALID", None
    if statistic != "mean" or samples != 20:
        return "NOT_COMPARABLE", None
    ms = Decimal(value) * (1000 if unit == "s" else 1)
    return "COMPARABLE", format(ms.normalize(), "f")

digests = []
for name, data, expected in DIGESTS:
    digest = hashlib.sha256(data).hexdigest()
    digests.append(dict(case=name, payload_hex=data.hex(), digest=digest,
                        expected=expected, observed=digest == KNOWN))
measurements = []
for name, value, unit, statistic, samples, expected, expected_ms in MEASUREMENTS:
    observed, observed_ms = evaluate(value, unit, statistic, samples)
    measurements.append(dict(case=name, value=value, unit=unit,
                             statistic=statistic, samples=samples, expected=expected,
                             observed=observed, expected_ms=expected_ms, observed_ms=observed_ms))
print(json.dumps({"scope": "fixed invented records", "digests": digests,
                  "measurements": measurements}, sort_keys=True))
raise SystemExit(0 if all(r["expected"] == r["observed"] for r in digests)
                 and all(r["expected"] == r["observed"] and
                         r["expected_ms"] == r["observed_ms"] for r in measurements) else 1)
