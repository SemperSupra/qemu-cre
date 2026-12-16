"""Offline file and subprocess regression tests for the guestless R8 fixture."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

# Also run as an isolated script with python3 -I.
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import bound_effect_witness as producer
import verify_bound_effect as verifier


def fixture(uid=1001, gid=1001):
    qmp = dict(schema="cre.qmp.observation/v1", source="qmp-readonly", running=False,
               status="prelaunch", version=dict(major=8, minor=2, micro=2),
               async_events=0, guest_effects=False, protocol_handshake=True)
    host = dict(pid=42, start_ticks="123", binary_sha256="a" * 64, reaped=True,
                forced_kill=False, descendants_confirmed_absent=False, returncode=-15)
    peer = dict(schema="cre.qmp.peer-binding/v1", peer_pid=42, peer_uid=uid,
                peer_gid=gid, process_start_ticks="123", process_executable_sha256="a" * 64,
                socket_inode=18, boot_id="00000000-0000-0000-0000-000000000000",
                qmp=qmp, identity_bound=True, authorization="NOT_ESTABLISHED",
                workspace_connection="NOT_CONNECTED", guest_execution="NOT_OBSERVED",
                descendant_retirement="NOT_ESTABLISHED")
    trace = [dict(command=c, reply="OK") for c in
             ("outb 0xea 0x58", "outb 0xe9 0x43", "outb 0xe9 0x52", "outb 0xe9 0x45")]
    effect = dict(port=233, wrong_port=234, wrong_port_no_effect=True, baseline_length=0,
                  bytes_length=3, bytes_sha256=hashlib.sha256(b"CRE").hexdigest())
    receipt = dict(schema="cre.qemu.bound-joined-io/v1", scope="PUBLIC_SYNTHETIC_GUESTLESS_Q35",
                   session="a" * 32, qmp=qmp, qtest=trace, host=host, peer_pre=peer,
                   peer_post=peer, effect=effect)
    return {name: json.dumps(obj).encode() for name, obj in (
        ("receipt.json", receipt), ("qmp-observation.json", qmp),
        ("qtest-transcript.json", trace), ("host-lifecycle.json", host),
        ("peer-pre.json", peer), ("peer-post.json", peer))}


class Replay(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.base = fixture()
        self.checks = 0

    def write(self, files, effect=b"CRE"):
        for name, data in files.items():
            (self.root / name).write_bytes(data)
        (self.root / "debugcon.bin").write_bytes(effect)

    def replay(self):
        with patch.object(sys, "argv", ["producer", "verify", "--out", str(self.root)]):
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                producer.main()
            return json.loads(output.getvalue())

    def check(self, files, valid, effect=b"CRE"):
        self.write(files, effect)
        for reader, run in (("producer", self.replay), ("independent", lambda: verifier.verify(self.root))):
            with self.subTest(reader=reader, case=self.checks):
                if valid:
                    self.assertEqual(run()["result"], "PASS")
                else:
                    with self.assertRaises(ValueError):
                        run()
                for name, data in {**files, "debugcon.bin": effect}.items():
                    self.assertEqual((self.root / name).read_bytes(), data)
        self.checks += 1

    def test_valid_formats_and_ids(self):
        self.check(self.base, True)
        for name, data in self.base.items():
            for style in (dict(indent=2), dict(sort_keys=True), dict(separators=(",", ":"))):
                raw = json.dumps(json.loads(data), **style).replace("\n", "\r\n").encode() + b"\r\n"
                self.check({**self.base, name: raw}, True)
        for uid in (0, 1, 1001, 2**32-1):
            for gid in (0, 1, 1001, 2**32-1):
                self.check(fixture(uid, gid), True)
        self.assertEqual(self.checks, 35)

    def test_typed_binding(self):
        qmp = {"running": 0, "guest_effects": 0.0, "protocol_handshake": 1,
               "async_events": False, "version.major": 8.0}
        host = {"pid": 42.0, "reaped": 1, "forced_kill": 0,
                "descendants_confirmed_absent": 0.0, "returncode": -15.0}
        effect = {"port": 233.0, "wrong_port": 234.0, "wrong_port_no_effect": 1,
                  "baseline_length": False, "bytes_length": 3.0}
        peer = {"peer_pid": 42.0, "peer_uid": 1001.0, "peer_gid": 1001.0,
                "socket_inode": 18.0, "identity_bound": 1}

        def change(name, prefix, fields):
            for path, replacement in fields.items():
                with self.subTest(file=name, path=prefix + path):
                    obj = cursor = json.loads(self.base[name])
                    *parents, key = (prefix + path).split(".")
                    for parent in parents:
                        cursor = cursor[parent]
                    cursor[key] = replacement
                    self.check({**self.base, name: json.dumps(obj).encode()}, False)

        for key, fields in (("qmp", qmp), ("host", host), ("effect", effect)):
            change("receipt.json", key + ".", fields)
        for phase in ("pre", "post"):
            for name, prefix in (("receipt.json", f"peer_{phase}."), (f"peer-{phase}.json", "")):
                change(name, prefix, peer)
                change(name, prefix + "qmp.", qmp)
        self.assertEqual(self.checks, 55)
        # Keep both peer copies equal while the standalone QMP record differs.
        for phase in ("pre", "post"):
            receipt = json.loads(self.base["receipt.json"])
            obs = receipt["peer_" + phase]
            obs["qmp"]["running"] = 0
            self.check({**self.base, "receipt.json": json.dumps(receipt).encode(),
                        f"peer-{phase}.json": json.dumps(obs).encode()}, False)

    def test_ambiguous_and_malformed_files(self):
        for name, data in self.base.items():
            offset = data.index(b"{") + 1
            first = data[offset:].split(b'"')[1]
            escaped = b"\\u%04x" % first[0] + first[1:]
            for key in (first, escaped):
                for value in (b"0", b"false", b"null", b"{}", b"[]", b'"x"', b"1e400", b"NaN"):
                    with self.subTest(file=name, key=key, shadow=value):
                        raw = data[:offset] + b'"' + key + b'":' + value + b"," + data[offset:]
                        self.check({**self.base, name: raw}, False)
            for raw in (b"{", data + b"{}", b"\xff", b"{}"):
                self.check({**self.base, name: raw}, False)
        self.assertEqual(self.checks, 120)

    def test_number_domain_and_effect(self):
        for uid in (-1, 2**32, 2**64-1):
            for gid in (1001, -1, 2**32):
                self.check(fixture(uid, gid), False)
        for gid in (-1, 2**32, True, 1001.0):
            self.check(fixture(gid=gid), False)
        for data in (b"", b"CRF", b"CRECRE"):
            self.check(self.base, False, data)
        for module in (producer, verifier):
            for token in ("NaN", "Infinity", "-Infinity", "1e400", "-1e400"):
                with self.assertRaises(ValueError):
                    module.strict_loads('{"nested":[' + token + ']}')
            self.assertEqual(module.strict_loads("[1e20]"), [1e20])

    def test_probe_bytes(self):
        # A real child pipe exposes accidental text-mode newline conversion.
        script = self.root / "go"
        script.write_text('#!/bin/sh\ncat "$PAYLOAD"\nexit "$STATUS"\n', encoding="utf-8")
        script.chmod(0o700)
        payload = self.root / "payload"
        host = json.loads(self.base["host-lifecycle.json"])
        data = self.base["peer-pre.json"]
        peer = json.loads(data)
        pretty = json.dumps(peer, indent=2).replace("\n", "\r\n").encode() + b"\r\n"
        env = dict(PATH=str(self.root) + os.pathsep + os.environ["PATH"],
                   PAYLOAD=str(payload), STATUS="0")
        with patch.dict(os.environ, env):
            for raw in (data, pretty, json.dumps(peer, sort_keys=True).encode(), data.ljust(65536)):
                payload.write_bytes(raw)
                parsed, original = producer.probe_peer(self.root / "unused", host)
                self.assertEqual(original, raw)
                self.assertEqual(parsed, peer)
                self.check({**self.base, "peer-pre.json": original}, True)
            for raw in (b"", b"\xff", b"{", b'{"a":1,"a":2}', b'{"n":1e400}', data.ljust(65537)):
                payload.write_bytes(raw)
                with self.assertRaises(ValueError):
                    producer.probe_peer(self.root / "unused", host)
            payload.write_bytes(data)
            os.environ["STATUS"] = "1"
            with self.assertRaises(subprocess.CalledProcessError):
                producer.probe_peer(self.root / "unused", host)

    def test_file_limits(self):
        for name, data in self.base.items():
            with self.subTest(file=name):
                self.check({**self.base, name: data.ljust(65536)}, True)
                self.check({**self.base, name: data.ljust(65537)}, False)
        self.write(self.base)
        for name in (*self.base, "debugcon.bin"):
            path = self.root / name
            saved = path.rename(self.root / "saved")
            for kind in ("missing", "symlink"):
                if kind == "symlink":
                    path.symlink_to(saved)
                with self.subTest(file=name, kind=kind):
                    with self.assertRaises(ValueError):
                        self.replay()
                    with self.assertRaises(ValueError):
                        verifier.verify(self.root)
            path.unlink()
            saved.rename(path)

    def test_cli(self):
        receipt = self.base["receipt.json"].replace(b'"running": false', b'"running": 0', 1)
        repeated = b'{"schema":"unused",' + self.base["peer-pre.json"][1:]
        for updates in ({}, {"receipt.json": receipt}, {"peer-pre.json": repeated}):
            self.write({**self.base, **updates})
            for module, flag in ((producer, "--out"), (verifier, "--directory")):
                args = [sys.executable, "-I", "-B"] + ["-O"] * sys.flags.optimize
                result = subprocess.run(args + [module.__file__, "verify", flag, str(self.root)],
                                        capture_output=True, timeout=15)
                if updates:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(b"ValueError", result.stderr)
                else:
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(json.loads(result.stdout)["result"], "PASS")


if __name__ == "__main__":
    unittest.main()
