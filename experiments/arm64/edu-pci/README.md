# CRE ARM64 EDU PCI cross-vantage fixture

**Status:** source-exact public intake **candidate**, not installed runtime module or product qualification.  **Workstreams:** CRE-06/CRE-07/CRE-12/CRE-13. **Interfaces:** human CLI help/output, deterministic programmatic CLI and JSON evidence for agent consumers; no live CRE workbench connection, lifecycle broker or authorizing API.

## Provenance and source identity

- Producer: [SemperSupra/agent-dispatch#1564](https://github.com/SemperSupra/agent-dispatch/pull/1564), exact head `0de2fbd8326bb7d2b0aa6ac8ac5fd3e481c8ba2a`.
- Producer path: `rdte/quest3/vp_edu1.py`.
- Producer Git blob (unchanged on intake): `c0fde11bae9d9d5cb875eb9ead6c88dca8dab687`.
- Public destination: `experiments/arm64/edu-pci/vp_edu1.py`.
- Producer source was already public, but its source repository has no root LICENSE at the inspected pin and this file has no SPDX header. **Redistribution licensing/third-party grant remains UNKNOWN**; no released module or licensing claim is admitted by this PR. Retain the source exact for audit until an owner rights decision is recorded.
- Source workflow remains at its producer PR; local CI is rewritten ONLY to use the new path and source-hash check. No private Git histories or original target assets are included.

## Supported bounded experiment

`QTest PCI+MMIO/IRQ/DMA stimulation, separate QMP guest-memory readback, host process retirement`.

Offline positive and forged-receipt negative checks:

```bash
python3 experiments/arm64/edu-pci/vp_edu1.py selftest
```

Native public synthetic experiment, when dependencies are available:

```bash
python3 experiments/arm64/edu-pci/vp_edu1.py run --out out/cre-arm64-edu
```

CI: [native fixture workflow](../../../.github/workflows/cre-arm64-edu.yml), read-only checkout, public Ubuntu runner, finite timeout, positive+negative checks, raw artifact retention. To inspect actual outcome use GitHub Actions run/job and retained artifact IDs for **the exact PR head**. Static syntax and offline selftest do not imply native execution.

## Scope and gate

Guestless QEMU ARM64 `virt` with upstream educational PCI EDU device only. QTest and QMP are separate QEMU control surfaces, NOT independent physical hardware. No vendor SoC or Quest/Horizon equivalence.

**Admission requirements remaining:** prove rights/licensing; read back exact CRE CI run, job execution, negative controls and artifacts; pin tested QEMU binary and source dependencies; independently verify effect and safe retirement; update private SOURCE_LEDGER and DLE. Producer PR remains unmodified and owning target DLE stays active.
