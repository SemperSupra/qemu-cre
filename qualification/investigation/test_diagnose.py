"""Offline controls for the stdin-only first-divergence baseline."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from diagnose import diagnose


def fixture(**updates):
    sample = {"schema": "cre.sample/v1", "inputs": [250, 13], "loaded": [250, 13],
              "sum": 7, "encoded": 93, "output": 93}
    return {**sample, **updates}


def serialize(sample):
    return json.dumps(sample).encode()


CASES = (
    (fixture(), "CLEAN", "OUTPUT", 93, 93),
    (fixture(loaded=[250, 12], sum=6, encoded=92, output=92), "LOAD", "LOAD",
     [250, 13], [250, 12]),
    (fixture(sum=6, encoded=92, output=92), "ADD", "ADD", 7, 6),
    (fixture(encoded=92, output=92), "ENCODE", "ENCODE", 93, 92),
    (fixture(output=0), "OUTPUT", "OUTPUT", 93, 0),
    (fixture(output=None), "INSUFFICIENT", "OUTPUT", 93, None),
)


class FirstDivergence(unittest.TestCase):
    def test_decisions_and_rationale(self):
        for sample, diagnosis, stage, expected, observed in CASES:
            with self.subTest(diagnosis=diagnosis):
                result = diagnose(serialize(sample))
                self.assertEqual(result["schema"], "cre.diagnosis/v1")
                self.assertEqual(result["diagnosis"], diagnosis)
                self.assertEqual(result["stage"], stage)
                self.assertEqual(result["expected"], expected)
                self.assertEqual(result["observed"], observed)
                self.assertIn("CAUSE_UNVERIFIED", result["limitations"])
                self.assertEqual("OUTPUT_UNOBSERVED" in result["limitations"], observed is None)

    def test_missing_output_does_not_hide_an_earlier_difference(self):
        for sample, diagnosis in ((fixture(loaded=[13, 250]), "LOAD"),
                                  (fixture(sum=6, encoded=92), "ADD"),
                                  (fixture(encoded=92), "ENCODE")):
            result = diagnose(serialize({**sample, "output": None}))
            self.assertEqual(result["diagnosis"], diagnosis)
            self.assertIn("OUTPUT_UNOBSERVED", result["limitations"])

    def test_every_encoded_byte_with_and_without_carry(self):
        for left in (0, 255):
            for right in range(256):
                total = (left + right) & 0xFF
                encoded = total ^ 90
                sample = fixture(inputs=[left, right], loaded=[left, right], sum=total,
                                 encoded=encoded, output=encoded)
                self.assertEqual(diagnose(serialize(sample))["diagnosis"], "CLEAN")
                sample["output"] ^= 1
                self.assertEqual(diagnose(serialize(sample))["diagnosis"], "OUTPUT")

    def test_exact_envelope(self):
        data = serialize(fixture())
        for raw in (b"", b"\xff", b"[]", b"null", b"{", data + data,
                    b'{"sum":7,' + data[1:], b'{"\\u0073um":7,' + data[1:],
                    serialize(fixture(schema="cre.sample/v2")), serialize(fixture(extra=1))):
            with self.assertRaises(ValueError):
                diagnose(raw)
        for key in fixture():
            sample = fixture()
            del sample[key]
            with self.assertRaises(ValueError):
                diagnose(serialize(sample))

    def test_all_fields_validated_before_classification(self):
        for bad in (-1, 256, True, False, 7.0, "7", {}, [], float("nan"), float("inf")):
            for key in ("sum", "encoded", "output"):
                with self.assertRaises(ValueError):
                    diagnose(serialize(fixture(loaded=[0, 0], **{key: bad})))
            for key in ("inputs", "loaded"):
                for pair in ([bad, 0], [0, bad], [0], [0, 1, 2], bad):
                    with self.assertRaises(ValueError):
                        diagnose(serialize(fixture(**{key: pair})))
        for key in ("inputs", "loaded", "sum", "encoded"):
            with self.assertRaises(ValueError):
                diagnose(serialize(fixture(**{key: None})))

    def test_cli_isolated(self):
        for flags in ([], ["-O"]):
            cmd = [sys.executable, "-I", "-B", *flags, str(HERE / "diagnose.py")]
            for sample, diagnosis, *_ in CASES:
                data = serialize(sample)
                result = subprocess.run(cmd, input=data, capture_output=True, timeout=10)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout)["diagnosis"], diagnosis)
                self.assertEqual(len(result.stdout.splitlines()), 1)
            for args, data in (([], b"{}"), ([], serialize(fixture(output=False))),
                               ([], b'{"sum":7,' + serialize(fixture())[1:]),
                               (["unexpected"], serialize(fixture()))):
                result = subprocess.run(cmd + args, input=data, capture_output=True, timeout=10)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b"")


if __name__ == "__main__":
    unittest.main()
