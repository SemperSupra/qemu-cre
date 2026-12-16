/* Original public synthetic 16-bit guest. Build a 64 KiB reset ROM.
 * The evaluator supplies two operands and one-site fault masks in RAM.
 * No disk, network, OS, peripherals other than synthetic debug output.
 */
.code16
.global _start
_start:
    cli
    xorw %ax, %ax
    movw %ax, %ds
    movw %ax, %es
    cld
    movw $0x500, %di

    movb 0x600, %al
    xorb 0x602, %al
    stosb
    movb %al, %bl
    movb 0x601, %al
    stosb
    addb %bl, %al
    xorb 0x603, %al
    stosb
    xorb $0x5a, %al
    xorb 0x604, %al
    stosb
    xorb 0x605, %al
    cmpb $0, 0x606
    jne done
    outb %al, $0xe9
done:
    movb $0xa5, %al
    stosb
idle:
    hlt
    jmp idle

.org 0xfff0
    ljmp $0xf000, $0x0000
.org 0x10000
