/* SPDX-License-Identifier: MIT
 * Original, stack-free PL011 fixture. Assemble with --defsym wide=1 for A64.
 * The two architectures deliberately emit different two-byte signatures.
 */
.text
.balign 4
.global uart_boot, write_marker
.type uart_boot, %function
uart_boot:
    bl write_marker
1:  wfi
    b 1b
.size uart_boot, .-uart_boot

.type write_marker, %function
write_marker:
.ifdef wide
    movz x0, #0x1000
    movk x0, #0x3f20, lsl #16
    mov w1, #0x60
    str w1, [x0, #0x2c]
    mov w1, #0x301
    str w1, [x0, #0x30]
    mov w1, #0x33
    str w1, [x0]
    mov w1, #10
    str w1, [x0]
    ret
.else
    movw r0, #0x1000
    movt r0, #0x3f20
    mov r1, #0x60
    str r1, [r0, #0x2c]
    movw r1, #0x301
    str r1, [r0, #0x30]
    mov r1, #0x32
    str r1, [r0]
    mov r1, #10
    str r1, [r0]
    bx lr
.endif
.size write_marker, .-write_marker
