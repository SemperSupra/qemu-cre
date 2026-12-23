# Linux direct SD reads with serial capture windows

Standalone CRE-03/13 experiment `cre.linux.sd-read/1` for two emulated
board profiles. The guest, harness and verifier are original MIT code. The
kernel, board description and accompanying Linux license and source reference
use the public pins from [the earlier Linux experiment](https://github.com/SemperSupra/agent-dispatch/blob/e34f3bfbffc617e379be6b73cb30126f880ff9cb/.github/workflows/cre-raspi-system-qualification.yml).
Only the public SHA-pinned GPL inputs are downloaded. The job retains reports,
commands, hashes and logs. It excludes the kernel, device tree, initramfs,
card and tool binaries.

On a fresh Ubuntu 24.04 checkout with qemu-system-arm, curl, Python 3 and the
profile's GNU cross compiler and cross libc development packages, run
`bash experiments/arm/linux-sd-read/run.sh raspi2b` from the repository root.
Use a fresh checkout for raspi3b. Replay a downloaded artifact in a disposable
folder with `python3 experiments/arm/linux-sd-read/verify_sd.py raspi2b DIR`.
Exit zero writes result.json. An unsuccessful invocation leaves raw evidence
for diagnosis. The pinned parent provides the QMP loop, now shared by the two
experiments. Neither script is a connected CRE actuator.

A static PID 1 uses the bound controller's own block device, with no file
system on the synthetic 8 MiB disk. Two fresh snapshot trials bracket a boot
with the disk omitted. The reader checks a single sector and two 64-sector
reads against independently generated CRC32 values and Linux block counters.
CRC32 is an error check. It cannot authenticate a disk. A successful absent
case only means the bound driver had no matching device during the polling
window. Host elapsed time and guest polling time can differ.

Serial observations use host monotonic timestamps, byte offsets and prefix
hashes, taken between the continue acknowledgement and a second status query
before quit. Later serial bytes cannot supply a missing result. The sample
times are upper bounds on when those bytes became available. There is one
QMP connection, so no reset correlation or independent retirement claim.
The verifier rejects incomplete windows, substituted channels, wrong media
claims, repeated epochs, changed read results and missing exit. Each release
decision remains with the owning project. Only a pinned passing run plus
original evidence review qualifies this public synthetic configuration.
It does not establish a distribution boot, login, hardware or DMA fidelity.

## Pi 2B time and scheduling comparison

The first 48-second run stopped before the first guest report even with
the card omitted. This successor sets a 120-second limit for each guest.
The three named trials use `SD_TRIAL=single` (original single-thread TCG),
`multi` (multi-thread TCG) and `onecpu` (single-thread TCG with only one
online Linux CPU via `maxcpus=1`). These are diagnostic variants of the
same guest. The latter does not qualify four-CPU operation. An incomplete
first observation ends that arm. Only a full three-case arm can pass.
The retained command line and boot log identify the trial. A timeout is
a bounded lack of evidence. It does not identify a failed device.

## Same-host ARMv7 control

Use `bash experiments/arm/linux-sd-read/run.sh raspi2b paired` on a fresh
checkout. This compares default, explicit single, explicit multi and default
again on one host. It measures the number of distinct host thread IDs from
QMP query-cpus-fast for the four virtual CPUs before each continue. The
48-second window matches the earlier short trial. It does not substitute for
the three-case absent-card protocol. From a disposable artifact copy run
`python3 experiments/arm/linux-sd-read/paired.py DIR`. A bounded missing
report is retained as NO_COMPLETE_REPORT with exit 2, even if other modes
passed. Compare paired.json, QMP captures and the original UARTs per case.
Do not infer the effective default from an omitted command-line option.
