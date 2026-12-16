#!/usr/bin/env python3
"""Independent raw-file verifier for R8 QMP same-peer before/after QTest effect.

Operates on retained provider files. Refuses altered envelopes and does not
claim producer authentication, guest execution or hardware fidelity.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import tempfile

EXPECTED = b"CRE"
FILES = ("receipt.json", "qmp-observation.json",
         "qtest-transcript.json", "host-lifecycle.json",
         "peer-pre.json","peer-post.json")

def same_json(a, b):
    """Compare every decoded node independently of the producer's recursion."""
    pending = [(a, b)]
    while pending:
        left, right = pending.pop()
        if type(left) is not type(right):
            return False
        if isinstance(left, dict):
            if left.keys() != right.keys():
                return False
            pending.extend((value, right[key]) for key, value in left.items())
        elif isinstance(left, list):
            if len(left) != len(right):
                return False
            pending.extend(zip(left, right))
        elif left != right:
            return False
    return True


def strict_loads(text):
    def unique_object(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("duplicate evidence key")
        return obj

    def finite_number(token):
        value = float(token)
        if not math.isfinite(value):
            raise ValueError("nonfinite evidence number")
        return value

    return json.loads(text, object_pairs_hook=unique_object, parse_float=finite_number,
                      parse_constant=finite_number)


def read_evidence(path, limit):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"unavailable evidence: {path.name}")
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if not raw or len(raw) > limit:
        raise ValueError(f"invalid evidence size: {path.name}")
    return raw


def load(root, name):
    return strict_loads(read_evidence(root / name, 65536).decode("utf-8"))

