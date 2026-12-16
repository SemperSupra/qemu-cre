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
