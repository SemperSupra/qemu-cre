# Synthetic guest investigation

This public CRE-11/12/13 experiment runs one original x86 reset ROM in two
seven-trial panels. The first uses 7 + 5. The second uses 250 + 22 to include
8-bit wraparound. The two clean trials bracket a permuted series of four
single-bit errors and one omitted output. Every trial starts on a fresh
paused QEMU process. The final clean trial tests restoration on a fresh boot.

The guest loads two bytes, adds modulo 256, encodes the result by XOR with
0x5a, and writes to the synthetic debug console. It writes the loaded bytes,
sum, encoded value and completion marker to a five-byte RAM window. A
separate seven-byte configuration window supplies operands and intervention
masks. Only the evaluator sees the intervention. A deterministic Python
process receives a single `cre.sample/v1` on stdin with operands, loaded
values, sum, encoded value and observed output. It runs with an empty
environment and disposable working directory. Inputs contain no label, mask,
seed, path or trial number. This is input separation for a fixed rule, not a
sandbox for an untrusted program or a learned investigator.

The rule reports the first observed divergence or abstains on missing output
when no earlier divergence is evident. A correct label is insufficient by
itself. The grader reconstructs the expected byte sequence from each
controlled intervention and checks raw RAM, debug output, the diagnostic
rationale, QMP transcript, process identity and exit. The RAM samples are
guest-generated evidence. The port file is read independently on the host.
Both channels share QEMU. Process retirement covers the immediate child.

## Reproduction

Parent [#12](https://github.com/SemperSupra/qemu-cre/pull/12) at
`5b621d2e6cabb4487b357dd480f23788496f1306` supplies the existing Go
`crebind` observer. Its connection reads QMP status and makes no guest
execution claim. The separate QMP control channel starts and stops the
synthetic guest. The R8 guestless verifier does not apply to these records.

Use the read-only public workflow in this repository for native panels.
It requires Linux x86_64, QEMU x86 with TCG, Go, GNU binutils and Python 3.
No private inputs, disks, guest network, external targets or stock firmware.
The ROM, runner and rule are original fixture code. Parent rights, consumer
admission and release remain separate maintainer decisions.

Run the offline controls and replay one extracted panel from the matching
source revision. Get coordinates from the provider checkout and job log.
Verify archive digest and member list before replay.

```bash
python3 -I -B qualification/investigation/test_diagnose.py
python3 -I -B -O qualification/investigation/test_diagnose.py
python3 -I -B qualification/investigation/replay.py out/panel \
  --run "$RUN_ID" --attempt "$ATTEMPT" --checkout "$CHECKOUT" --seed 1
```

These fixtures neither grant execution authority nor establish a live CRE
workspace connection. They do not measure performance on unfamiliar faults.
