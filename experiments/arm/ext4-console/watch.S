// SPDX-License-Identifier: MIT
// Primary core only. Record both epochs in RAM outside the boot stub.
mrs x0, mpidr_el1
tst x0,#3
b.ne idle
msr daifset,#15
mov x1,#0x1000000
ldr w2,[x1]
cbnz w2,again
mov w2,#1
str w2,[x1]
dsb sy
mov x3,#0x3f100000
ldr w4,=0x5a000400
str w4,[x3,#0x24]
ldr w4,=0x5a000020
str w4,[x3,#0x1c]
dsb sy
b idle
again:
mov w2,#2
str w2,[x1]
dsb sy
idle: wfe
b idle
