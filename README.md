# QEMU CRE — Composable Recovery Engineering

CRE has **two coordinated products**: (1) an instrumented runtime for multi-vantage reversing, recovery and debugging; and (2) monitored embodiments for agents, harnesses and tools, each independently identified, observed, bounded and retired. QEMU is a primary experimentation substrate, not the entire product. CRE is **not** a new job broker, credential issuer, general provider catalog or firmware mirror.

## Start here

| Audience | Public entry point | Current truthful state |
|---|---|---|
| Human investigator | [Architecture](docs/ARCHITECTURE.md), [capability declarations](registry/README.md) | Synthetic declarations and source pointers, not a connected QEMU workbench |
| Automation | `go run ./cmd/crectl validate registry/capabilities` | Read-only offline validation (no QEMU launch or effects) |
| Agent/integrator | `cre.capability/v1` JSON and [admission contract](docs/CONTRIBUTING.md) | Candidate/discovery metadata only; no effect authorization |

**Authoritative private DLE/CPE:** [qemu-cre-private#1](https://github.com/SemperSupra/qemu-cre-private/issues/1). **Public R1 issue:** [qemu-cre#1](https://github.com/SemperSupra/qemu-cre/issues/1). Existing original CRE work at [ghidra-tools](https://github.com/mark-e-deyoung/ghidra-tools) and independent public experiments at [agent-dispatch](https://github.com/SemperSupra/agent-dispatch) remain historical producers and must be reconciled by exact source and custody; their success does not make this workspace connected.


## Candidate QMP read-only observation interface (draft)

[CRE R4 QMP observer](docs/R4_QMP_OBSERVER.md) is a source-visible **candidate** interface for humans, automation and agents; it is not released or connected to the interactive CRE workspace. For an explicitly authorized local Unix QMP socket, `go run ./cmd/creqmp -socket /absolute/owned/qmp.sock -timeout 8s` returns JSON (`cre.qmp.observation/v1`) containing QEMU-reported status/version with `guest_effects:false`. Go integrations may call `pkg/qmpobs.Observe(ctx, socket)`; callers must independently authorize/identify the socket and its owner. No guest or process actuation is available through this interface. To inspect syntax, arguments and failure semantics: `go run ./cmd/creqmp -h`. For bounded public synthetic verification see [workflow](.github/workflows/cre-qmp-observer.yml) and [PR #7](https://github.com/SemperSupra/qemu-cre/pull/7); native workbench integration remains `NOT_CONNECTED`. Errors return nonzero with refusal diagnostics, never a fabricated PASS.

## Capability workstreams

| Engineering area | Intended path | Status |
|---|---|---|
| Runtime and QEMU integration | `core/`, `upstream/` | source census; adapter not connected |
| Cross-vantage sensors and actuators | `vantage-points/`, `sensors/`, `actuators/` | public experiment intake |
| Protectors, devices and accelerators | `protectors/`, `hardware/` | fixture intake |
| Causal analysis and experiments | `causality/`, `experiments/` | contract/design intake |
| Ghidra/GDB/QMP/QTest integrations | `integrations/` | source-intake candidate |
| Capability metadata and SDK | `registry/`, `sdk/` | **offline validator implemented in this slice** |
| Human, automation, agent interfaces | `interfaces/` | original limited Linux workspace is outside this new repo pending migration |
| Independent qualification | `qualification/`, `foundry/` | foundation Go test/validation workflow in this slice |
| Monitored execution embodiments | `embodiments/` | contract and producer intake; no broker or actor control claimed |
| Evidence and provenance | `evidence/` | source pins, future witness admission |

Paths without implementation files are **planned destinations**, not installed modules. See [architecture](docs/ARCHITECTURE.md) and [contribution/admission rules](docs/CONTRIBUTING.md).

## Test this self-contained public foundation

```bash
go test ./...
go run ./cmd/crectl validate registry/capabilities
```

No QEMU, Ghidra, proprietary firmware, private repository access or networking is required for these tests. A passing test **does not** qualify a native runtime connection, a target boot or provider retirement.
