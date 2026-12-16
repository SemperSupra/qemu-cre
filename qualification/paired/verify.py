"""Offline verifier for one fixed synthetic paired-fault investigation panel."""
import argparse
import hashlib
from itertools import combinations, product
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "investigation"))
from replay import data, load, require, same


# Ordered masks for load, addition, encoding, emission and absent output.
MASKS = (
    "0000000000", "8080000000", "0004040000", "0000101000", "0000002000",
    "0002000000", "0100000800", "0000000000", "8080000000", "8080000000",
    "0000000000", "0000000001", "0000000000",
)
INPUTS = {1: (19, 42), 2: (241, 39)}
RECORDS = {"before.json", "after.json", "lifecycle.json", "control.json",
           "memory.bin", "port.bin", "stderr.txt", "assessment.json"}


def model(a, b, masks):
    x, y, z, w, omitted = masks
    loaded = a ^ x
    total = ((loaded + b) & 255) ^ y
    encoded = total ^ 0x5a ^ z
    emitted = None if omitted else encoded ^ w
    return {"LOAD": [loaded, b], "ADD": total, "ENCODE": encoded, "OUTPUT": emitted}


def hypotheses(a, b):
    # Enumerate independently of the intervention schedule and the diagnostic rule.
    # Only the earliest divergence needs to be identifiable.
    stages = ("LOAD", "ADD", "ENCODE", "OUTPUT")
    for count in range(3):
        for changed in combinations(range(4), count):
            for bits in product(range(8), repeat=count):
                masks = [0] * 5
                for index, bit in zip(changed, bits):
                    masks[index] = 1 << bit
                yield (stages[changed[0]] if changed else "CLEAN"), model(a, b, masks)
    yield "INSUFFICIENT", model(a, b, (0, 0, 0, 0, 1))


def assessment(a, b, actual, budget, withheld, universe):
    output = actual["OUTPUT"]
    # Reconstruct the permitted request sequence, including any denied request.
    path = []
    if output is not None:
        ideal = (a + b) % 256
        if actual["ADD"] != ideal:
            path = ["ADD", "LOAD"]
        else:
            path = ["ADD", "ENCODE"]
            if actual["ENCODE"] == output == (ideal ^ 90):
                path.append("LOAD")
    observations = [{"stage": s, "value": None if s == withheld else actual[s]}
                    for s in path[:budget]]
    visible = {"OUTPUT": output}
    for item in observations:
        if item["value"] is not None:
            visible[item["stage"]] = item["value"]
    compatible = {label for label, sample in universe
                  if all(sample[stage] == value for stage, value in visible.items())}
    require(compatible, "no feasible observation history")
    if len(compatible) == 1:
        decision = next(iter(compatible))
    else:
        require(compatible == {"CLEAN", "LOAD"} and "LOAD" not in visible,
                "unexpected ambiguity")
        decision = "UNRESOLVED"
    return dict(inputs=[a, b], output=output, budget=budget,
                observations=observations, decision=decision)


def check_trace(trace):
    require(type(trace) is list and len(trace) == 13 and "QMP" in trace[0], "bad control trace")
    events = [(i, item["event"]) for i, item in enumerate(trace) if "event" in item]
    require([name for _, name in events] == ["RESUME", "STOP"], "missing or reordered events")
    exchanges = [(i, item) for i, item in enumerate(trace[1:], 1) if "event" not in item]
    require(len(exchanges) == 10, "missing command or reply")
    for i, cmd in enumerate(("qmp_capabilities", "query-status", "cont", "stop", "query-status")):
        (position, request), (_, reply) = exchanges[2*i:2*i+2]
        require(same(request, {"execute": cmd, "id": str(position)}) and
                set(reply) == {"id", "return"} and reply["id"] == request["id"],
                "bad command order or reply")
        if cmd == "query-status":
            state = "prelaunch" if i == 1 else "paused"
            require(reply["return"]["status"] == state and reply["return"]["running"] is False,
                    "status drift")
        else:
            require(reply["return"] == {}, "unexpected control result")
    require(exchanges[4][0] < events[0][0] < events[1][0] and
            exchanges[6][0] < events[1][0] < exchanges[-1][0], "misplaced control event")


