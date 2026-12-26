# Synthetic 512-byte boot-sector guest (GNU as, .code16).
# Initialises COM1 at 115200 8N1 and writes the marker
# CRAFT_CRE_PROBE_MARKER_OK to the serial port, then halts.
# Shared by the craft-cre-probe workflow and the qemu-pinned job of
# craft-cre-rdte.yml. Build:
#   as -o boot.o boot.s
#   ld -Ttext 0x7c00 --oformat=binary -o boot.img boot.o   (512 bytes)
    .code16
    .text
    .globl _start
_start:
    xor %ax, %ax
    mov %ax, %ds
    mov %ax, %ss
    mov $0x7c00, %sp
    # COM1 init: 115200 8N1
    mov $0x3f9, %dx
    xor %al, %al
    out %al, %dx
    mov $0x3fb, %dx
    mov $0x80, %al
    out %al, %dx
    mov $0x3f8, %dx
    mov $0x01, %al
    out %al, %dx
    mov $0x3f9, %dx
    xor %al, %al
    out %al, %dx
    mov $0x3fb, %dx
    mov $0x03, %al
    out %al, %dx
    mov $msg, %si
next:
    lodsb
    test %al, %al
    jz halt
    mov %al, %ah
wait:
    mov $0x3fd, %dx
    in %dx, %al
    test $0x20, %al
    jz wait
    mov %ah, %al
    mov $0x3f8, %dx
    out %al, %dx
    jmp next
halt:
    hlt
    jmp halt
msg:
    .ascii "CRAFT_CRE_PROBE_MARKER_OK\r\n\0"
    .org 510
    .word 0xaa55
