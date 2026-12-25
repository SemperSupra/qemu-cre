# Controlled toy fixture venue
This public-only directory contains two self-authored, fixed regression examples: arithmetic output and invented digest/measurement records. Neither reads external inputs or inspects actual software packages, hardware, runtime state, credentials or benchmark data. It grants no operation or release authority. SPDX CC0-1.0 for the new examples.

Run with Python 3, no dependencies:
```bash
python3 qualification/toy-venue/cell_output.py
python3 qualification/toy-venue/cell_receipts.py
```
The original public workflow repeated each on Ubuntu 22.04 and 24.04, normal and optimized; compared exact output bytes and logged source/output digests.

## Portability successor

The two public fixture source files remain unchanged. The fixed wrapper checks
normal/optimized child exit status, empty stderr, raw receipt SHA-256, and a
single explicitly permitted LF/CRLF end-of-line normalization against the prior
frozen expected canonical digest. It rejects missing/extra/embedded line endings,
invalid UTF-8 and changed content using seven self-authored fixed controls.
A canonical digest match does **not** make different raw receipts byte-identical.
The directory-scoped Git attributes require LF for Python source files to
preserve their exact reviewed hashes even under CRLF-configured checkouts.
The new matrix covers Ubuntu 24.04, Windows 2025 and macOS 26, with the two
cells independently. Ubuntu 24.04 is the matched wrapper baseline; prior
Ubuntu 22.04/24.04 original workflow evidence remains attributable only to its
earlier exact revision.

Reproduce the fixed portable wrapper locally with Python 3 (use the platform's
installed command name):

```bash
python3 qualification/toy-venue/verify_portability.py output
python3 qualification/toy-venue/verify_portability.py receipts
```

This checks only the fixed toy source and receipt boundary, not a general
normalizer, actual platform benchmark, installation, or runtime integration.
