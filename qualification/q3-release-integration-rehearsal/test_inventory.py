# SPDX-License-Identifier: MIT
"""Offline regression controls for result_counts. Run with Python and Python -O."""
import copy
import unittest
from rehearse import CASES, result_counts


class Inventory(unittest.TestCase):
    def test_inventory(self):
        for kind,names in CASES.items():
            rows=[]
            if kind=="consumer":
                for i,name in enumerate(names):
                    rows.append(dict(case=name,accepted=i<2,expected=i<2,connected=False))
            else:
                for block in (1,2):
                    for i,name in enumerate(names):
                        rows.append(dict(case=name,block=block,accepted=i==0,
                                         result="FAIL" if i else "PASS_SCOPED"))
            doc=dict(cases=rows,negative_refusals=26,false_accepts=[])
            self.assertEqual(result_counts(doc,kind)["cases"],len(rows))
            mutations=[lambda r:r.pop(),lambda r:r[-1].update(case=r[-2]["case"]),
                       lambda r:r[-1].update(case="unknown")]
            if kind=="consumer":
                mutations.extend([lambda r:r[0].update(accepted=1,expected=1),
                                  lambda r:r[1].update(connected=True)])
            else:
                mutations.extend([lambda r:r[0].update(block=True),
                                  lambda r:[x.update(block=1) for x in r]])
            if kind=="review":
                mutations.append(lambda r:r[-1].update(accepted=True))
            for i,mutate in enumerate(mutations):
                bad=copy.deepcopy(doc)
                mutate(bad["cases"])
                with self.subTest(kind=kind,i=i), self.assertRaises(ValueError):
                    result_counts(bad,kind)


if __name__=="__main__":
    unittest.main()
