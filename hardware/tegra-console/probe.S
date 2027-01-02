/* SPDX-License-Identifier: GPL-2.0-only */
/* No boot services. Probe the controller and emit TX only on expected status. */
.text
.global _start
_start:
    ldr x0, =BASE
.if BASE == 0xc4e0000
    mov w1, #1
    str w1, [x0]
    ldr w2, [x0, #0x100]
    cmp w2, #1
    b.ne halt
    add x0, x0, #32
.else
    ldr w2, [x0, #20]
    cmp w2, #0x60
    b.ne halt
    mov w1, #3
    str w1, [x0, #12]
.endif
    mov w1, #0x54
    str w1, [x0]
    mov w1, #0x58
    str w1, [x0]
halt:
    wfi
    b halt
