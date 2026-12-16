"""Synthetic controls for measurement selection, stopping and history replay."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from rule import respond


def sample(*rows, output=64, budget=3):
    # 192 + 90 wraps to 26, then XOR 0x5A gives 64.
    return {"inputs": [192, 90], "output": output, "budget": budget,
            "observations": [{"stage": s, "value": v} for s, v in rows]}


def wire(request):
    return json.dumps(request).encode()


ADD = ("ADD", 26)
ENCODE = ("ENCODE", 64)
LOAD = ("LOAD", [192, 90])
ALTERED = ("LOAD", [193, 90])


class Policy(unittest.TestCase):
    def test_select_and_stop(self):
        for request, expected in (
            (sample(output=None), {"decision": "INSUFFICIENT"}),
            (sample(output=0), {"ask": "ADD"}),
            (sample(("ADD", 27)), {"ask": "LOAD"}),
            (sample(ADD), {"ask": "ENCODE"}),
            (sample(ADD, ENCODE), {"ask": "LOAD"}),
            (sample(ADD, ENCODE, LOAD), {"decision": "CLEAN"}),
            (sample(ADD, ENCODE, ALTERED), {"decision": "LOAD"}),
            (sample(ADD, ENCODE, budget=2), {"decision": "UNRESOLVED"}),
        ):
            with self.subTest(request=request):
                self.assertEqual(respond(wire(request)), expected)

    def test_two_reads_can_resolve_a_difference(self):
        for budget in (2, 3):
            for first, second, output, label in (
                (("ADD", 27), ALTERED, 65, "LOAD"),
                (("ADD", 27), LOAD, 65, "ADD"),
                (("ADD", 27), LOAD, 64, "ADD"),
                (ADD, ("ENCODE", 65), 65, "ENCODE"),
                (ADD, ("ENCODE", 65), 64, "ENCODE"),
                (ADD, ENCODE, 0, "OUTPUT"),
            ):
                req = sample(first, second, output=output, budget=budget)
                self.assertEqual(respond(wire(req)), {"decision": label})

    def test_unavailable_measurement(self):
        for rows in ((("ADD", None),), (ADD, ("ENCODE", None)),
                     (("ADD", 27), ("LOAD", None)), (ADD, ENCODE, ("LOAD", None))):
            self.assertEqual(respond(wire(sample(*rows))), {"decision": "UNRESOLVED"})

    def test_impossible_histories(self):
        for req in (sample(ENCODE), sample(ADD, ADD), sample(ADD, LOAD),
                    sample(("ADD", 27), ENCODE), sample(ADD, output=None),
                    sample(("ADD", None), LOAD), sample(ADD, ENCODE, LOAD, budget=2),
                    sample(ADD, ENCODE, LOAD, output=65), sample(("ADD", 27), LOAD, ENCODE)):
            with self.subTest(req=req), self.assertRaises(ValueError):
                respond(wire(req))

    def test_malformed_envelopes(self):
        for raw in (b"", b"\xff", b"[]", b"{}", wire(sample()) * 2,
                    b'{"budget":2,' + wire(sample())[1:],
                    wire(sample(ADD)).replace(b'"value":', b'"\\u0076alue":0,"value":')):
            with self.assertRaises(ValueError):
                respond(raw)
        for field in sample():
            bad = sample()
            del bad[field]
            with self.assertRaises(ValueError):
                respond(wire(bad))
        for update in ({"extra": 1}, {"inputs": [0]}, {"inputs": [0, False]},
                       {"budget": True}, {"budget": 3.0}, {"budget": 1}, {"budget": 4},
                       {"observations": {}}, {"observations": [None]},
                       {"observations": [{"stage": "ADD"}]},
                       {"observations": [{"stage": "ADD", "value": 26, "extra": 1}]}):
            with self.assertRaises(ValueError):
                respond(wire({**sample(), **update}))
        for bad in (-1, 256, False, 26.0, "26", [], {}, float("inf"), float("nan")):
            for req in (sample(output=bad), sample(("ADD", bad)), sample(ADD, ("ENCODE", bad))):
                with self.assertRaises(ValueError):
                    respond(wire(req))
        for bad in (192, [192], [192, 91], [False, 90], [192, 90.0]):
            with self.assertRaises(ValueError):
                respond(wire(sample(ADD, ENCODE, ("LOAD", bad))))

    def test_isolated_cli(self):
        for flags in ([], ["-O"]):
            cmd = [sys.executable, "-I", "-B", *flags, str(HERE / "rule.py")]
            for req, code, output in (
                (sample(), 0, b'{"ask":"ADD"}'),
                (sample(ADD, ENCODE, LOAD), 0, b'{"decision":"CLEAN"}'),
                (sample(ADD, ENCODE, budget=2), 0, b'{"decision":"UNRESOLVED"}'),
                (sample(ADD, LOAD), 2, b""),
                (sample(output=False), 2, b""),
            ):
                result = subprocess.run(cmd, input=wire(req), capture_output=True, timeout=10)
                self.assertEqual(result.returncode, code)
                self.assertEqual(result.stdout.strip(), output)


if __name__ == "__main__":
    unittest.main()
