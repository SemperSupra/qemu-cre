# R6: Joined synthetic QEMU observation, effect, and retirement

Authority: [private CRE CPE #8](https://github.com/SemperSupra/qemu-cre-private/issues/8). Parent/source dependency: [public PR #7](https://github.com/SemperSupra/qemu-cre/pull/7) exact head b83e6dc562c3004b1c82a2c0432c812aad469d5b. This PR is stacked and must not merge before its parent is admitted. No other actor's source branch was edited.

## Boundaries and use

One **guestless paused** QEMU q35 process, no guest media, guest instructions, guest disk, guest networking, physical device, credentials, or original restricted target. Go creqmp uses an operator-supplied local Unix socket to observe QMP status/version; a separate QTest socket actuates an *upstream synthetic ISA debugcon I/O port*, producing the bytes CRE in a host-owned scratch file. Wrong-port stimulation must leave the file unchanged. The host checks real file bytes independently of QTest replies, compares /proc/PID/stat start ticks before and after the operation, then terminates and reaps only the owned child handle.

The QTest stimulus is **not** authorized device actuation or guest execution. QMP and QTest are separate control channels in the same QEMU process; the file effect is an emulator output, not proof of independent hardware observations. A host-reaped immediate child does not prove descendant retirement. The observer never launches a VM or authorizes an effect.

## Three audience contracts

- **Human:** python3 qualification/qmp/joined_io_witness.py --help; this documentation; commands visibly distinguish selftest/native/verify and scopes.
- **Deterministic automation:** python3 qualification/qmp/joined_io_witness.py selftest (forged-receipt rejection), native --out out/cre-qmp-joined (bounded owned real emulator), verify --out out/cre-qmp-joined (read-only original output and typed evidence check). JSON stdout; nonzero exit on failure. Workflow retains original files and first failure.
- **Agent:** may consume the documented, finite CLI/JSON witness but cannot use this as a general QMP effects interface, lease authority, scheduler, broker or production connector.

Run on admitted isolated Linux with Python 3, Go and installed qemu-system-x86_64. CI uses direct standard public free-tier GHA with read-only checkout and finite 6/14-minute job ceilings. Original artifact readback, independent oracle and exact run SHA are necessary to claim scoped EXECUTED_PASSED.

## Limits and next critical gate

This is a **C2 synthetic joined-mechanism candidate**, not a C1 admitted CRE Workspace–Observatory adapter and assignment pair, C3 connected UI/API/agent capability or C4 release. A separate private adapter must bind an admitted exact process incarnation/socket and an independently permitted execution assignment before any workspace can claim connectivity. Do not copy private workspace source or original firmware into public CI.

Rights/license of this first-party candidate and parent PR #7 need owner release review before publishing a reusable version; this draft is not release acceptance. Keep original provenance and failing runner receipts. No merging original CRE or producer branches, hardware-side effects or new scheduling surface.
