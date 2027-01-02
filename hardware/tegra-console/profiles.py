# SPDX-License-Identifier: GPL-2.0-only
"""Emit candidate configurations. No branch enables native graphics."""
import json

families = {
    210: ["nano-2-sd", "nano-4-sd", "nano-4-emmc"],
    194: ["agx-xavier-8", "agx-xavier-16", "agx-xavier-32", "agx-xavier-64",
          "agx-xavier-industrial"],
    234: ["orin-nano-4", "orin-nano-8", "orin-nano-8-sd", "orin-nano-super-kit",
          "agx-orin-32", "agx-orin-64", "agx-orin-industrial"],
    264: ["agx-thor-t4000", "agx-thor-t5000"],
}

# R04 AArch64 numeric reference. Direction, type, ordinal, bytes.
abi = [
    (3222292229, 3, "G", 5, 16), (3221505803, 3, "G", 11, 4),
    (1074025473, 1, "T", 1, 4), (3223863559, 3, "A", 7, 40),
    (1074284644, 1, "H", 100, 8), (3222816875, 3, "H", 107, 24),
]


def matches(soc, codes):
    return soc == 210 and codes == [
        direction << 30 | size << 16 | ord(kind) << 8 | nr
        for _, direction, kind, nr, size in abi
    ]


def main():
    codes = [row[0] for row in abi]
    if not matches(210, codes) or matches(210, codes[:-1]):
        raise ValueError("R04 reference mismatch")
    for i in range(len(codes)):
        bad = codes.copy()
        bad[i] ^= 1
        if matches(210, bad):
            raise ValueError("altered code accepted")
    rows = []
    for soc, names in families.items():
        if soc != 210 and matches(soc, codes):
            raise ValueError("cross-generation ABI leakage")
        for name in names:
            rows.append(dict(profile=name, fixture=f"cre-t{soc}", boot=False,
                             native_gpu=False, r04_reference=matches(soc, codes)))
    if len({r["profile"] for r in rows}) != 17:
        raise ValueError("profile inventory")
    print(json.dumps({"schema": "cre.tegra.console/v1", "candidates": rows}))


if __name__ == "__main__":
    main()
