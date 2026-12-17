"""Simulate the mailbox transport and check both expected outcomes before native CI."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wrap as w


def build(variant, panel):
    port = bytearray([176])
    epoch = mask = closed = 0
    values = bytearray(4)

    def simulate(predicate, child):
        nonlocal epoch, mask, closed
        sequence, op, tag, low, high, source = os.pread(fd, 6, 0x610)
        if op == 0:
            epoch += 1
            mask = closed = status = 0
            values[:] = bytes(4)
            a, b, x, y, z, t = os.pread(fd, 6, 0x600)
            total = ((a ^ x) + b) % 256 ^ y
            encoded = total ^ 90 ^ z
            os.pwrite(fd, bytes([a ^ x, b, total, encoded, encoded ^ t]), 0x500)
            if variant == "generation":
                port.append(epoch // 256)
            port.extend([epoch % 256, encoded ^ t])
        elif op == 8:
            port.append(mask)
            closed, status = 1, 8
        elif tag != epoch % 256:
            status = 2
        elif variant == "generation" and source != epoch // 256:
            status = 5
        elif mask & op:
            status = 3
        else:
            status = 1
            mask |= op
            if op == 1:
                values[:2] = bytes([low, high])
            else:
                values[2 if op == 2 else 3] = low
        gen = epoch // 256 if variant == "generation" else 0
        os.pwrite(fd, bytes([sequence, status, 1, epoch % 256, mask, *values, closed, gen]), 0x510)
        w.check(predicate(), "missing reply")

    with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryFile() as f:
        fd = f.fileno()
        root = Path(tmp)
        with patch.object(w.host, "await_condition", simulate):
            w.drive(fd, None, panel, root)
        return w.host.data(root / "frames.bin"), w.host.data(root / "raw.bin"), bytes(port)


class Wrap(unittest.TestCase):
    def test_matrix(self):
        for variant in w.ROM:
            for panel in ("equal", "changed"):
                counts, rows = w.replay(*build(variant, panel), variant, panel)
                self.assertEqual(len(rows), 532)
                self.assertEqual(counts.get("generation_refusal", 0), 27 if variant == "generation" else 0)
                self.assertEqual(counts.get("fresh_blocked", 0), 9 if variant == "tag" else 0)
                self.assertEqual(sum(mask != 7 for _, mask, _ in rows), 9 if variant == "generation" else 0)
                self.assertTrue(all(mask == 7 for _, mask, _ in rows[-3:]))

    def test_reuse(self):
        for n in (257, 512, 521):
            old = w.deliveries(n)[-1][1]
            self.assertEqual(n % 256, old % 256)
            self.assertEqual(n - old, 512 if n == 521 else 256)

    def test_integrity(self):
        frames, raw, port = build("generation", "equal")
        for offset in (4, 5, 6, 7, 8, 9, 15, 255 * 24 + 5, 256 * 24 + 5, 1280 * 24 + 15):
            changed = bytearray(frames)
            changed[offset] ^= 1
            with self.assertRaises(ValueError):
                w.replay(changed, raw, port, "generation", "equal")
        with self.assertRaises(ValueError):
            w.replay(frames, raw, port[1:], "generation", "equal")


if __name__ == "__main__":
    unittest.main()
