.section .text.init,"ax"
.option norvc
.option norelax
.globl _start

.macro pending expected
  csrr a5,sip
  andi t1,a5,0x20
  li t2,\expected
  bne t1,t2,fail
.endm

_start:
  la t0,fail
  csrw mtvec,t0
  lui t0,0x02000
  sw zero,0(t0)
  li t0,-1
  csrw pmpaddr0,t0
  li t0,31
  csrw pmpcfg0,t0
  li t0,2
  csrw mcounteren,t0
  li t0,1<<63
  csrw menvcfg,t0
  li t0,1<<5
  csrw mideleg,t0
  csrw mie,zero
  la t0,s_handler
  csrw stvec,t0
  la t0,s_entry
  csrw mepc,t0
  li t0,0x800
  csrw mstatus,t0
  mret

s_entry:
  li s0,0x0200bff8
  li s1,0x8000000000010000
  li t0,0x7ffffffffffe0000
  sd t0,0(s0)
  csrw stimecmp,s1
  pending 0
  li t0,0x8000000000020000
  sd t0,0(s0)
  pending 0x20
  li t0,-1
  csrw stimecmp,t0
  pending 0

  # Force mtime across the 64-bit boundary, well away from the next tick
  # that could change either comparison.
  li t0,-0x20000
  sd t0,0(s0)
  csrw stimecmp,s1
  pending 0x20
  li t0,0x10000
  sd t0,0(s0)
  pending 0

  # Raise STIP through the real comparator, then enable delegated delivery.
  li t0,0x30000
  csrw stimecmp,t0
  li t0,0x40000
  sd t0,0(s0)
  pending 0x20
  li s2,0
  li t0,1<<5
  csrw sie,t0
  csrsi sstatus,2
s_resume:
  li t0,1
  bne s2,t0,fail
  pending 0
  lui t0,0x10000
  li t1,0x53544331
  sw t1,0xc(t0)
  sw zero,0x14(t0)
1:j 1b

s_handler:
  bnez s2,fail
  csrr a4,scause
  li t0,0x8000000000000005
  bne a4,t0,fail
  csrr t0,sepc
  la t1,s_resume
  bne t0,t1,fail
  li t0,-1
  csrw stimecmp,t0
  pending 0
  li s2,1
  sret

fail:
  lui t0,0x10000
  li t1,1
  sw t1,0x14(t0)
  j 1b
