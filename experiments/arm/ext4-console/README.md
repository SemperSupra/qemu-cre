# ARM ext4 serial console control

Original MIT experiment for CRE-03/13. The standalone reader emits
`cre.arm.ext4-console/1`. Its ancestors provide the public Linux input pins,
QMP capture and serial window reader. This experiment runs a real Linux kernel
and systemd on a purpose-built Debian trixie armhf root. The builder extracts
dependency-resolved Debian packages without executing their maintainer scripts.
It records the resolved builder digest and package checksums. No distribution
image or package is published. Later archive updates can change these inputs.

Run on a disposable standard Ubuntu 24.04 machine with Bash, Docker Engine,
Python 3 and qemu-system-arm. From a fresh checkout, use
`bash experiments/arm/ext4-console/run.sh raspi2b` or substitute raspi3b.
Run `python3 experiments/arm/ext4-console/verify.py raspi2b DIR` on a
disposable copy of the evidence. A failed gate returns nonzero. See the
original UART and QMP records on failure.

A direct kernel boot should mount partition 2 of the generated SD disk.
The guest observer only reads the OS identity and existing getty generator
links. It never writes a login prompt or submits input. Two independent
launches surround a no-disk control, all with four emulated CPUs and
multithreaded TCG, no network and no device passthrough. Each data arm must
reach a serial prompt before quit. QMP and host prefix hashes bound when
serial data was available. No authenticated session, private target, reset
correlation, hardware fidelity or integrated CRE acceptance is claimed.

For Pi 3B, install device-tree-compiler. A 90-second original-tree launch
precedes the other three launches. Only on those three, fdtput disables
the Bluetooth child of the PL011. Sorted DTS comparisons must show just
that property change. The two attached tree variants reuse the same
snapshot backing file, kernel and arguments except the DTB path. Compare
the serial bus child, /dev and sysfs, generated unit, banner and prompt.
This changes availability of the UART and makes no Bluetooth fidelity
claim. The observer reads those indicators from a basic.target service
and writes directly to /dev/console. No getty is forced. The original
tree is expected to register a serial child without a userspace tty.
This bounded observation does not rule out a later transition.

Version 2 adds an observer that runs the packaged getty generator with the
original arguments, reports its exit and output links to the console and
returns its exit code. This is an instrumented profile. The later service
also records actual MMC paths. For the original Pi 3B tree expect no
generated serial link. For the exposed PL011 expect exactly one matching
link plus a later tty, unit and banner. A separately identified mmc1 IRQ
timeout holds the combined result with exit 2 even when the console
experiment completes. Unknown and root-controller timeouts always fail.
Review device warnings even on a completed console control. This exercise
does not qualify the other peripherals. For recorded service-only samples
of the previous revision, call replay(board, path, early=False) on the
original observation directory. The regular CLI always requires the new
instrumented profile.
