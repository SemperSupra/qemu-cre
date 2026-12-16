# SPDX-License-Identifier: MIT
"""Bounded negative evidence is reportable only in the comparison."""
import unittest
from verify_sd import timeline


def fixture(complete):
    frames = [{"rx": {"QMP": {}}}]
    for n, command in enumerate(("qmp_capabilities", "query-status", "cont", "query-status", "quit"), 1):
        frames.append({"tx": {"execute": command, "id": n}})
        if n == 3:
            frames.append({"rx": {"event": "RESUME"}})
        if n == 5:
            frames.append({"rx": {"event": "SHUTDOWN", "data": {"guest": False, "reason": "host-qmp-quit"}}})
        frames.append({"rx": {"id": n, "return": {"running": n == 4} if n in (2, 4) else {}}})
        if n == 2:
            frames.append({"before_bytes": 0})
        if n == 3:
            frames.append({"window": {"cursors": [0, 0], "complete": complete}})
    frames.append({"exit": 0})
    return [dict(ns=i, **f) for i, f in enumerate(frames)]


class Window(unittest.TestCase):
    def test_strict_still_requires_complete(self):
        self.assertRaises(ValueError, timeline, fixture(False), [b"", b""])
        self.assertEqual(timeline(fixture(True), [b"", b""]), [b"", b""])

    def test_late_bytes_are_never_counted(self):
        self.assertEqual(timeline(fixture(False), [b"late", b""], require_complete=False),
                         [b"", b""])

    def test_no_numeric_boolean(self):
        for value in (0, 1, 0.0, None, "false"):
            self.assertRaises(ValueError, timeline, fixture(value), [b"", b""], require_complete=False)

    def test_still_requires_clean_exit(self):
        self.assertRaises(ValueError, timeline, fixture(False)[:-1], [b"", b""], require_complete=False)

    def test_still_requires_cursor_agreement(self):
        frames = fixture(False)
        next(f["window"] for f in frames if "window" in f)["cursors"][0] = 1
        self.assertRaises(ValueError, timeline, frames, [b"x", b""], require_complete=False)


if __name__ == "__main__":
    unittest.main()
