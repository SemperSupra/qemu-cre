/* SPDX-License-Identifier: CC0-1.0 */
.section .rodata
marker: .ascii "HOS_REPRO_STOCK_BOOT_OK\n"
.set marker_len, .-marker
failure: .ascii "HOS_REPRO_POWEROFF_FAILED\n"
.set failure_len, .-failure
.section .text
.global _start
_start:
  mov $1, %eax
  mov $1, %edi
  lea marker(%rip), %rsi
  mov $marker_len, %edx
  syscall
  mov $169, %eax
  mov $0xfee1dead, %edi
  mov $0x28121969, %esi
  mov $0x4321fedc, %edx
  xor %r10d, %r10d
  syscall
  mov $1, %eax
  mov $1, %edi
  lea failure(%rip), %rsi
  mov $failure_len, %edx
  syscall
  mov $60, %eax
  mov $1, %edi
  syscall
