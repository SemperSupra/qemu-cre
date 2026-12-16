"""Linux-only tests with a real observer, short-lived subject and stand-in probe."""
import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from phase_observer import observe
from test_bound_replay import fixture
from verify_phases import verify


class Phases(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.target = self.root / "debugcon.bin"
        self.target.touch()
        self.probe = self.root / "probe"
        self.probe.write_text('#!/bin/sh\ncat "$PAYLOAD"\n', encoding="utf-8")
        self.probe.chmod(0o700)
        self.expected = ("230", "1", "c" * 40, hashlib.sha256(self.probe.read_bytes()).hexdigest())
        self.witness = self.root / "phase-witness.json"
        env = patch.dict(os.environ, GITHUB_RUN_ID="230", GITHUB_RUN_ATTEMPT="1",
                         GITHUB_SHA="c" * 40, PAYLOAD=str(self.root / "peer-pre.json"))
        env.start()
        self.addCleanup(env.stop)
        self.process = subprocess.Popen([sys.executable, "-I", "-B", "-c",
                                         "import time; time.sleep(60)"])
        self.addCleanup(self.retire)
        proc = Path("/proc") / str(self.process.pid)
        ticks = (proc / "stat").read_text().rsplit(")", 1)[1].split()[19]
        digest = hashlib.sha256((proc / "exe").read_bytes()).hexdigest()
        files = {k: json.loads(v) for k, v in fixture().items()}
        receipt = files["receipt.json"]
        self.session = receipt["session"]
        host = files["host-lifecycle.json"]
        host.update(pid=self.process.pid, start_ticks=ticks, binary_sha256=digest)
        receipt["host"] = host
        for phase in ("pre", "post"):
            peer = files[f"peer-{phase}.json"]
            peer.update(peer_pid=self.process.pid, process_start_ticks=ticks,
                        process_executable_sha256=digest)
            receipt["peer_" + phase] = peer
        for name, data in files.items():
            (self.root / name).write_text(json.dumps(data))

    def retire(self):
        if self.process.poll() is None:
            self.process.terminate()
            self.process.wait(timeout=5)

    def observer(self):
        return observe(self.probe, self.root, self.root, self.process.pid, self.session)

    def collect(self):
        with self.observer() as barrier:
            barrier("pre")
            barrier("wrong-port")
            self.target.write_bytes(b"CRE")
            barrier("post")
            self.retire()
            barrier("retired")
        record = json.loads(self.witness.read_bytes())
        self.assertEqual(len({s["id"] for s in record["samples"]}), 4)
        self.assertEqual(record["samples"][0]["peer_sha256"],
                         record["samples"][2]["peer_sha256"])
        self.assertEqual(verify(self.root, *self.expected)["result"], "PASS")
        return record

    def test_equal_observations_and_mutations(self):
        base = self.collect()
        for index in range(4):
            args = list(self.expected)
            args[index] = ("231", "2", "d" * 40, "a" * 64)[index]
            with self.subTest(coordinate=index), self.assertRaises(ValueError):
                verify(self.root, *args)
        changes = [
            ("target_pid", self.process.pid + 1), ("start_ticks", "0"),
            ("executable_sha256", "0" * 64),
            ("session", "f" * 32), ("observer_pid", base["producer_pid"]),
            ("authorization", "GRANTED"), ("workspace_connection", "CONNECTED"),
            ("samples", base["samples"][:-1]), ("samples", base["samples"][::-1]),
        ]
        for key, wrong in changes:
            with self.subTest(key=key):
                record = copy.deepcopy({**base, key: wrong})
                self.rehash(record)
                self.reject(record)
        edits = [(0, "data_hex", "43"), (1, "data_hex", "435245"),
                 (1, "file", [1, 200]), (1, "phase", "post"),
                 (2, "exited", True), (2, "data_hex", ""),
                 (2, "start_ns", base["samples"][1]["end_ns"]),
                 (2, "end_ns", base["samples"][2]["start_ns"] + 30_000_000_001),
                 (2, "peer_sha256", "0" * 64), (2, "utc_ns", 1),
                 (3, "exited", False), (3, "data_hex", ""), (3, "start_ns", True)]
        for idx, key, wrong in edits:
            with self.subTest(phase=idx, field=key):
                edited = copy.deepcopy(base)
                edited["samples"][idx][key] = wrong
                # Recompute the digest so each semantic check must stand on its own.
                self.rehash(edited)
                self.reject(edited)
        swapped = copy.deepcopy(base)
        a, b = swapped["samples"][::2]
        a["id"], b["id"] = b["id"], a["id"]
        self.reject(swapped)
        b["id"] = a["id"]
        self.reject(swapped)
        self.witness.write_text(json.dumps(base))
        for phase in ("pre", "post"):
            path = self.root / f"observer-{phase}.json"
            saved = path.read_bytes()
            path.write_bytes(saved + b"\n")
            with self.assertRaises(ValueError):
                verify(self.root, *self.expected)
            path.write_bytes(saved)

    def rehash(self, record):
        header = {k: v for k, v in record.items() if k != "samples"}
        for item in record["samples"]:
            item.pop("id")
            raw = json.dumps([header, item], sort_keys=True, separators=(",", ":")).encode()
            item["id"] = hashlib.sha256(raw).hexdigest()

    def reject(self, record):
        self.witness.write_text(json.dumps(record))
        with self.assertRaises(ValueError):
            verify(self.root, *self.expected)

    def test_wrong_order(self):
        with self.assertRaises(RuntimeError), self.observer() as barrier:
            barrier("post")
        self.assertFalse(self.witness.exists())

    def test_early_output(self):
        with self.assertRaises(RuntimeError), self.observer() as barrier:
            barrier("pre")
            self.target.write_bytes(b"C")
            barrier("wrong-port")

    def test_replaced_file(self):
        with self.assertRaises(RuntimeError), self.observer() as barrier:
            barrier("pre")
            self.target.unlink()
            self.target.touch()
            barrier("wrong-port")

    def test_early_exit(self):
        with self.assertRaises(RuntimeError), self.observer() as barrier:
            barrier("pre")
            self.retire()
            barrier("wrong-port")

    def test_truncation(self):
        with self.assertRaises(RuntimeError), self.observer() as barrier:
            barrier("pre")
            barrier("wrong-port")
            self.target.write_bytes(b"CRE")
            barrier("post")
            self.retire()
            self.target.write_bytes(b"")
            barrier("retired")

    def test_failed_probe(self):
        self.probe.write_text("#!/bin/sh\nexit 1\n")
        with self.assertRaises(RuntimeError), self.observer() as barrier:
            barrier("pre")
        self.assertFalse(self.witness.exists())

    def test_change_during_probe(self):
        self.probe.write_text('#!/bin/sh\nprintf C > "$TARGET"\ncat "$PAYLOAD"\n')
        with patch.dict(os.environ, TARGET=str(self.target)):
            with self.assertRaisesRegex(RuntimeError, "changed during pre"), self.observer() as barrier:
                barrier("pre")
        self.assertFalse(self.witness.exists())


if __name__ == "__main__":
    unittest.main()
