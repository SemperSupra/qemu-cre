# Pi synthetic disk control

Run python3 check.py inside an empty scratch directory on an isolated Linux test worker with e2fsprogs. The script writes receipt.json in that directory. Standard library only, MIT. No root privileges or guest image required. The fixture streams the board’s partition geometry and a synthetic ext4 volume to SHA-256. It checks readback and e2fsck, compares delayed builds, and changes one payload byte. Fixed time and directory hash seed apply to these four paths only. No full guest, service or physical board inference.

[Run 53142401552](https://github.com/SemperSupra/qemu-cre/actions/runs/53142401552) used Ubuntu 24.04, e2fsprogs 1.47.0-2.4~exp1ubuntu4.1. Four fixed builds matched across two allocations. Preserve the generating workflow at a6fb323facaac839327914cda858df9613958c19. The test makes no change to default CI.
