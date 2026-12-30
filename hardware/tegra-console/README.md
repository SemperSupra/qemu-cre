# cre.tegra.console/v1

Experimental hardware fixture for CRE qtest consumers. GPL-2.0-only original
code. Synthetic inputs only. No release admission, guest boot, migration,
hardware access or GPU execution. CRE maintainers own admission. Independent
branch from 933abd21bd0e686af32e4639321b8d087b0b38f4. Use the reviewed Git
commit as producer ID. Reproduce in this directory with gcc -Wall -Wextra
-Werror test.c -o /tmp/model then /tmp/model and python3 profiles.py.
The workflow builds an isolated QEMU 9.2 tree at ae35f033b874c627d81d51070187fbf55f0bf1a7.
Run python3 qtest.py /path/to/that/qemu-system-aarch64 for MMIO validation.
System tests require successful execution on all four machine types.

| Fixture | Candidates | Implemented register subset |
|---|---|---|
| cre-t210 | Nano P3448 0003, 0000 (B01 first), 0002 | UARTA 0x70006000 |
| cre-t194 | AGX Xavier including legacy and Industrial | UARTA 0x03100000 |
| cre-t234 | Orin Nano and AGX Orin including Industrial | UARTA 0x03100000 |
| cre-t264 | Thor T4000 and T5000 | one UTC TX bank 0x0c4e0000 |

Profiles describe scope only. Super is a kit configuration. The fixtures use
one generic Cortex-A57 and 1 MiB scratch RAM at zero for probing only. UARTA is a probe point, not a claim about carrier console
routing. Four-byte register spacing, immediate TX drain and zeroed reset state
are model assumptions. Only the first 64 bytes of UARTA are mapped. UTC has
enable, data, empty and occupancy only. No RX, IRQ, DMA, BPMP or clock model.
Unsupported operations return a transaction error. Hex TX events go to stderr.
Tests exercise divisor aliasing and disabled TX before accepting CRE output.

Sources for independent implementation and profile inventory

- Linux f69035c81d74357401522b7e4275fa6d7f482a85 arch/arm64/boot/dts/nvidia/tegra{210,194,234,264}.dtsi,
  drivers/tty/serial/tegra-utc.c and standard 8250 register semantics.
- https://developer.nvidia.com/embedded/lifecycle
- https://docs.nvidia.com/jetson/archives/r36.4.4/DeveloperGuide/IN/QuickStart.html
- https://github.com/SemperSupra/agent-dispatch/pull/1217 at
  0a159f2f3901b1a60c7ce6e59365a506ef781cf3, run 46481348614.
  profiles.py reconstructs six AArch64 ioctl constants from measured fields.
  This checks historical reference consistency only. No ioctl is issued.
  T194, T234 and T264 must supply separate evidence.

The maxwell-reference job independently assembles the pinned public R01,
R76, R77 and R78 Go sources from SemperSupra/agent-dispatch in disposable
runner storage. Go 1.22+ and the race detector execute a fixed five-word
compare/add/store reference over 3,552 input combinations. This is a CPU
oracle for future T210 guest comparisons. It does not schedule GPU work or
qualify another generation. No donor files are redistributed in this PR.

Run bash guest.sh /path/to/qemu-system-aarch64 with AArch64 GNU binutils,
GNU timeout and Bash. Two independent TCG cold starts per fixture must
observe the exact TX pair after a guest status read. The guest waits at
WFI and the harness requires timeout exit 124. This does not test warm reset.
