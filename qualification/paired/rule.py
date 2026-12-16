"""Stateless measurement policy for a synthetic two-byte arithmetic pipeline.

Read one UTF-8 JSON request from stdin. Exit 2 without a verdict for invalid
requests, including histories that could not have arisen under this policy.
"""
import json
import sys


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate key")
    return obj


def _byte(x):
    return type(x) is int and 0 <= x <= 255


def _pair(x):
    return type(x) is list and len(x) == 2 and all(map(_byte, x))


def _step(inputs, output, budget, seen):
    if output is None:
        return {"decision": "INSUFFICIENT"}
    if None in seen.values():
        return {"decision": "UNRESOLVED"}

    def request(stage):
        if len(seen) >= budget:
            return {"decision": "UNRESOLVED"}
        return {"ask": stage}

    if "ADD" not in seen:
        return request("ADD")
    total = sum(inputs) % 256
    if seen["ADD"] != total:
        if "LOAD" not in seen:
            return request("LOAD")
        return {"decision": "LOAD" if seen["LOAD"] != inputs else "ADD"}

    if "ENCODE" not in seen:
        return request("ENCODE")
    encoded = total ^ 0x5A
    if seen["ENCODE"] != encoded:
        return {"decision": "ENCODE"}
    if output != encoded:
        return {"decision": "OUTPUT"}
    # A corrected sum can hide an earlier load difference.
    if "LOAD" not in seen:
        return request("LOAD")
    return {"decision": "LOAD" if seen["LOAD"] != inputs else "CLEAN"}


def respond(raw):
    req = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    if type(req) is not dict or set(req) != {"inputs", "output", "budget", "observations"}:
        raise ValueError("invalid envelope")
    inputs, output = req["inputs"], req["output"]
    budget, observations = req["budget"], req["observations"]
    if not _pair(inputs) or (output is not None and not _byte(output)):
        raise ValueError("invalid sample")
    if type(budget) is not int or budget not in (2, 3):
        raise ValueError("invalid budget")
    if type(observations) is not list or len(observations) > budget:
        raise ValueError("invalid observation list")

    seen = {}
    action = _step(inputs, output, budget, seen)
    for row in observations:
        if type(row) is not dict or set(row) != {"stage", "value"}:
            raise ValueError("invalid observation")
        stage, value = row["stage"], row["value"]
        if "ask" not in action or stage != action["ask"]:
            raise ValueError("unexpected observation")
        if value is not None:
            if stage == "LOAD":
                if not _pair(value) or value[1] != inputs[1]:
                    raise ValueError("invalid loaded pair")
            elif not _byte(value):
                raise ValueError("invalid observation byte")
        seen[stage] = value
        action = _step(inputs, output, budget, seen)
    return action


if __name__ == "__main__":
    if len(sys.argv) != 1:
        sys.exit(2)
    try:
        response = respond(sys.stdin.buffer.read())
    except (ValueError, RecursionError):
        sys.exit(2)
    print(json.dumps(response, separators=(",", ":")))
