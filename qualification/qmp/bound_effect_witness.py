#!/usr/bin/env python3
"""R8 guestless QEMU: process-bound QMP before/after QTest host effect.

No guest media, guest instructions, networking, physical device, or real-target
actuation. Two QEMU protocols are not independent hardware observers.
"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import time

SCHEMA = "cre.qemu.bound-joined-io/v1"
EXPECTED = b"CRE"
WRONG = "outb 0xea 0x58"
COMMANDS = [WRONG] + [f"outb 0xe9 {byte:#x}" for byte in EXPECTED]

def sha(b):
    return hashlib.sha256(b).hexdigest()

def proc_ticks(pid):
    raw = Path(f"/proc/{pid}/stat").read_text()
    return raw[raw.rfind(")") + 2:].split()[19]

def raw_bytes(p):
    return p.read_bytes() if p.exists() else b""

def wait_socket(path, process):
    end = time.monotonic() + 15
    while time.monotonic() < end:
        if path.is_socket():
            return
        if process.poll() is not None:
            raise RuntimeError("QEMU exited before socket startup")
        time.sleep(.025)
    raise RuntimeError("QEMU socket timeout")

def wait_effect(path, expected):
    end = time.monotonic() + 2
    while time.monotonic() < end:
        if raw_bytes(path) == expected:
            return
        time.sleep(.025)
    raise RuntimeError("host effect missing or incorrect")

def send_qtest(sock, command):
    sock.sendall((command + "\n").encode("ascii"))
    for _ in range(24):
        buf = bytearray()
        while len(buf) < 1024:
            b = sock.recv(1)
            if not b:
                raise RuntimeError("QTest unexpected EOF")
            if b == b"\n":
                break
            buf.extend(b)
        else:
            raise RuntimeError("QTest oversized reply")
        reply = buf.decode("ascii")
        if reply.startswith("IRQ "):
            continue
        if reply != "OK":
            raise RuntimeError("QTest command refused: " + reply[:100])
        return {"command": command, "reply": reply}
    raise RuntimeError("QTest event bound exceeded")

def same_json(a, b):
    """Match decoded types as well as values. False, 0 and 0.0 are distinct."""
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(same_json(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(same_json(x, y) for x, y in zip(a, b))
    return a == b


def strict_loads(text):
    def unique_object(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise ValueError("duplicate evidence key")
            obj[key] = value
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


def validate_peer(peer, host, qmp):
    expected = {"schema","peer_pid","peer_uid","peer_gid","process_start_ticks",
                "process_executable_sha256","socket_inode","boot_id","qmp",
                "identity_bound","authorization","workspace_connection",
                "guest_execution","descendant_retirement"}
    if not isinstance(peer,dict) or set(peer) != expected:
        raise ValueError("peer binding schema mismatch")
    if (peer["schema"]!="cre.qmp.peer-binding/v1" or
        peer["identity_bound"] is not True or
        type(peer["peer_pid"]) is not int or peer["peer_pid"] != host["pid"] or
        type(peer["peer_uid"]) is not int or type(peer["peer_gid"]) is not int or
        not 0 <= peer["peer_uid"] < 2**32 or
        not 0 <= peer["peer_gid"] < 2**32 or
        peer["process_start_ticks"] != host["start_ticks"] or
        peer["process_executable_sha256"] != host["binary_sha256"] or
        type(peer["socket_inode"]) is not int or peer["socket_inode"]<=0 or
        not isinstance(peer["boot_id"],str) or len(peer["boot_id"])!=36 or
        peer["authorization"]!="NOT_ESTABLISHED" or
        peer["workspace_connection"]!="NOT_CONNECTED" or
        peer["guest_execution"]!="NOT_OBSERVED" or
        peer["descendant_retirement"]!="NOT_ESTABLISHED" or not same_json(peer["qmp"], qmp)):
        raise ValueError("identity not bound to exact host and raw QMP observation")

def probe_peer(qmp_path, host):
    # The subprocess cannot authorize any effect; it reads an existing socket.
    command = ["go","run","./cmd/crebind","-socket",str(qmp_path),
               "-pid",str(host["pid"]),"-start-ticks",host["start_ticks"],
               "-exe-sha256",host["binary_sha256"],"-timeout","8s"]
    result = subprocess.run(command,
        cwd=Path(__file__).resolve().parents[2],capture_output=True,
        timeout=120, check=True)
    raw = result.stdout
    if not raw or len(raw) > 65536:
        raise ValueError("invalid peer stdout size")
    return strict_loads(raw.decode("utf-8")), raw

def validate(receipt, qmp, trace, host, effect):
    if (not isinstance(receipt, dict) or set(receipt) !=
        {"schema", "scope", "session", "qmp", "qtest", "host", "effect", "peer_pre", "peer_post"}
        or receipt["schema"] != SCHEMA or
        receipt["scope"] != "PUBLIC_SYNTHETIC_GUESTLESS_Q35"):
        raise ValueError("unrecognized receipt")
    if (not same_json(receipt["qmp"], qmp) or not same_json(receipt["qtest"], trace)
            or not same_json(receipt["host"], host)):
        raise ValueError("raw evidence binding mismatch")
    if (not isinstance(receipt["session"], str) or len(receipt["session"]) != 32
        or any(c not in "0123456789abcdef" for c in receipt["session"])):
        raise ValueError("invalid session")
    if (not isinstance(qmp, dict) or set(qmp) !=
        {"schema", "source", "running", "status", "version", "async_events",
         "guest_effects", "protocol_handshake"} or
        qmp["schema"] != "cre.qmp.observation/v1" or qmp["source"] != "qmp-readonly" or
        qmp["running"] is not False or qmp["status"] not in ("prelaunch", "paused") or
        qmp["guest_effects"] is not False or qmp["protocol_handshake"] is not True or
        type(qmp["async_events"]) is not int or not 0 <= qmp["async_events"] <= 32 or
        not isinstance(qmp["version"], dict) or
        type(qmp["version"].get("major")) is not int or qmp["version"]["major"] < 1):
        raise ValueError("not a bounded QMP read-only witness")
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
        raise ValueError("host process ownership/retirement unqualified")
    pre, post = receipt["peer_pre"],receipt["peer_post"]
    validate_peer(pre,host,qmp)
    validate_peer(post,host,qmp)
    if (pre["socket_inode"]!=post["socket_inode"] or
        pre["boot_id"]!=post["boot_id"] or
        pre["peer_uid"]!=post["peer_uid"] or
        pre["peer_gid"]!=post["peer_gid"]):
        raise ValueError("QMP process or socket incarnation drifted across effect")
    if (trace != [{"command": c, "reply": "OK"} for c in COMMANDS] or
        effect != EXPECTED or
        not same_json(receipt["effect"], {
            "port": 233, "wrong_port": 234, "wrong_port_no_effect": True,
            "baseline_length": 0, "bytes_length": 3, "bytes_sha256": sha(EXPECTED)})):
        raise ValueError("QTest I/O and independently read host bytes disagree")

def oracle_selftest():
    qmp = {"schema": "cre.qmp.observation/v1", "source": "qmp-readonly",
           "running": False, "status": "prelaunch",
           "version": {"major": 8, "minor": 2, "micro": 2},
           "async_events": 0, "guest_effects": False, "protocol_handshake": True}
    host = {"pid": 42, "start_ticks": "123", "binary_sha256": "a"*64,
            "reaped": True, "forced_kill": False,
            "descendants_confirmed_absent": False, "returncode": -15}
    trace = [{"command": c, "reply": "OK"} for c in COMMANDS]
    peer = {"schema":"cre.qmp.peer-binding/v1","peer_pid":host["pid"],
            "peer_uid":1001,"peer_gid":1001,"process_start_ticks":host["start_ticks"],
            "process_executable_sha256":host["binary_sha256"],"socket_inode":18,
            "boot_id":"00000000-0000-0000-0000-000000000000","qmp":qmp,
            "identity_bound":True,"authorization":"NOT_ESTABLISHED",
            "workspace_connection":"NOT_CONNECTED","guest_execution":"NOT_OBSERVED",
            "descendant_retirement":"NOT_ESTABLISHED"}
    base = {"schema": SCHEMA, "scope": "PUBLIC_SYNTHETIC_GUESTLESS_Q35",
            "session": "a"*32, "qmp": qmp, "qtest": trace, "host": host,
            "peer_pre":peer, "peer_post":dict(peer),
            "effect": {"port": 233, "wrong_port": 234,
                       "wrong_port_no_effect": True, "baseline_length": 0,
                       "bytes_length": 3, "bytes_sha256": sha(EXPECTED)}}
    validate(base, qmp, trace, host, EXPECTED)
    import copy
    negatives = []
    for field, altered in [
        ("schema", "wrong"), ("scope", "actual-target"), ("session", "x")]:
        b = copy.deepcopy(base); b[field] = altered; negatives.append(b)
    for field, altered in [
        ("running", True), ("status", "running"), ("guest_effects", True),
        ("protocol_handshake", False), ("source", "target-reported")]:
        b = copy.deepcopy(base); b["qmp"][field] = altered; negatives.append(b)
    for field, altered in [
        ("pid", 0), ("start_ticks", ""), ("binary_sha256", "bad"),
        ("reaped", False), ("forced_kill", True),
        ("descendants_confirmed_absent", True)]:
        b = copy.deepcopy(base); b["host"][field] = altered; negatives.append(b)
    for field, altered in [("wrong_port_no_effect", False), ("bytes_sha256", "0"*64)]:
        b = copy.deepcopy(base); b["effect"][field] = altered; negatives.append(b)
    for where, key, wrong in [
        ("peer_pre","identity_bound",False),
        ("peer_pre","peer_pid",999999),
        ("peer_post","socket_inode",19),
        ("peer_post","process_executable_sha256","f"*64),
        ("peer_post","process_start_ticks","4"),
        ("peer_post","authorization","ACCEPTED"),
        ("peer_post","workspace_connection","CONNECTED"),
        ("peer_post","guest_execution","EXECUTED"),
        ("peer_post","peer_uid",987),
        ("peer_post","boot_id","11111111-1111-1111-1111-111111111111")]:
        b=copy.deepcopy(base); b[where][key]=wrong; negatives.append(b)
    b = copy.deepcopy(base); b["qtest"].pop(); negatives.append(b)
    b = copy.deepcopy(base); b["qtest"][1]["reply"] = "ERR"; negatives.append(b)
    for n, b in enumerate(negatives):
        try:
            validate(b, b["qmp"], b["qtest"], b["host"], EXPECTED)
        except ValueError:
            continue
        raise AssertionError(f"forgery accepted: {n}")
    for false_bytes in (b"CRF", b"", b"CRECRE"):
        try:
            validate(base, qmp, trace, host, false_bytes)
        except ValueError:
            continue
        raise AssertionError("incorrect host effect accepted")
    print(json.dumps({"result": "PASS", "offline_positive": 1,
                      "forged_receipts_refused": len(negatives)+3}, sort_keys=True))

def run_native(out, observer_probe=None):
    from phase_observer import observe

    binary = shutil.which("qemu-system-x86_64")
    if not binary:
        raise RuntimeError("qemu-system-x86_64 missing")
    binary = str(Path(binary).resolve())
    binary_digest = sha(Path(binary).read_bytes())
    out.mkdir(parents=True, exist_ok=True)
    session = os.urandom(16).hex()
    with tempfile.TemporaryDirectory(prefix="cre-r6-joined-") as tmp:
        root = Path(tmp)
        qtest = root / "qtest.sock"
        qmp = root / "qmp.sock"
        debugcon = root / "debugcon.bin"
        cmd = [binary, "-machine", "q35", "-accel", "tcg", "-m", "128M",
               "-nodefaults", "-S", "-display", "none", "-monitor", "none",
               "-serial", "none", "-nic", "none",
               "-qtest", f"unix:path={qtest},server=on,wait=off",
               "-qmp", f"unix:{qmp},server=on,wait=off",
               "-chardev", f"file,id=credbg,path={debugcon}",
               "-device", "isa-debugcon,iobase=0xe9,chardev=credbg"]
        with (out/"qemu-stdout.txt").open("wb") as stdout, (out/"qemu-stderr.txt").open("wb") as stderr:
            process = subprocess.Popen(cmd, stdin=subprocess.DEVNULL,
                                       stdout=stdout, stderr=stderr)
            host = {"pid": process.pid, "start_ticks": "",
                    "binary_sha256": binary_digest,
                    "reaped": False, "forced_kill": False,
                    "descendants_confirmed_absent": False, "returncode": None}
            trace = []
            try:
                host["start_ticks"] = proc_ticks(process.pid)
                wait_socket(qtest, process)
                wait_socket(qmp, process)
                with observe(observer_probe, root, out, process.pid, session) as barrier:
                    if raw_bytes(debugcon):
                        raise RuntimeError("nonempty pre-stimulus baseline")
                    # Each read-only QMP observation is bound to the exact peer's
                    # PID/incarnation/executable and socket inode on that SAME channel.
                    peer_pre, peer_pre_raw = probe_peer(qmp, host)
                    qmp_result = peer_pre["qmp"]
                    validate_peer(peer_pre,host,qmp_result)
                    (out/"qmp-observation.json").write_text(json.dumps(qmp_result, sort_keys=True, indent=2)+"\n")
                    barrier("pre")
                    with socket.socket(socket.AF_UNIX) as sock:
                        sock.settimeout(8)
                        sock.connect(str(qtest))
                        trace.append(send_qtest(sock, WRONG))
                        time.sleep(.1)
                        if raw_bytes(debugcon):
                            raise RuntimeError("negative wrong-port stimulation produced effect")
                        barrier("wrong-port")
                        for i, command in enumerate(COMMANDS[1:], 1):
                            trace.append(send_qtest(sock, command))
                            wait_effect(debugcon, EXPECTED[:i])
                        # Keep QTest open through child exit. Closing the client first
                        # can produce two CLOSED events in QEMU 8.2.2's trace.
                        peer_post, peer_post_raw = probe_peer(qmp, host)
                        validate_peer(peer_post,host,qmp_result)
                        if peer_pre["socket_inode"]!=peer_post["socket_inode"]:
                            raise RuntimeError("socket replaced during QTest effect")
                        if peer_pre["boot_id"]!=peer_post["boot_id"]:
                            raise RuntimeError("host reboot during experiment")
                        if proc_ticks(process.pid) != host["start_ticks"]:
                            raise RuntimeError("QEMU process incarnation changed")
                        barrier("post")
                        process.terminate()  # only this Popen-owned process
                        host["returncode"] = process.wait(timeout=10)
                        host["reaped"] = True
                        if host["returncode"] not in (0, -15):
                            raise RuntimeError("unexpected host process exit")
                    barrier("retired")
                actual = raw_bytes(debugcon)
                receipt = {"schema": SCHEMA, "scope": "PUBLIC_SYNTHETIC_GUESTLESS_Q35",
                           "session": session, "qmp": qmp_result,
                           "peer_pre":peer_pre, "peer_post":peer_post,
                           "qtest": trace, "host": host,
                           "effect": {"port": 233, "wrong_port": 234,
                                      "wrong_port_no_effect": True,
                                      "baseline_length": 0,
                                      "bytes_length": len(EXPECTED),
                                      "bytes_sha256": sha(EXPECTED)}}
                validate(receipt, qmp_result, trace, host, actual)
                (out/"peer-pre.json").write_bytes(peer_pre_raw)
                (out/"peer-post.json").write_bytes(peer_post_raw)
                (out/"debugcon.bin").write_bytes(actual)
                (out/"qtest-transcript.json").write_text(json.dumps(trace, sort_keys=True, indent=2)+"\n")
                (out/"host-lifecycle.json").write_text(json.dumps(host, sort_keys=True, indent=2)+"\n")
                (out/"receipt.json").write_text(json.dumps(receipt, sort_keys=True, indent=2)+"\n")
                print(json.dumps({"result": "PASS", "scope": receipt["scope"],
                    "qemu_binary_sha256": host["binary_sha256"],
                    "effect_sha256": sha(actual), "guest_executed": False,
                    "host_reaped": True}, sort_keys=True))
            except BaseException as e:
                (out/"first-failure.json").write_text(json.dumps({
                    "type": type(e).__name__, "detail": str(e)[:800],
                    "completed_commands": trace}, sort_keys=True, indent=2)+"\n")
                raise
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=5)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("selftest", "native", "verify"))
    parser.add_argument("--out", type=Path, default=Path("out/cre-qmp-joined"))
    parser.add_argument("--observer-probe", type=Path, help="prebuilt crebind for native host observation")
    args = parser.parse_args()
    if args.action == "selftest":
        oracle_selftest()
    elif args.action == "native":
        run_native(args.out, args.observer_probe)
    else:
        p = args.out
        def load(name):
            return strict_loads(read_evidence(p / name, 65536).decode("utf-8"))

        receipt = load("receipt.json")
        qmp = load("qmp-observation.json")
        host = load("host-lifecycle.json")
        trace = load("qtest-transcript.json")
        pre = load("peer-pre.json")
        post = load("peer-post.json")
        actual = read_evidence(p / "debugcon.bin", 128)
        validate(receipt, qmp, trace, host, actual)
        if not same_json(receipt["peer_pre"], pre) or not same_json(receipt["peer_post"], post):
            raise ValueError("raw peer observations do not match receipt")
        print(json.dumps({"result": "PASS", "scope": receipt["scope"],
                          "original_bytes_sha256": sha(actual)}, sort_keys=True))

if __name__ == "__main__":
    main()
