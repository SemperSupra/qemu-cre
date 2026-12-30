#!/usr/bin/env python3
"""Synthetic oracle controls only; no native model or hardware claim."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from version_contract import PIN_VERSIONS, expected_version, matches_version

HERE = Path(__file__).resolve().parent
RC, FINAL = tuple(PIN_VERSIONS)

def fixture(pin, variant):
    version = expected_version(pin)
    def mode(reset):
        return {
            "reset": reset, "retired": True, "binary_sha256": ("1" if variant == "stock" else "2") * 64,
            "version": {"qemu": dict(version)}, "compare": [10, 20], "before": [0, 0],
            "first": [2, 2], "ack": [0, 0], "fresh_before": [0, 0], "fresh": [2, 2],
            "fresh_ack": [0, 0],
            "immediate": [2, 2] if not reset else ([0, 2] if variant == "stock" else [0, 0]),
            "old": [6, 6] if not reset else ([4, 6] if variant == "stock" else [0, 0]),
        }
    return {"schema": 1, "scope": "public-source-model-only",
            "source_sha256": hashlib.sha256((HERE/"probe.py").read_bytes()).hexdigest(),
            "head": os.environ.get("GITHUB_SHA", "local"), "variant": variant,
            "cell": "timer-pi3", "subject": {"board": "raspi3b", "sham": mode(False), "reset": mode(True)}}

class Contract(unittest.TestCase):
    def invoke(self, pin, stock, cand, omit=False):
        with tempfile.TemporaryDirectory() as d:
            paths = [Path(d)/"stock.json", Path(d)/"candidate.json"]
            for path, data in zip(paths, (stock, cand)):
                path.write_text(json.dumps(data))
            command = [sys.executable]
            if sys.flags.optimize:
                command.append("-O")
            command += [str(HERE/"validate.py"), *map(str, paths)]
            if not omit:
                command += ["--upstream-pin", pin]
            return subprocess.run(command, capture_output=True, text=True, timeout=15)

    def test_exact_pins(self):
        self.assertEqual(expected_version(RC), {"major": 11, "minor": 1, "micro": 92})
        self.assertEqual(expected_version(FINAL), {"major": 11, "minor": 2, "micro": 0})
        for pin in PIN_VERSIONS:
            with self.subTest(pin=pin):
                self.assertTrue(matches_version(pin, expected_version(pin)))
                result = self.invoke(pin, fixture(pin, "stock"), fixture(pin, "candidate"))
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("VALIDATED_MODEL_PAIR", result.stdout)

    def test_wrong_version_each_arm_and_mode(self):
        for pin in PIN_VERSIONS:
            other = FINAL if pin == RC else RC
            for arm in ("stock", "candidate"):
                for mode in ("sham", "reset"):
                    with self.subTest(pin=pin, arm=arm, mode=mode):
                        s, c = fixture(pin, "stock"), fixture(pin, "candidate")
                        (s if arm == "stock" else c)["subject"][mode]["version"]["qemu"] = expected_version(other)
                        r = self.invoke(pin, s, c)
                        self.assertNotEqual(r.returncode, 0)
                        self.assertIn("native version/retirement", r.stderr)

    def test_malformed_observations(self):
        invalid = [None, "11.2.0", [], {"major": 11, "minor": 2},
                   {"major": "11", "minor": 2, "micro": 0},
                   {"major": 11, "minor": 2, "micro": False},
                   {"major": 11, "minor": 2, "micro": 0, "extra": 0}]
        for value in invalid:
            with self.subTest(value=value):
                self.assertFalse(matches_version(FINAL, value))
                s, c = fixture(FINAL, "stock"), fixture(FINAL, "candidate")
                c["subject"]["reset"]["version"]["qemu"] = value
                r = self.invoke(FINAL, s, c)
                self.assertNotEqual(r.returncode, 0)
                self.assertIn("native version/retirement", r.stderr)

    def test_receipt_identity_and_types(self):
        for label in ("unknown", "schema", "mixed", "digest", "reset", "counter"):
            s, c = fixture(FINAL, "stock"), fixture(FINAL, "candidate")
            if label == "unknown":
                s["cell"] = c["cell"] = "timer-unassigned"
            elif label == "schema":
                s["schema"] = True
            elif label == "mixed":
                s["subject"]["sham"]["binary_sha256"] = "3"*64
            elif label == "digest":
                for mode in ("sham", "reset"):
                    s["subject"][mode]["binary_sha256"] = "z"*64
            elif label == "reset":
                c["subject"]["reset"]["reset"] = 1
            else:
                c["subject"]["reset"]["ack"][0] = False
            with self.subTest(label=label):
                self.assertNotEqual(self.invoke(FINAL, s, c).returncode, 0)

    def test_unknown_and_missing_pin(self):
        s, c = fixture(FINAL, "stock"), fixture(FINAL, "candidate")
        for pin in ("", "11.2.0", "a"*40, FINAL.upper(), FINAL[:-1]):
            with self.subTest(pin=pin):
                with self.assertRaises(ValueError):
                    expected_version(pin)
                self.assertNotEqual(self.invoke(pin, s, c).returncode, 0)
        self.assertNotEqual(self.invoke(FINAL, s, c, omit=True).returncode, 0)

    def test_existing_behavior_and_retirement_not_weakened(self):
        s, c = fixture(FINAL, "stock"), fixture(FINAL, "candidate")
        c["subject"]["reset"]["old"] = [4, 6]
        r = self.invoke(FINAL, s, c)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("candidate cancels old epoch", r.stderr)
        c = fixture(FINAL, "candidate")
        c["subject"]["reset"]["retired"] = False
        r = self.invoke(FINAL, s, c)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("native version/retirement", r.stderr)

if __name__ == "__main__":
    unittest.main(verbosity=2)