def verify(root):
    receipt, qmp, trace, host, pre, post = [load(root, f) for f in FILES]
    actual = read_evidence(root / "debugcon.bin", 128)
    if (not isinstance(receipt, dict) or set(receipt) !=
        {"schema", "scope", "session", "qmp", "qtest", "host", "effect", "peer_pre", "peer_post"} or
        receipt["schema"] != "cre.qemu.bound-joined-io/v1" or
        receipt["scope"] != "PUBLIC_SYNTHETIC_GUESTLESS_Q35" or
        not isinstance(receipt["session"], str) or
        len(receipt["session"]) != 32 or
        any(c not in "0123456789abcdef" for c in receipt["session"])):
        raise ValueError("unrecognized envelope or identity")
    if (not same_json(receipt["qmp"], qmp) or not same_json(receipt["qtest"], trace)
            or not same_json(receipt["host"], host)):
        raise ValueError("original files disagree with receipt")
    if (not isinstance(qmp, dict) or set(qmp) !=
        {"schema", "source", "running", "status", "version", "async_events",
         "guest_effects", "protocol_handshake"} or
        qmp["schema"] != "cre.qmp.observation/v1" or
        qmp["source"] != "qmp-readonly" or qmp["running"] is not False or
        qmp["status"] not in ("prelaunch", "paused") or
        qmp["protocol_handshake"] is not True or qmp["guest_effects"] is not False or
        type(qmp["async_events"]) is not int or
        not 0 <= qmp["async_events"] <= 32 or
        not isinstance(qmp["version"], dict) or
        type(qmp["version"].get("major")) is not int or
        qmp["version"]["major"] < 1):
        raise ValueError("QMP observation not scoped")
    if (not isinstance(host, dict) or set(host) !=
        {"pid", "start_ticks", "binary_sha256", "reaped", "forced_kill",
         "descendants_confirmed_absent", "returncode"} or
        type(host["pid"]) is not int or host["pid"] <= 1 or
        not isinstance(host["start_ticks"], str) or
        not host["start_ticks"].isdigit() or
        not isinstance(host["binary_sha256"], str) or
        len(host["binary_sha256"]) != 64 or
        any(c not in "0123456789abcdef" for c in host["binary_sha256"]) or
        host["reaped"] is not True or host["forced_kill"] is not False or
        host["descendants_confirmed_absent"] is not False or
        type(host["returncode"]) is not int or host["returncode"] not in (0, -15)):
        raise ValueError("host retirement/identity unqualified")
    if not same_json(receipt["peer_pre"], pre) or not same_json(receipt["peer_post"], post):
        raise ValueError("original peer files differ from receipt")
    def check_peer(peer):
        keys = {"schema","peer_pid","peer_uid","peer_gid","process_start_ticks",
                "process_executable_sha256","socket_inode","boot_id","qmp",
                "identity_bound","authorization","workspace_connection",
                "guest_execution","descendant_retirement"}
        if not isinstance(peer,dict) or set(peer)!=keys or (
            peer["schema"]!="cre.qmp.peer-binding/v1" or
            peer["peer_pid"]!=host["pid"] or type(peer["peer_pid"]) is not int or
            type(peer["peer_uid"]) is not int or type(peer["peer_gid"]) is not int or
            not 0 <= peer["peer_uid"] < 2**32 or
            not 0 <= peer["peer_gid"] < 2**32 or
            peer["process_start_ticks"]!=host["start_ticks"] or
            peer["process_executable_sha256"]!=host["binary_sha256"] or
            type(peer["socket_inode"]) is not int or peer["socket_inode"]<=0 or
            not isinstance(peer["boot_id"],str) or len(peer["boot_id"])!=36 or
            not same_json(peer["qmp"], qmp) or peer["identity_bound"] is not True or
            peer["authorization"]!="NOT_ESTABLISHED" or
            peer["workspace_connection"]!="NOT_CONNECTED" or
            peer["guest_execution"]!="NOT_OBSERVED" or
            peer["descendant_retirement"]!="NOT_ESTABLISHED"):
            raise ValueError("peer identity or nonauthorization invalid")
    check_peer(pre)
    check_peer(post)
    if any(pre[key]!=post[key] for key in ("peer_pid","process_start_ticks",
            "process_executable_sha256","socket_inode","boot_id","peer_uid","peer_gid")):
        raise ValueError("pre/post QMP peer incarnation mismatch")
    commands = ["outb 0xea 0x58", "outb 0xe9 0x43",
                "outb 0xe9 0x52", "outb 0xe9 0x45"]
    if (not isinstance(trace, list) or trace !=
        [{"command": c, "reply": "OK"} for c in commands]):
        raise ValueError("QTest causal command order disagrees")
    if (not same_json(receipt["effect"],
        {"port": 233, "wrong_port": 234, "wrong_port_no_effect": True,
         "baseline_length": 0, "bytes_length": 3,
         "bytes_sha256": hashlib.sha256(EXPECTED).hexdigest()}) or actual != EXPECTED):
        raise ValueError("retained original host effect unqualified")
    return {"result": "PASS", "scope": receipt["scope"],
            "qmp_status": qmp["status"], "effect_sha256": hashlib.sha256(actual).hexdigest(),
            "commands": len(trace), "host_reaped": True, "guest_executed": False}

