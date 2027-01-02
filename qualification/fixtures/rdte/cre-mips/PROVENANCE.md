# Native public synthetic MIPS TCG sensor · R2 import

This is an **exact-byte public source transfer**, not a source rewrite or FRITZ target import. Producer: [SemperSupra/agent-dispatch PR #1566](https://github.com/SemperSupra/agent-dispatch/pull/1566), unmerged at intake and stacked on #1562. QEMU header is pinned to official upstream QEMU v8.2.2 with original GNU GPL-2.0-or-later notice and verbatim COPYING. Preserve upstream license and copyright. No firmware, private evidence or evaluator is present.

| Original immutable source | File | Original Git blob SHA |
|---|---|---|
| [SemperSupra/agent-dispatch@2f22405b4ee01682808739418dd60ae9adaf105b](https://github.com/SemperSupra/agent-dispatch/blob/2f22405b4ee01682808739418dd60ae9adaf105b/rdte/cre-mips/mips_tcg_plugin.c) | `rdte/cre-mips/mips_tcg_plugin.c` | `b6770663fa441c2a34629ca2970b30b6bbfd9bcf` |
| [SemperSupra/agent-dispatch@2f22405b4ee01682808739418dd60ae9adaf105b](https://github.com/SemperSupra/agent-dispatch/blob/2f22405b4ee01682808739418dd60ae9adaf105b/rdte/cre-mips/mips_tcg_vantage.py) | `rdte/cre-mips/mips_tcg_vantage.py` | `93904b42a226765c05bf2f6dfa5bd216d6c3d39a` |
| [qemu/qemu@v8.2.2](https://github.com/qemu/qemu/blob/v8.2.2/include/qemu/qemu-plugin.h) | `include/qemu/qemu-plugin.h` | `4daab6efd291214fab935ee3d44fad95f28152ee` |
| [qemu/qemu@v8.2.2](https://github.com/qemu/qemu/blob/v8.2.2/COPYING) | `COPYING` | `00ccfbb62888382f5a4ce201a9d5e4bf85bbc373` |

The original MIPS plugin and runner file bytes are unchanged and preserve their relative header layout. Synthetic-only evidence: native TCG executed-PC and **successful** load/store callbacks, independent ELF symbol and GDB PC, wrong-endian and wrong-binding refusal, and host process retirement. Observations do NOT prove instructions retiring on silicon, private guest/process isolation, FRITZ `meshd` behavior, device/mesh interoperability, connected CRE Trace RMI/Observatory, or hardware fidelity.

Requalify in this repository through [CRE R2 public CI](../../../../.github/workflows/cre-mips-native.yml); source tests and new provider receipts are separate from the producer's prior CI. Promote the static registry claim only after independently replaying its own run and artifacts.
