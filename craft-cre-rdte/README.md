# Craft Anything × QEMU CRE — RDTE workflow set

Disposable RDTE venue on public free-tier GitHub Actions for the
Craft Anything × QEMU CRE lane. Venue proven by the
`craft-cre-probe` workflow (run 51805642582: `/dev/kvm` present,
permission step effective, synthetic guest booted under **kvm**
acceleration, marker captured).

`.github/workflows/craft-cre-rdte.yml` carries four jobs, each on
`ubuntu-24.04`, each uploading a per-job result JSON with per-step
verdicts; a `summary` job collects them:

| Job | What it proves |
|---|---|
| `craft-build` | Craft Anything CLI builds from upstream commit `1ef34927` with a Cargo.lock-keyed cache, and the binary runs. |
| `plugin-gate` | The Rung 0 CRE plugin (in `plugin/`, with synthetic stub tools — see `plugin/README.md`) passes its 8/8 synthetic qualification, registers in the built Craft CLI with consent on, answers a through-Craft Deep-mode `doctor` call with a Craft evidence record (`engine: plugin:qemu_cre`), and is refused in Clean room. |
| `qemu-pinned` | QEMU **10.0.13** (the CRE pin) builds from the official qemu.org tarball (SHA-256 recorded; signature/checksum verification recorded by method) and boots the synthetic boot-sector guest in `qemu-guest/`; the result JSON names the acceleration actually used (`kvm` or `tcg` — never silent). |
| `ghidra-candidate` | Ghidra **12.2 — CANDIDATE, not the CRE pin** (the Ghidra pin remains UNKNOWN) — downloads from the official NationalSecurityAgency/ghidra release (SHA-256 recorded and verified against the release's published hash where present), runs `analyzeHeadless` on the synthetic target in `ghidra-target/`, and produces a function listing + decompile snippet via `ghidra-scripts/ListFuncs.java`. |

Everything here is public or synthetic. The real CRE tools stay in
the private local tools directory; the plugin's CI paths point at
in-repo synthetic stubs (substitution documented in
`plugin/README.md`).

Trigger note: the workflow carries `workflow_dispatch` plus a
branch-scoped `push` trigger for `craft-cre-rdte-probe` only — the
same pattern as the probe, for the same reason (GitHub only registers
a workflow for dispatch once it exists on the default branch; this
lane lives on its branch behind draft PR #108, unmerged). Remove the
push trigger once the workflow lands on a default branch.
