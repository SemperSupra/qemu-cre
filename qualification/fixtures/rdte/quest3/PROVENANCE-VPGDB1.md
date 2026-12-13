# R3 native ARM64 QEMU/GDB/QMP/UART sensor source intake

Source exact publicly accessible [SemperSupra/agent-dispatch PR #1557](https://github.com/SemperSupra/agent-dispatch/pull/1557) at `672eccb3c84c96b345a5c72873f9e8e60836419a`. Both files transferred without modifications; synthetic generated guest and independently SHA-pinned Debian ARM64 installer Linux kernel, not proprietary Quest/Horizon source or stock OS.

| Original public file | Git blob SHA |
|---|---|
| `rdte/quest3/vpgdb1_qemu_cross_vantage.py` | `c19865859f9749122071b3ae6021ac2a8148fb6e` |
| `rdte/quest3/b04b2_cgroup_native.py` | `7bc848fc7d0afccd0d9bda4f33251c7a1d7a333b` |

This test exercises original Linux guest cgroup positive/negative controls and a bounded private Unix socket GDB single-step; external QMP pause/resume, guest UART and host QEMU process exit. QEMU `-d in_asm` emits *translation* evidence, not executed-instruction evidence; GDB socket is not an authorization boundary. `cre-workspace` QEMU adapter remains NOT_CONNECTED. Source consumer owns Quest/Horizon target claims.

Public GHA outputs only the derived synthetic receipt, not kernel, initramfs or raw debug transcript. No full QEMU/CRE product qualification, QEMU power management/RF/actual hardware claim or source project closure from this source import.
