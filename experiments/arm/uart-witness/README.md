# Synthetic ARM boot and UART witness

This experiment tests CPU0 translation-block entry and PL011 output on stock
QEMU system emulation. The two profiles exercise A32 and A64. It uses no SD
card, operating system, proprietary firmware, network adapter or physical device.
All new fixture and harness sources are original and offered under MIT.
The capability candidate is `cre.sensor.arm.uart-witness` (CRE-03). This
standalone experiment is outside the connected registry and has no release
authority. Qualification belongs to the exact source SHA and per-board run.

Run from the public repository root on Ubuntu with Python 3, qemu-system-arm,
binutils-arm-linux-gnueabihf and binutils-aarch64-linux-gnu installed. Use a
fresh directory for each board.

```sh
bash experiments/arm/uart-witness/run.sh raspi2b
(cd out && python3 ../experiments/arm/uart-witness/verify.py raspi2b native)
```

Substitute `raspi3b` for the other profile. The workflow adds Ghidra 12.1.4
and the existing [public exporter](https://github.com/SemperSupra/agent-dispatch/blob/2ae22a7613ab068c3d0cf0e6109c0102376a95e7/scripts/ghidra/ReversingExportFunctions.java)
by pinned digest. It does not redistribute either tool. Use `correlated` in
place of `native` to recheck the archived function range against the symbol
and executed entries after the static export. The workflow stores the public
ELF, flat text, symbols, tool versions, QMP frames, traces and serial files.

The read-only inputs to the verifier are the fixed artifact members. The CLI
writes a derived `native.json` or `correlated.json` with schema
`cre.arm.uart-witness/1` and exits nonzero on missing or contradictory
evidence. Both launches must show an empty paused UART, entry into the demo,
writer and return site, the board-specific bytes on UART0, an empty UART1,
a running status and acknowledged quit with clean exit. Controls vary output,
remove execution evidence, omit exit, insert RESET and shift the static entry.
This shows block entry, not precise instruction retirement or physical timing.
It cannot establish operating system boot, SD transfers or reset attribution.

## Scope of the block check

The exact observation is specific to the Ubuntu 24.04 QEMU 8.2.2 TCG trace
format with raw `OBJD-T` output. The original guest text hashes are pinned
to the independently assembled A32 and A64 binaries. For these builds each
writer runs through four I/O recompilations. The reader matches eleven CPU0
entries, the translated bytes, all four store PCs and the return site. A host
with different trace formatting or block splitting requires new qualification.
The first candidate incorrectly expected an immediate return after writer entry.
Its raw [captures](https://github.com/SemperSupra/qemu-cre/actions/runs/49848907101)
are a regression case for the corrected reader. Additional checks reject a
changed code byte, a lost recompilation and substitution of a different CPU.
