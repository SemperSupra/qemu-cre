# Controlled toy fixture venue
This public-only directory contains two self-authored, fixed regression examples: arithmetic output and invented digest/measurement records. Neither reads external inputs or inspects actual software packages, hardware, runtime state, credentials or benchmark data. It grants no operation or release authority. SPDX CC0-1.0 for the new examples.

Run with Python 3, no dependencies:
```bash
python3 qualification/toy-venue/cell_output.py
python3 qualification/toy-venue/cell_receipts.py
```
The dedicated public workflow repeats each on Ubuntu 22.04 and 24.04, normal and optimized; compares exact output bytes and logs source/output digests.
