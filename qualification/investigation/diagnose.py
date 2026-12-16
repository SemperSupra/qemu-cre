"""Deterministic first-divergence baseline for the synthetic byte pipeline.

Read one UTF-8 cre.sample/v1 from stdin. Emit one cre.diagnosis/v1 on success.
Invalid input or extra arguments exit 2 without emitting a diagnosis.
"""
import json
import sys


FIELDS = {"schema", "inputs", "loaded", "sum", "encoded", "output"}


def unique_object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate key")
    return obj


def is_byte(value):
    return type(value) is int and 0 <= value <= 255


def parse(raw):
    sample = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)
    if (type(sample) is not dict or set(sample) != FIELDS
            or sample["schema"] != "cre.sample/v1"):
        raise ValueError("invalid envelope")
    for key in ("inputs", "loaded"):
        pair = sample[key]
        if type(pair) is not list or len(pair) != 2 or not all(map(is_byte, pair)):
            raise ValueError("invalid byte pair")
    for key in ("sum", "encoded", "output"):
        if key == "output" and sample[key] is None:
            continue
        if not is_byte(sample[key]):
            raise ValueError("invalid byte")
    return sample


def diagnose(raw):
    sample = parse(raw)
    inputs = sample["inputs"]
    total = sum(inputs) % 256
    encoded = total ^ 0x5A
    limitations = ["OBSERVED_STAGES_ONLY", "CAUSE_UNVERIFIED"]
    if sample["output"] is None:
        limitations.append("OUTPUT_UNOBSERVED")

    checks = (
        ("LOAD", inputs, sample["loaded"]),
        ("ADD", total, sample["sum"]),
        ("ENCODE", encoded, sample["encoded"]),
        ("OUTPUT", encoded, sample["output"]),
    )
    for stage, expected, observed in checks:
        if observed != expected:
            diagnosis = "INSUFFICIENT" if observed is None else stage
            break
    else:
        diagnosis = "CLEAN"
    return {"schema": "cre.diagnosis/v1", "diagnosis": diagnosis, "stage": stage,
            "expected": expected, "observed": observed, "limitations": limitations}


def main():
    if len(sys.argv) != 1:
        sys.exit(2)
    try:
        result = diagnose(sys.stdin.buffer.read())
    except (ValueError, RecursionError):
        print("Invalid cre.sample/v1 input", file=sys.stderr)
        sys.exit(2)
    print(json.dumps(result, sort_keys=True, separators=(",", ":"), allow_nan=False))


if __name__ == "__main__":
    main()
