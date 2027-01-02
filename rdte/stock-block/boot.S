/* Original generic firmware-visible block fixture. Only LBA 1 of disposable boot image. */
.code16
.global _start
.text
_start:
  cli
  xor %ax,%ax
  mov %ax,%ds
  mov %ax,%es
  mov %ax,%ss
  mov $0x7000,%sp
  sti
  cld
  mov %dl,drive
  /* COM1, 115200 baud, 8N1 */
  mov $0x3f9,%dx
  xor %al,%al
  out %al,%dx
  mov $0x3fb,%dx
  mov $0x80,%al
  out %al,%dx
  mov $0x3f8,%dx
  mov $1,%al
  out %al,%dx
  inc %dx
  xor %al,%al
  out %al,%dx
  mov $0x3fb,%dx
  mov $3,%al
  out %al,%dx
  /* Require BIOS EDD capability. */
  mov drive,%dl
  mov $0x55aa,%bx
  mov $0x4100,%ax
  int $0x13
  jc fail
  cmp $0xaa55,%bx
  jne fail
  test $1,%cx
  jz fail
  call read_sector
  mov $0x8000,%di
  mov $512,%cx
  mov $0xa5,%al
  repe scasb
  je initial
  mov $0x8000,%di
  mov $512,%cx
  mov $0x5a,%al
  repe scasb
  jne fail
  mov $persist,%si
  call print
  jmp ok
initial:
  mov $begin,%si
  call print
  mov $0x8000,%di
  mov $512,%cx
  mov $0x5a,%al
  rep stosb
  movw $1,dap+2
  mov $dap,%si
  mov drive,%dl
  mov $0x4300,%ax
  int $0x13
  jc fail
  mov $0x8000,%di
  mov $512,%cx
  xor %al,%al
  rep stosb
  call read_sector
  mov $0x8000,%di
  mov $512,%cx
  mov $0x5a,%al
  repe scasb
  jne fail
  mov $written,%si
  call print
ok:
  mov $0x10,%al
  jmp exit
fail:
  mov $bad,%si
  call print
  mov $0x11,%al
exit:
  mov $0xf4,%dx
  out %al,%dx
  cli
1: hlt
  jmp 1b
read_sector:
  movw $1,dap+2
  mov $dap,%si
  mov drive,%dl
  mov $0x4200,%ax
  int $0x13
  jc fail
  ret
print:
  lodsb
  test %al,%al
  jz 2f
  mov %al,%bl
1: mov $0x3fd,%dx
  in %dx,%al
  test $0x20,%al
  jz 1b
  mov $0x3f8,%dx
  mov %bl,%al
  out %al,%dx
  jmp print
2: ret
drive: .byte 0
.balign 4
dap: .byte 16,0
.word 1,0x8000,0
.quad 1
begin: .asciz "INITIAL_READ_OK\r\n"
written: .asciz "WRITE_READBACK_OK\r\n"
persist: .asciz "PERSIST_READ_OK\r\n"
bad: .asciz "FIXTURE_FAIL\r\n"
.org 510
.word 0xaa55
