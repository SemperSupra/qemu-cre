"""Independent offline grader for one fixed seven-guest investigation panel."""
import argparse
import hashlib
import json
from pathlib import Path
import sys


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate field")
    return obj


def data(path):
    require(not path.is_symlink() and path.is_file(), "missing or linked record")
    with path.open("rb") as f:
        raw = f.read(65537)
    require(len(raw) <= 65536, "oversize record")
    return raw


def load(path):
    return json.loads(data(path).decode("utf-8"), object_pairs_hook=unique)


def same(a, b):
    return json.dumps(a, sort_keys=True, allow_nan=False) == json.dumps(b, sort_keys=True, allow_nan=False)


def grade(root, run, attempt, checkout, seed):
    info = load(root / "summary.json")
    require(info["schema"] == "cre.investigation/v1" and info["run"] == run and
            info["attempt"] == attempt and info["checkout"] == checkout and
            same(info["seed"], seed) and info["workspace_connection"] == "NOT_CONNECTED" and
            info["authorization"] == "NOT_ESTABLISHED", "provider or authority mismatch")
    require(not (root / "failure.json").exists(), "partial result")
    require(info["rom"] == hashlib.sha256(data(root / "fixture.bin")).hexdigest()
            and info["rule"] == hashlib.sha256(data(Path(__file__).with_name("diagnose.py"))).hexdigest(),
            "ROM or rule drift")
    require(len(info["trials"]) == 7, "missing trial")
    incarnations, labels = set(), []
    for index, row in enumerate(info["trials"]):
        require(row["case"] == f"case-{index}", "case order")
        folder = root / row["case"]
        control = bytes.fromhex(row["intervention"])
        require(len(control) == 7 and control[:2] == {1: b"\x07\x05", 2: b"\xfa\x16"}[seed],
                "unexpected input")
        a, b, x, y, z, w, missing = control
        require(sum(v.bit_count() for v in control[2:]) <= 1, "not a single intervention")
        label = next((name for name, value in zip(
            ["LOAD", "ADD", "ENCODE", "OUTPUT", "INSUFFICIENT"], control[2:]) if value), "CLEAN")
        labels.append(label)
        loaded = a ^ x
        summed = ((loaded + b) & 255) ^ y
        encoded = summed ^ 90 ^ z
        emitted = b"" if missing else bytes([encoded ^ w])
        require(data(folder / "memory.bin") == bytes([loaded, b, summed, encoded, 165]) and
                data(folder / "port.bin") == emitted, "raw evidence mismatch")
        sample = dict(schema="cre.sample/v1", inputs=[a, b], loaded=[loaded, b], sum=summed,
                      encoded=encoded, output=None if missing else emitted[0])
        require(same(load(folder / "sample.json"), sample), "diagnostic input mismatch")
        answer = load(folder / "diagnosis.json")
        require(answer["schema"] == "cre.diagnosis/v1" and
                row["expected"] == row["observed"] == answer["diagnosis"] == label,
                "incorrect classification")
        ideal = (a + b) & 255
        stage = label if label in ("LOAD", "ADD", "ENCODE") else "OUTPUT"
        wanted = {"LOAD": [a, b], "ADD": ideal, "ENCODE": ideal ^ 90, "OUTPUT": ideal ^ 90}
        seen = {"LOAD": [loaded, b], "ADD": summed, "ENCODE": encoded, "OUTPUT": sample["output"]}
        require(answer["stage"] == stage and same(answer["expected"], wanted[stage]) and
                same(answer["observed"], seen[stage]) and "CAUSE_UNVERIFIED" in answer["limitations"],
                "incorrect rationale")
        host = load(folder / "lifecycle.json")
        require(host["pidfd_exit"] is True and host["descendants_verified"] is False
                and type(host["returncode"]) is int and host["returncode"] in (0, -15)
                and host["executable"] == info["binary"], "retirement mismatch")
        before, after = [load(folder / (k + ".json")) for k in ("before", "after")]
        keys = ("boot_id", "peer_pid", "process_start_ticks", "process_executable_sha256", "socket_inode")
        require(same([before[k] for k in keys], [after[k] for k in keys]), "identity drift")
        for peer, state in ((before, "prelaunch"), (after, "paused")):
            require(peer["identity_bound"] is True and peer["peer_pid"] == host["pid"] and
                    peer["process_start_ticks"] == host["start_ticks"] and
                    peer["process_executable_sha256"] == info["binary"] and
                    peer["qmp"]["status"] == state and peer["qmp"]["running"] is False
                    and peer["authorization"] == "NOT_ESTABLISHED"
                    and peer["workspace_connection"] == "NOT_CONNECTED", "peer mismatch")
        incarnations.add(tuple(before[k] for k in keys[:3]))
        trace = load(folder / "control.json")
        exchanges = [item for item in trace[1:] if "event" not in item]
        require("QMP" in trace[0] and len(exchanges) == 10, "bad control trace")
        for i, command in enumerate(("qmp_capabilities", "query-status", "cont", "stop", "query-status")):
            req, resp = exchanges[2*i:2*i+2]
            require(req["execute"] == command and resp["id"] == req["id"] and "return" in resp,
                    "bad command order")
            if i in (1, 4):
                require(resp["return"]["status"] == ("prelaunch" if i == 1 else "paused"),
                        "status drift")
    require(len(incarnations) == 7 and labels[0] == labels[-1] == "CLEAN" and
            sorted(labels[1:-1]) == ["ADD", "ENCODE", "INSUFFICIENT", "LOAD", "OUTPUT"],
            "incomplete controls")
    return dict(result="PASS", diagnosed=4, clean=2, abstentions=1, immediate_exits=7, seed=seed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--seed", type=int, choices=[1, 2], required=True)
    for name in ("run", "attempt", "checkout"):
        parser.add_argument("--" + name, required=True)
    args = parser.parse_args()
    print(json.dumps(grade(args.directory, args.run, args.attempt, args.checkout, args.seed)))
