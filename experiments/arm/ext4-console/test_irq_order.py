# SPDX-License-Identifier: MIT
import unittest
from read_irq import analyze


def window(kind):
    rows = ["CRE_READ_BEGIN kind="+kind]
    for phase in ("BEFORE", "AFTER"):
        irq = [f"CRE_R5_IRQ_{phase} kind={kind} {number}: 0 0 0 0 ARMCTRL-level {line} Edge {label}"
               for number, line, label in [(60,50,"DMA IRQ"),(62,52,"DMA IRQ"),(98,88,"mmc0")]]
        count = "64 0 8192" if (phase,kind)==("AFTER","direct") else "0 0 0"
        disk = [f"CRE_READ_DISK_{phase} kind={kind} 179 0 mmcblk0 {count} 0 0 0 0"]
        rows.extend(irq + disk if phase=="BEFORE" else disk + irq)
    return rows + ["CRE_READ_END kind="+kind]


class TestReadOrder(unittest.TestCase):
    def test_controls(self):
        rows = (window("warm")+window("direct"))*3
        self.assertEqual(analyze("\n".join(rows))["matched"], 3)
        baseline = [r for r in rows if not r.startswith("CRE_R5_IRQ_")]
        self.assertEqual(analyze("\n".join(baseline), True)["matched"], 3)
        for i in range(1,8):
            bad = rows.copy()
            bad[i],bad[i+1] = bad[i+1],bad[i]
            with self.assertRaises(ValueError):
                analyze("\n".join(bad))
        with self.assertRaises(ValueError):
            analyze("\n".join(rows).replace("60:", "61:", 1))


if __name__ == "__main__":
    unittest.main()
