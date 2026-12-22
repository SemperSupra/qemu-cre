# Stock block-device functional fixture

Run `as --32 boot.S -o boot.o`, `ld -m elf_i386 -Ttext 0x7c00 --oformat binary -e _start boot.o -o boot.bin`, then `python3 run.py ide` or `python3 run.py virtio-blk` in a disposable directory with stock QEMU x86 and SeaBIOS installed. Each invocation resets the image. No external guest, network, secrets, or target input.

The BIOS EDD test reads the exact initial sector, writes a new 512-byte pattern at LBA 1 and reads it back. A separately launched VM must observe the new pattern. The host checks both full images (including the boot sector and adjacent guard sector) and stage-specific serial receipts plus bounded debug-exit status. Each controller has an independent hosted job. A successful result qualifies only this firmware-visible storage operation under the observed stock emulator version, not Linux drivers, actual device timing, physical fidelity, crash durability or release acceptance.
