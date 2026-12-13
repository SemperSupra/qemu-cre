# R7 C1a: exact QMP peer/process identity — synthetic preflight

**Status:** source candidate in a child PR. **No assignment admission, CRE workspace connection, guest effect or QEMU peer attestation.** Owning [private CPE #8](https://github.com/SemperSupra/qemu-cre-private/issues/8); engineering parent [public R6 #8](https://github.com/SemperSupra/qemu-cre/pull/8) HEAD 6cea3e5dbe3e3c7481355c5abc517bb1b168536e, stacked on R4 observer #7 HEAD b83e6dc562c3004b1c82a2c0432c812aad469d5b. This R7 child must not merge before its ancestors are admitted. The test target is public stock synthetic QEMU, not Meta/Quest/Pi/FRITZ/WRT.

## Why this differs from R4/R6

The original QMP observer proved protocol negotiation and bounded read-only status but did NOT tie the peer to a particular parent-owned process. R6 verified its own host launch and effects, but a QMP greeting alone did not authenticate the observed process. R7 lets the caller supply independently obtained candidate identity and verifies on the SAME Unix connection:

- Linux SO_PEERCRED PID/UID/GID for the QMP peer, matched to a pinned expected PID.
- Exact /proc/PID/stat starttime (field 22) **before and after** observation, detecting straightforward PID reincarnation.
- Actual process executable bytes via /proc/PID/exe, SHA-256 **before and after**, matched to the expected hash. Bounded maximum 128 MiB.
- Direct Unix socket path (not a symlink), original inode and a non-group/world-writable immediate directory, checked before and after the observation.
- Host boot ID and the existing QMP greeting/query-status/query-version returned on that SAME credential-checked connection.
- No QMP arbitrary command router, process creation, memory write or actuator.

The caller-provided identity is a **candidate**. It is not proof that the caller owns the process or that an assignment is authorized. A matching PID/hash and Unix peer can be an unrelated process or a malicious test server; QMP protocol is not cryptographic attestation. Namespace/custody, symlink-replacement races outside observation, ancestor directory controls, peer privilege changes, command admission and the external broker/lease remain separate gates. The output always returns authorization=NOT_ESTABLISHED, workspace_connection=NOT_CONNECTED, guest_execution=NOT_OBSERVED and descendant_retirement=NOT_ESTABLISHED, including when identity_bound=true.

## Human, automation, agent interfaces

On Linux with Go >= 1.23, inspect supported flags with:

    go run ./cmd/crebind -help

Supply an approved owner's exact read-only candidate socket, PID, /proc start ticks and SHA256 binary digest:

    go run ./cmd/crebind -socket /path/to/owned/qmp.sock -pid 1234 -start-ticks 5678 -exe-sha256 <64-lowercase-hex> -timeout 8s

The command returns typed JSON on stdout and nonzero exit on invalid or nonmatching identity. Do not copy a PID or executable hash from a separate session. The source schema is cre.qmp.peer-binding/v1; it embeds the unmodified cre.qmp.observation/v1 object. Machine keys remain English/stable; human documentation may be localized separately in EN/DE/TH. Agents may inspect the evidence, but **cannot obtain execution authority** by calling this tool.

Direct public GHA workflow cre-qmp-peer-identity.yml runs Go race/vet with source-known forged-peer, wrong PID/starttime/hash, fake protocol, symlink and mutable-directory negatives. A separate native Ubuntu job actually launches one paused guestless QEMU q35 with network disabled and no firmware, verifies identity on a live QMP socket, checks stale PID/ticks/alias refusals, retains original artifacts, and verifies owner process retirement. No private GitHub Actions minutes or external provider dispatch.

## Critical-path handoff

The accepted next step is **not another observer**: C1a must pair the reviewed adapter revision with an *independently admitted existing external execution assignment* (Agent Dispatch/IaC/personal-ops authority), plus parent-owned process/socket provenance and expiry checks. C1b must project only verified connected states in the existing private workspace, preserving closed API 1.1 and actual EN/DE/TH/keyboard/AT behavior. C2/C3 require an actual controlled CRE workspace QEMU session with independent effect evidence and protected retirement before promoting connectivity. R7 alone cannot close those gates. Preserve original source branches, rights review and private-source boundaries.
