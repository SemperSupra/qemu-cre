# R4 bounded QMP read-only observer (candidate)

**State:** Go adapter candidate. Offline synthetic peer suite executed locally (Go 1.23.2, normal go test and go vet passed); direct native public GHA must still be read back and admitted. This is **not** a CRE workspace ↔ genuine QEMU/Observatory connected product.

## Purpose and discovery

The first reusable, minimal QMP observation interface in the new CRE repository. Does not replicate the existing Observatory, VM launcher, execution broker, API authority or DLE. A host operator provides an **explicit, authorized absolute Unix socket**, already owned by a QEMU process. The CLI only performs QMP negotiation followed by query-status and query-version and returns a versioned JSON observation. It never writes guest memory, changes virtual hardware, sends QMP quit, starts/stops a process, or grants action authority.

- Human: run go run ./cmd/creqmp -h, then inspect JSON/status or a refusal error.
- Automation: run go run ./cmd/creqmp -socket /absolute/owned/qmp.sock -timeout 8s and parse stdout JSON; nonzero exit indicates refusal.
- Agents: discover the same CLI and package interface, with explicit prerequisites, status and non-claims; this does not mint an MCP effect permission.
- Go callers: pkg/qmpobs.Observe(ctx, exactSocket); no implicit socket scanning or privileged fallback.

Output cre.qmp.observation/v1 includes status, running, QEMU-reported version, count of asynchronous events, protocol_handshake:true and **guest_effects:false**. The protocol is self-reported by the endpoint: it does not authenticate the QEMU executable, prove live guest instruction execution, establish host incarnation, independently observe host effect, confirm the owner of the Unix socket, or prove retirement.

## Failure/refusal behavior

Refuses relative paths, symlink/regular-file endpoints, absent sockets, malformed/oversize JSON, invalid version greeting, missing/misbound QMP reply IDs, QMP command errors, wrong status shape, version mismatch, event overflow, timeouts and nil return envelopes. Single-connection bounded experiment, no built-in reconnection loops. Fixed finite allowlist; no arbitrary command dispatch.

## Public synthetic native evidence venue

[Go protocol and native qualification workflow](../.github/workflows/cre-qmp-observer.yml) uses standard Ubuntu 24.04 public GHA only; no secrets, private repos, VM media or original firmware. First job executes synthetic peer denial tests and race/vet. Second job installs stock QEMU, launches **one paused guestless x86 Q35 TCG process** with networking disabled, reads status/version via actual QMP socket, and externally observes host-owned SIGTERM and process exit. Logs are retained; recorded host QEMU binary/hash helps bind venue.

Passing this is scoped to generic read-only QMP observer + host-owned lifecycle witness, **not** completed R1 CRE product integration. Critical C1→C4 path still requires independently admitted runtime assignment, joined external effect evidence, workspace/UI/API/agent projection and versioned consumer pin under [private DLE #1](https://github.com/SemperSupra/qemu-cre-private/issues/1). Do not merge/admit release based solely on a green synthetic test.

New first-party candidate code has no SPDX release notice; exact licensing/release rights still require repository-level owner decision before external distribution assumptions.
