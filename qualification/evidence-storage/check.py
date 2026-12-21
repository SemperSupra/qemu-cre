"""Synthetic evidence availability tests; no target or runtime interaction."""
import hashlib
import json
import os
import sys
from pathlib import Path

FIXTURE = b"example evidence record\n"
STALE = b"previous evidence record\n"
FIXED_PIN = {"size": 24, "sha256": "36b3b83a6930e2fbe1b00167bdab5c8c6a56c5532e7bb6bba8b2583aeddf91af"}
STORES = ("artifact", "retained_a", "retained_b")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def matches(data, pin):
    return (pin is not None and data is not None
            and len(data) == pin["size"] and digest(data) == pin["sha256"])


def select(copies, pin):
    # Source code availability is not an observation copy. A matching retained
    # observation is necessary; agreement between unpinned copies is insufficient.
    for store in STORES:
        if matches(copies.get(store), pin):
            return store
    return "unavailable"


def correlated():
    bad = b"X" + FIXTURE[1:]
    # The source-available flag is modeled for reporting only: source is never
    # an eligible restoration location for observation bytes.
    cases = [
        ("all_present", True, FIXTURE, FIXTURE, FIXTURE, FIXED_PIN, "artifact"),
        ("artifact_lost", True, None, FIXTURE, FIXTURE, FIXED_PIN, "retained_a"),
        ("github_correlated_loss", False, None, FIXTURE, FIXTURE, FIXED_PIN, "retained_a"),
        ("github_and_a_loss", False, None, None, FIXTURE, FIXED_PIN, "retained_b"),
        ("github_and_b_loss", False, None, FIXTURE, None, FIXED_PIN, "retained_a"),
        ("both_retained_lost", True, FIXTURE, None, None, FIXED_PIN, "artifact"),
        ("all_lost_source_exists", True, None, None, None, FIXED_PIN, "unavailable"),
        ("all_lost_source_lost", False, None, None, None, FIXED_PIN, "unavailable"),
        ("correlated_corruption", True, bad, bad, FIXTURE, FIXED_PIN, "retained_b"),
        ("same_wrong_copies", True, bad, bad, bad, FIXED_PIN, "unavailable"),
        ("stale_retained", False, None, STALE, FIXTURE, FIXED_PIN, "retained_b"),
        ("receipt_lost", False, None, FIXTURE, FIXTURE, None, "unavailable"),
    ]
    rows = []
    for label, src, gh, a, b, pin, expect in cases:
        copies = dict(zip(STORES, (gh, a, b)))
        before = dict(copies)
        chosen = select(copies, pin)
        rows.append({"case": label, "source_available": src, "choice": chosen,
                     "expected": expect, "pass": chosen == expect and before == copies})
    return rows, None


def observation():
    # A new public, non-secret random observation; it is not recoverable
    # from the committed fixture. Never output unrelated environment data.
    data = os.urandom(128)
    pin = {"size": len(data), "sha256": digest(data)}
    corrupt = bytes([data[0] ^ 1]) + data[1:]
    cases = [
        ("fresh_observation", {"artifact": data}, pin, "artifact"),
        ("primary_masked", {"retained_a": data}, pin, "retained_a"),
        ("primary_and_a_masked", {"retained_b": data}, pin, "retained_b"),
        ("corrupted_primary", {"artifact": corrupt, "retained_a": data}, pin, "retained_a"),
        ("no_observation", {}, pin, "unavailable"),
        ("no_pin", {"retained_a": data}, None, "unavailable"),
    ]
    rows = [{"case": name, "choice": select(copies, receipt), "expected": expect,
             "pass": select(copies, receipt) == expect}
            for name, copies, receipt, expect in cases]
    return rows, data


def main():
    panel = sys.argv[1]
    if panel == "correlated":
        rows, data = correlated()
    elif panel == "observation":
        rows, data = observation()
    else:
        raise SystemExit("unknown panel")
    receipt = {"schema": "synthetic-storage-observation/v1", "panel": panel,
               "cases": rows, "passed": sum(x["pass"] for x in rows), "total": len(rows),
               "modeled_loss_only": True}
    if data is not None:
        receipt["observation"] = {"size": len(data), "sha256": digest(data),
                                  "name": "observation.bin"}
    print(json.dumps(receipt, sort_keys=True))
    if not all(x["pass"] for x in rows):
        raise SystemExit("case failed")
    out = Path("storage-output")
    out.mkdir(exist_ok=True)
    (out / "receipt.json").write_text(json.dumps(receipt, sort_keys=True) + "\n", encoding="utf-8")
    if data is not None:
        (out / "observation.bin").write_bytes(data)


if __name__ == "__main__":
    main()