def check_host(folder, binary):
    host = load(folder / "lifecycle.json")
    require(host["pidfd_exit"] is True and host["descendants_verified"] is False
            and type(host["pid"]) is int and host["pid"] > 1
            and type(host["returncode"]) is int and host["returncode"] in (0, -15)
            and type(host["elapsed_ns"]) is int and host["elapsed_ns"] > 0
            and host["executable"] == binary, "retirement mismatch")
    before, after = [load(folder / name) for name in ("before.json", "after.json")]
    keys = ("boot_id", "peer_pid", "process_start_ticks", "process_executable_sha256",
            "socket_inode", "peer_uid", "peer_gid")
    require(same([before[k] for k in keys], [after[k] for k in keys]), "identity drift")
    for peer, state in ((before, "prelaunch"), (after, "paused")):
        require(peer["schema"] == "cre.qmp.peer-binding/v1" and
                peer["identity_bound"] is True and same(peer["peer_pid"], host["pid"]) and
                type(peer["socket_inode"]) is int and peer["socket_inode"] > 0 and
                peer["process_start_ticks"] == host["start_ticks"] and
                peer["process_executable_sha256"] == binary and
                peer["qmp"]["status"] == state and peer["qmp"]["running"] is False and
                peer["authorization"] == "NOT_ESTABLISHED" and
                peer["workspace_connection"] == "NOT_CONNECTED" and
                peer["descendant_retirement"] == "NOT_ESTABLISHED", "peer mismatch")
    check_trace(load(folder / "control.json"))
    return tuple(before[k] for k in keys[:3])


def grade(root, run, attempt, checkout, seed):
    require(type(seed) is int and seed in INPUTS, "unsupported seed")
    root = Path(root)
    require(not root.is_symlink() and {p.name for p in root.iterdir()} ==
            {"summary.json", "fixture.bin"} | {f"case-{i}" for i in range(len(MASKS))},
            "partial or unexpected panel")
    info = load(root / "summary.json")
    require(info["schema"] == "cre.paired/v1" and info["run"] == run and
            info["attempt"] == attempt and info["checkout"] == checkout and
            same(info["seed"], seed) and info["workspace_connection"] == "NOT_CONNECTED" and
            info["authorization"] == "NOT_ESTABLISHED", "provider or authority mismatch")
    require(info["rom"] == hashlib.sha256(data(root / "fixture.bin")).hexdigest()
            == "9dd0a38faea7b13b8874d594f939d949ea6b17aa228b51e6f65a5397194b0f68"
            and info["rule"] == hashlib.sha256(data(HERE / "rule.py")).hexdigest()
            and all(re.fullmatch("[0-9a-f]{64}", info[key]) for key in ("binary", "probe")),
            "ROM, binary, probe or rule drift")
    require(type(info["trials"]) is list and len(info["trials"]) == len(MASKS), "missing trial")
    a, b = INPUTS[seed]
    universe = list(hypotheses(a, b))
    require(len(universe) == 418, "incomplete hypothesis space")
    incarnations, decisions = set(), []
    for i, row in enumerate(info["trials"]):
        folder = root / f"case-{i}"
        require(not folder.is_symlink() and folder.is_dir() and
                {f.name for f in folder.iterdir()} == RECORDS, "unexpected case records")
        data(folder / "stderr.txt")
        masks = bytes.fromhex(MASKS[i])
        budget = 3 if i in (0, 1, 9, 10, 12) else 2
        withheld = "LOAD" if i in (9, 10) else None
        actual = model(a, b, masks)
        memory = bytes([*actual["LOAD"], actual["ADD"], actual["ENCODE"], 0xa5])
        port = b"" if actual["OUTPUT"] is None else bytes([actual["OUTPUT"]])
        require(data(folder / "memory.bin") == memory and data(folder / "port.bin") == port,
                "raw evidence mismatch")
        expected = assessment(a, b, actual, budget, withheld, universe)
        require(same(load(folder / "assessment.json"), expected), "request history or decision mismatch")
        decision = expected["decision"]
        require(same(row, dict(case=folder.name, intervention=(bytes([a, b]) + masks).hex(),
                               budget=budget, withheld=withheld, observed=decision)),
                "intervention, budget, withholding or verdict drift")
        decisions.append(decision)
        incarnations.add(check_host(folder, info["binary"]))
    require(len(incarnations) == len(MASKS), "repeated process incarnation")
    return dict(result="PASS", seed=seed, trials=len(decisions), hypotheses=len(universe),
                diagnosed=sum(label in ("LOAD", "ADD", "ENCODE", "OUTPUT") for label in decisions),
                clean=decisions.count("CLEAN"), unresolved=decisions.count("UNRESOLVED"),
                insufficient=decisions.count("INSUFFICIENT"), immediate_exits=len(incarnations))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--seed", type=int, choices=[1, 2], required=True)
    for name in ("run", "attempt", "checkout"):
        parser.add_argument("--" + name, required=True)
    args = parser.parse_args()
    print(json.dumps(grade(args.directory, args.run, args.attempt, args.checkout, args.seed)))
