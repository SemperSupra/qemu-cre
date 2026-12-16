# R8 — same QEMU peer before and after bounded synthetic effect

Authority: [QEMU CRE private CPE #8](https://github.com/SemperSupra/qemu-cre-private/issues/8). Parent implementation: [R7 PR #9](https://github.com/SemperSupra/qemu-cre/pull/9) at exact source head `f1a667d6b1437e26c637c22e55e44c88aff8e36f`; ancestor R6 #8 and R4 #7 remain drafts. R8 is an isolated source-safe branch and **not a released interface**.

## Experiment
Start one paused, guestless QEMU x86 q35 TCG process in a private scratch directory with no disk, guest code, NIC, firmware or external effects. Establish exact read-only QMP peer evidence with the existing R7 Go `crebind` command, which on the **same Unix connection** uses Linux SO_PEERCRED, /proc PID/start ticks, executable-byte SHA-256, direct socket inode and host boot ID, and validates QMP greeting/status/version. Then send one negative wrong-port QTest operation and three positive ISA debugcon I/O bytes; independently read back the bytes `CRE` from the host-owned scratch file. Establish R7 QMP peer evidence **again after the effect** while the same process is alive; require pre/post PID, ticks, executable, socket inode, host boot ID and UID/GID equality. Finally request termination through the host-owned process handle, independently reap the immediate QEMU child and retain the original QMP, QTest, process and effect records.

The new receipt is `cre.qemu.bound-joined-io/v1`. Two peer objects (`peer_pre`, `peer_post`) remain separate evidence with `authorization:NOT_ESTABLISHED`, `workspace_connection:NOT_CONNECTED`, `guest_execution:NOT_OBSERVED`, `descendant_retirement:NOT_ESTABLISHED`. The two QMP reads originate from separate sessions but are each peer-bound to the same process and socket incarnation. QMP and QTest share QEMU internals; they do not prove physical independent sensing or a real guest effect. Both pre/post observations may be synthetic in offline tests, which never count as native qualifications.

## Use

```bash
python3 qualification/qmp/bound_effect_witness.py selftest
python3 qualification/qmp/verify_bound_effect.py selftest
python3 qualification/qmp/bound_effect_witness.py native --out out/cre-qmp-bound
python3 qualification/qmp/bound_effect_witness.py verify --out out/cre-qmp-bound
python3 qualification/qmp/verify_bound_effect.py verify --directory out/cre-qmp-bound
```

The first two commands are offline, false-evidence-negative checks. Native commands require Go 1.23+, Python 3, Linux /proc, and installed public QEMU x86. Human CLI help, automation JSON exit codes and agent-readable receipt fields use the same source; no new API, scheduler or lease issuer is created. Direct standard free-tier public GHA is the qualified execution venue, with read-only checkout, finite time and original artifact retention. Independent readback must bind to the **exact PR head** and original provider artifact, not rerun an unpinned test.

## Admission boundary

This advances a C2-like **synthetic joined evidence mechanism** beyond R6 and R7. It **does not** close C1: no independent external executor assignment or broker grant is connected to the existing CRE workspace, and matching process identity is not authorization. It is not C3 UI/UX/API/agent runtime connectivity, C4 release, firmware emulation, device fidelity, hardware-effect verification, full descendant retirement or stock OS boot. Keep PR draft until exact native GHA, external raw artifact verifier, source rights and parent DAG are independently reviewed. EN/DE/TH and accessible human UI remain a **later actual-workspace integration** gate, not inferred from CLI JSON.

## Original bytes and offline replay

The revised producer saves the exact successful UTF-8 output from each peer
probe in `peer-pre.json` and `peer-post.json`. Earlier R8 runs reserialized these
objects. Their original stdout cannot be recovered from those files. In both
formats the receipt embeds decoded objects, so replay checks values and types
while allowing different whitespace and object key ordering. It cannot prove
who produced a file or that a historical file contains the original stdout.

Run both readers against the synthetic fixtures without QEMU or Go on Linux.

```bash
python3 -I -B qualification/qmp/test_bound_replay.py
python3 -I -B -O qualification/qmp/test_bound_replay.py
```

The two readers reject duplicate decoded keys, nonfinite numbers, type changes
across records and UID/GID values outside the unsigned 32-bit range. Replay
expects a stable directory of regular files, rejects final-component symlinks
and reads at most one byte past each limit (65,536 bytes per JSON file and
128 bytes for the host effect). Probe output length is checked after capture.
The CLI tests use synthetic files and a local stand-in for the probe process.
They establish replay consistency only. Native qualification requires separate
run and artifact evidence for the tested revision.

## Optional Linux phase observer

The public native job starts a separate Python process with a prebuilt
`crebind` from the same checkout. The producer waits at each step until that
process has sampled the live host file through one open descriptor. The
observer checks its device and inode against the path on every sample.
The host file and process state must match at both ends of each interval.

| Phase | Host bytes | QEMU process | Additional QMP connection |
| --- | --- | --- | --- |
| Before QTest | Empty | Live | Yes |
| After wrong port | Empty | Live | No |
| After expected write | CRE | Live | Yes |
| After reaping | CRE | Exited | No |

The observer opens a Linux pidfd before the first sample, checks the process
parent and reads start ticks and executable digest from procfs. Both additional
QMP reads must match the corresponding original peer files byte for byte.
Equal pre/post bytes are valid. Each occurrence digest includes the session,
checkout, runner coordinates, sample phase, file identity, process state and
clock readings. The observer uses a local monotonic clock for order and an
unverified wall clock for comparison with the job log.

Run the offline controls on Linux with Python 3.11 or newer.

```bash
python3 -I -B qualification/qmp/test_phases.py
python3 -I -B -O qualification/qmp/test_phases.py
```

The optional native flag `--observer-probe` takes the absolute path to the
built probe. Use a fresh output directory. In addition to the R8 files, retain
`phase-witness.json`, `observer-pre.json` and `observer-post.json`. To replay
offline, obtain the run ID, attempt and actual checkout commit from the
provider and the observer executable digest from the build log.

```bash
python3 -I -B qualification/qmp/verify_phases.py --directory out/cre-qmp-bound \
  --run-id "$RUN_ID" --attempt "$ATTEMPT" --checkout "$CHECKOUT" \
  --probe-sha256 "$PROBE_SHA256"
```

The observer and producer share a host and Go probe implementation. A digest
can detect changes against retained records. It cannot authenticate the
source of a replacement set of records. Four samples do not establish the
file contents between samples. A pidfd covers only the immediate process.
These checks grant no assignment, authorization or workspace connection.
