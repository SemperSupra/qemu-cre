/* Original 16-bit guest. A single execution with no reset between samples.
 * Request 610h commits the preceding payload. Reply 510h is written last.
 * Generation extends the sample tag across two low-byte rollovers. */
.code16
.global _start
_start:
    cli
    xorw %ax, %ax
    movw %ax, %ds
    movw %ax, %es
    cld
    movb $1, 0x519
    incb 0x512
    movb $0xb0, %al
    outb %al, $0xe9
poll:
    movb 0x610, %dl
    cmpb 0x510, %dl
    je poll
    movb 0x611, %bl
    testb %bl, %bl
    jz start_sample
    cmpb $0, 0x519
    jne closed
    movb 0x616, %al
    cmpb 0x51b, %al
    jne wrong_generation
    movb 0x612, %al
    cmpb 0x513, %al
    jne stale
    movb 0x615, %al
    cmpb 0x51a, %al
    jne wrong_generation
    cmpb $8, %bl
    je finish
    testb %bl, 0x514
    jnz duplicate
    movw 0x613, %ax
    cmpb $1, %bl
    je loaded
    cmpb $2, %bl
    je summed
    cmpb $4, %bl
    jne invalid
    movb %al, 0x518
    jmp accept
loaded:
    movw %ax, 0x515
    jmp accept
summed:
    movb %al, 0x517
accept:
    orb %bl, 0x514
    movb $1, %al
    jmp ack
wrong_generation:
    movb $5, %al
    jmp ack
stale:
    movb $2, %al
    jmp ack
duplicate:
    movb $3, %al
    jmp ack
closed:
    movb $4, %al
    jmp ack
invalid:
    movb $255, %al
    jmp ack
finish:
    movb $1, 0x519
    movb 0x514, %al
    outb %al, $0xe9
    movb $8, %al
    jmp ack
start_sample:
    # Validate session and exact successor before touching sample state.
    movb 0x616, %al
    testb %al, %al
    jz wrong_generation
    cmpb 0x51b, %al
    jne wrong_generation
    cmpb $1, 0x519
    jne closed
    movb 0x513, %al
    movb 0x51a, %ah
    incw %ax
    jz exhausted
    cmpb 0x612, %al
    jne stale
    cmpb 0x615, %ah
    jne wrong_generation
    movb %al, 0x513
    movb %ah, 0x51a
    movb $0, 0x519
    jmp tag_ready
exhausted:
    movb $6, %al
    jmp ack
tag_ready:
    movb 0x51a, %al
    outb %al, $0xe9
    movb 0x513, %al
    outb %al, $0xe9
    movb $0, 0x514
    movw $0, 0x515
    movw $0, 0x517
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
    stosb
    outb %al, $0xe9
    movb $0, %al
ack:
    movb %al, 0x511
    movb %dl, 0x510
    jmp poll
.org 0xfff0
    ljmp $0xf000, $0x0000
.org 0x10000
