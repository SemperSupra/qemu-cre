# CRE ARM64 record/replay provenance protector

**Status:** source-exact public intake **candidate**, not installed runtime module or product qualification.  **Workstreams:** CRE-06/CRE-07/CRE-12/CRE-13. **Interfaces:** human CLI help/output, deterministic programmatic CLI and JSON evidence for agent consumers; no live CRE workbench connection, lifecycle broker or authorizing API.

## Provenance and source identity

- Producer: [SemperSupra/agent-dispatch#1565](https://github.com/SemperSupra/agent-dispatch/pull/1565), exact head `586620baa06be3e03506586b621ae714371b3275`.
- Producer path: `rdte/quest3/vprr1_qemu_record_replay.py`.
- Producer Git blob (unchanged on intake): `dc05464c57f6210913744af1298b84f671fbb266`.
- Public destination: `experiments/arm64/record-replay/vprr1_qemu_record_replay.py`.
- Producer source was already public, but its source repository has no root LICENSE at the inspected pin and this file has no SPDX header. **Redistribution licensing/third-party grant remains UNKNOWN**; no released module or licensing claim is admitted by this PR. Retain the source exact for audit until an owner rights decision is recorded.
- Source workflow remains at its producer PR; local CI is rewritten ONLY to use the new path and source-hash check. No private Git histories or original target assets are included.

## Supported bounded experiment

`Native QEMU ARM64 record/play logs, independent receipt/refusal checker, QMP + serial witnesses`.

Offline positive and forged-receipt negative checks:

```bash
python3 experiments/arm64/record-replay/vprr1_qemu_record_replay.py selftest
```

Native public synthetic experiment, when dependencies are available:

```bash
python3 experiments/arm64/record-replay/vprr1_qemu_record_replay.py native --out out/cre-arm64-rr
```

CI: [native fixture workflow](../../../.github/workflows/cre-arm64-record-replay.yml), read-only checkout, public Ubuntu runner, finite timeout, positive+negative checks, raw artifact retention. To inspect actual outcome use GitHub Actions run/job and retained artifact IDs for **the exact PR head**. Static syntax and offline selftest do not imply native execution.

## Scope and gate

Synthetic compiled guest and exact-pinned public Debian installer kernel (network download); no Meta firmware. Replay behavior and strict receipt checks do not prove external hardware fidelity or hostile-target containment.

**Admission requirements remaining:** prove rights/licensing; read back exact CRE CI run, job execution, negative controls and artifacts; pin tested QEMU binary and source dependencies; independently verify effect and safe retirement; update private SOURCE_LEDGER and DLE. Producer PR remains unmodified and owning target DLE stays active.
