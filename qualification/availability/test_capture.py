"""Design and disclosure checks on synthetic inputs."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import capture as c


class Panels(unittest.TestCase):
    def test_schedule(self):
        for seed in (1, 2):
            rows = list(c.schedule(seed))
            self.assertEqual(len(rows), 46)
            self.assertEqual([i for i, row in enumerate(rows) if row[2]], [20, 21, 32, 33, 44, 45])
            for i, stage in enumerate(("ADD", "LOAD", "ENCODE")):
                block = rows[10+i*12:22+i*12]
                self.assertEqual([x[1] for x in block], [stage]*10 + [None]*2)
                self.assertEqual([x[0] for x in block], [x[0] for x in rows[:10] + rows[:2]])

    def test_disclosure(self):
        for seed in (1, 2):
            for plan, loss, recovery in c.schedule(seed):
                observed = c.model(*plan[:2], plan[2:])
                sample = dict(inputs=list(plan[:2]), output=observed["OUTPUT"],
                              loaded=observed["LOAD"], sum=observed["ADD"], encoded=observed["ENCODE"])
                view = c.disclose(sample, loss)
                self.assertEqual(set(view), {"inputs", "output", *c.STAGES} - {loss})
                for k in c.STAGES:
                    if k != loss:
                        self.assertEqual(view[k], observed[k])
                if recovery:
                    self.assertIn("LOAD", view)

    def test_masked_load(self):
        for seed in (1, 2):
            a, b = [item[0] for item in list(c.schedule(seed))[:2]]
            x, y = [c.model(*plan[:2], plan[2:]) for plan in (a, b)]
            self.assertNotEqual(x.pop("LOAD"), y.pop("LOAD"))
            self.assertEqual(x, y)


if __name__ == "__main__":
    unittest.main()
