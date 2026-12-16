"""Model controls for the host protocol. The CI jobs also run the assembled guest."""
import copy
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import epochs as e


def fixture(seed):
    port = bytearray([176])
    epoch = mask = closed = 0
    values = bytearray(4)

    def simulate(predicate, child):
        nonlocal epoch, mask, closed
        sequence, op, tag, low, high = os.pread(fd, 5, 0x610)
        if op == 0:
            epoch += 1
            mask = closed = code = 0
            values[:] = bytes(4)
            a, b, x, y, z, w = os.pread(fd, 6, 0x600)
            total = ((a ^ x) + b) % 256 ^ y
            encoded = total ^ 90 ^ z
            os.pwrite(fd, bytes([a ^ x, b, total, encoded, encoded ^ w]), 0x500)
            port.extend([epoch, encoded ^ w])
        elif op == 8:
            port.append(mask)
            closed, code = 1, 8
        elif closed:
            code = 4
        elif tag != epoch:
            code = 2
        elif op & mask:
            code = 3
        else:
            mask |= op
            code = 1
            if op == 1:
                values[:2] = bytes([low, high])
            else:
                values[2 if op == 2 else 3] = low
        os.pwrite(fd, bytes([sequence, code, 1, epoch, mask, *values, closed]), 0x510)
        e.check(predicate(), "missing reply")

    with tempfile.TemporaryDirectory() as temp, tempfile.TemporaryFile() as f:
        fd = f.fileno()
        with patch.object(e, "await_condition", simulate):
            e.drive(fd, None, seed, Path(temp))
        return e.load(Path(temp) / "epochs.json"), bytes(port)


class Epochs(unittest.TestCase):
    def test_fresh_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out" / "panel"
            e.prepare_output(out)
            self.assertTrue(out.is_dir())
            with self.assertRaises(FileExistsError):
                e.prepare_output(out)

    def test_schedules(self):
        for seed in (1, 2):
            rows, port = fixture(seed)
            self.assertEqual(e.verify_stream(rows, port, seed), 99)
            self.assertEqual(len(port), 55)

    def test_misleading_deliveries(self):
        rows, port = fixture(1)
        for i in (1, 2, 3, 4, 5):
            for j in (0, 1):
                changed = copy.deepcopy(rows)
                entry = changed[i]["messages"][-1 if i == 1 else -2]
                entry[j] = "ff" + entry[j][2:]
                with self.assertRaises(ValueError):
                    e.verify_stream(changed, port, 1)
        with self.assertRaises(ValueError):
            e.verify_stream(rows, b"\xb0" + port, 1)
        with self.assertRaises(ValueError):
            e.verify_stream(rows[:4] + rows[3:17], port, 1)


if __name__ == "__main__":
    unittest.main()