def selftest():
    with tempfile.TemporaryDirectory(prefix="cre-r6-audit-") as tmp:
        root = Path(tmp)
        qmp = {"schema": "cre.qmp.observation/v1", "source": "qmp-readonly",
               "running": False, "status": "prelaunch",
               "version": {"major": 8, "minor": 2, "micro": 2},
               "async_events": 0, "guest_effects": False, "protocol_handshake": True}
        host = {"pid": 42, "start_ticks": "123", "binary_sha256": "a"*64,
                "reaped": True, "forced_kill": False,
                "descendants_confirmed_absent": False, "returncode": 0}
        trace = [{"command": c, "reply": "OK"} for c in
                 ["outb 0xea 0x58", "outb 0xe9 0x43",
                  "outb 0xe9 0x52", "outb 0xe9 0x45"]]
        peer={"schema":"cre.qmp.peer-binding/v1","peer_pid":host["pid"],
              "peer_uid":1001,"peer_gid":1001,"process_start_ticks":host["start_ticks"],
              "process_executable_sha256":host["binary_sha256"],"socket_inode":18,
              "boot_id":"00000000-0000-0000-0000-000000000000","qmp":qmp,
              "identity_bound":True,"authorization":"NOT_ESTABLISHED",
              "workspace_connection":"NOT_CONNECTED","guest_execution":"NOT_OBSERVED",
              "descendant_retirement":"NOT_ESTABLISHED"}
        receipt = {"schema": "cre.qemu.bound-joined-io/v1",
                   "scope": "PUBLIC_SYNTHETIC_GUESTLESS_Q35", "session": "a"*32,
                   "qmp": qmp, "qtest": trace, "host": host,
                   "peer_pre":peer, "peer_post":dict(peer),
                   "effect": {"port": 233, "wrong_port": 234,
                              "wrong_port_no_effect": True, "baseline_length": 0,
                              "bytes_length": 3,
                              "bytes_sha256": hashlib.sha256(EXPECTED).hexdigest()}}
        originals = dict(zip(FILES, [receipt, qmp, trace, host, peer, dict(peer)]))
        def write(raw=EXPECTED, sources=None):
            for name, value in (sources or originals).items():
                (root/name).write_text(json.dumps(value))
            (root/"debugcon.bin").write_bytes(raw)
        write()
        if verify(root)["result"] != "PASS":
            raise AssertionError("independent oracle failed positive control")
        failures = 0
        for changes in [
            {"qmp-observation.json": {**qmp, "running": True}},
            {"qmp-observation.json": {**qmp, "guest_effects": True}},
            {"qmp-observation.json": {**qmp, "protocol_handshake": False}},
            {"qmp-observation.json": {**qmp, "status": "running"}},
            {"host-lifecycle.json": {**host, "reaped": False}},
            {"host-lifecycle.json": {**host, "forced_kill": True}},
            {"host-lifecycle.json": {**host, "start_ticks": ""}},
            {"host-lifecycle.json": {**host, "binary_sha256": "bad"}},
            {"qtest-transcript.json": trace[:-1]},
            {"receipt.json": {**receipt, "scope": "actual-target"}},
            {"peer-pre.json": {**peer, "peer_pid": 999999}},
            {"peer-pre.json": {**peer, "authorization": "ACCEPTED"}},
            {"peer-post.json": {**peer, "socket_inode": 19}},
            {"peer-post.json": {**peer, "process_start_ticks": "1"}},
            {"peer-post.json": {**peer, "process_executable_sha256": "f"*64}},
            {"peer-post.json": {**peer, "workspace_connection":"CONNECTED"}},
            {"peer-post.json": {**peer, "guest_execution":"EXECUTED"}},
            {"peer-post.json": {**peer, "boot_id":"11111111-1111-1111-1111-111111111111"}},
            {"peer-post.json": {**peer, "peer_uid":0}}]:
            write(sources={**originals, **changes})
            try:
                verify(root)
            except ValueError:
                failures += 1
            else:
                raise AssertionError("independent oracle accepted forged evidence")
        for raw in (b"CRF", b"", b"CRECRE"):
            write(raw=raw)
            try:
                verify(root)
            except ValueError:
                failures += 1
            else:
                raise AssertionError("independent oracle accepted wrong host bytes")
        if failures != 22:
            raise AssertionError("incomplete independent negative controls")
        print(json.dumps({"result": "PASS", "independent_negative_refusals": failures}, sort_keys=True))

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("selftest", "verify"))
    parser.add_argument("--directory", type=Path, default=Path("out/cre-qmp-joined"))
    args = parser.parse_args()
    if args.action == "selftest":
        selftest()
    else:
        print(json.dumps(verify(args.directory), sort_keys=True))

if __name__ == "__main__":
    main()
