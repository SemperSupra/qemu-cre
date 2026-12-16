"""Replay a phase witness against independently supplied public job coordinates."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import verify_bound_effect as replay


def require(ok, message):
    if not ok:
        raise ValueError(message)


def verify(root, run_id, attempt, checkout, probe_sha256):
    result = replay.verify(root)
    receipt = replay.load(root, "receipt.json")
    record = replay.load(root, "phase-witness.json")
    fields = {"schema", "session", "observer_pid", "producer_pid", "run_id",
              "target_pid", "start_ticks", "executable_sha256",
              "attempt", "checkout", "probe_sha256", "authorization",
              "workspace_connection", "samples"}
    require(type(record) is dict and set(record) == fields, "invalid witness fields")
    require(record["schema"] == "cre.qemu.phase-observer/v1" and
            record["authorization"] == "NOT_ESTABLISHED" and
            record["workspace_connection"] == "NOT_CONNECTED" and
            record["session"] == receipt["session"], "wrong scope or session")
    for value, key, pattern in ((run_id, "run_id", r"[1-9][0-9]*"),
                                (attempt, "attempt", r"[1-9][0-9]*"),
                                (checkout, "checkout", r"[0-9a-f]{40}"),
                                (probe_sha256, "probe_sha256", r"[0-9a-f]{64}")):
        require(type(value) is str and re.fullmatch(pattern, value)
                and value == record[key], "unexpected " + key)
    host = receipt["host"]
    require(record["target_pid"] == host["pid"] and record["start_ticks"] == host["start_ticks"]
            and record["executable_sha256"] == host["binary_sha256"], "wrong observed subject")
    pids = [record["observer_pid"], record["producer_pid"], record["target_pid"]]
    require(all(type(pid) is int and pid > 1 for pid in pids) and len(set(pids)) == 3,
            "non-distinct processes")
    samples = record["samples"]
    require(type(samples) is list and len(samples) == 4, "incomplete phase record")
    seen = set()
    last_end = last_utc = 0
    file_id = None
    phases = ("pre", "wrong-port", "post", "retired")
    for index, (phase, sample) in enumerate(zip(phases, samples)):
        keys = {"phase", "id", "start_ns", "end_ns", "utc_ns", "file", "data_hex", "exited"}
        if phase in ("pre", "post"):
            keys.add("peer_sha256")
        require(type(sample) is dict and set(sample) == keys and sample["phase"] == phase,
                "invalid phase order or fields")
        key = sample["id"]
        require(type(key) is str and re.fullmatch(r"[0-9a-f]{64}", key)
                and key not in seen, "missing or repeated occurrence")
        seen.add(key)
        start, end, utc = (sample[k] for k in ("start_ns", "end_ns", "utc_ns"))
        require(all(type(t) is int for t in (start, end, utc)) and
                last_end < start < end and end - start <= 30_000_000_000 and utc > last_utc,
                "invalid phase interval")
        last_end, last_utc = end, utc
        current = sample["file"]
        require(type(current) is list and len(current) == 2 and
                all(type(n) is int for n in current) and current[0] >= 0 and current[1] > 0,
                "invalid host file identity")
        if file_id is None:
            file_id = current
        require(current == file_id and sample["data_hex"] == ("" if index < 2 else b"CRE".hex())
                and sample["exited"] is (phase == "retired"), "host observation mismatch")
        if phase in ("pre", "post"):
            other = replay.read_evidence(root / f"observer-{phase}.json", 65536)
            original = replay.read_evidence(root / f"peer-{phase}.json", 65536)
            require(hashlib.sha256(other).hexdigest() == sample["peer_sha256"]
                    and other == original, "observer and producer peer bytes disagree")
        header = record.copy()
        del header["samples"]
        event = sample.copy()
        del event["id"]
        encoded = json.dumps([header, event], separators=(",", ":"), sort_keys=True)
        require(hashlib.sha256(encoded.encode("ascii")).hexdigest() == key,
                "occurrence digest mismatch")
    require(last_end - samples[0]["start_ns"] <= 300_000_000_000, "phase span too long")
    result.update(phases=4, observer_pid=record["observer_pid"], pidfd_exit=True,
                  authorization=record["authorization"],
                  workspace_connection=record["workspace_connection"])
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, required=True)
    for name in ("run-id", "attempt", "checkout", "probe-sha256"):
        parser.add_argument("--" + name, required=True)
    args = parser.parse_args()
    print(json.dumps(verify(args.directory, args.run_id, args.attempt, args.checkout,
                            args.probe_sha256), sort_keys=True))
