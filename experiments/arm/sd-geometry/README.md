# Linux SD request geometry on the emulated Pi 2B

This MIT experiment runs the shared public kernel and device tree with a
fresh synthetic card, a static initramfs and explicit multithreaded TCG.
Each of two cold launches requests 64, 200 and 256 sectors in order at
LBAs 1024, 4096 and 8192. Each request uses a single aligned direct read.

On a disposable Ubuntu 24.04 host install qemu-system-arm, curl, python3,
gcc-arm-linux-gnueabihf and libc6-dev-armhf-cross. Run
`bash experiments/arm/sd-geometry/run.sh` from a fresh checkout. To replay
an archive, extract the contents under `evidence/` and run
`python3 experiments/arm/sd-geometry/geometry.py replay` from the same root.

The JSON output separates buffer CRC and Linux read counters from the MMC
requests actually observed. A missing trace or ambiguous read chain reports
`unknown`. Only contiguous starts with matching opcode, 512-byte blocks,
completion lengths and successful status qualify a shape. The kernel trace
covers one system call at a time. QEMU commands in each stderr are a separate
whole-boot observation and can include unrelated card traffic. No timing,
physical transfer or OS compatibility claim follows from a successful read.

The 4 GiB run keeps the first 8 MiB and extends the raw image with a
sparse zero tail. The kernel, DTB, guest program, read offsets and data
construction are unchanged. The entire backing is hashed before, between
and after launches. Use Python 3.11+. Run
`python3 experiments/arm/sd-geometry/card_trace.py evidence`
on either size to check for single-chain evidence. This additional gate
requires the expected SD or SDHC identification, tag and request object,
one matching CMD18, a matching stop, all model byte addresses and sizes,
exact Linux accounting and expected CRC. It intentionally fails if the
guest splits the read or the QEMU build lacks the required trace events.
The joined result uses ordering and argument equality, not a shared
controller transaction identifier. It cannot certify IRQ timing.
