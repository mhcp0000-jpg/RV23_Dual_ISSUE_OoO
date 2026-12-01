.section .text.init,"ax"
.option norvc
.option norelax
.globl _start
_start:
  la t0,fail
  csrw mtvec,t0
  lui t0,0x02000
  sw zero,0(t0)
  la s0,cache_target
  addi s1,s0,13
  li s2,42
  li s3,0x02a00513
  jal ra,cache_target
  bne a0,s2,fail
  lwu t0,0(s0)
  bne t0,s3,fail
cbo_probe:
  .word CMO_WORD
  jal ra,cache_target
  bne a0,s2,fail
  lwu t0,0(s0)
  bne t0,s3,fail
  lui t0,0x10000
  li t1,0x43424f32
  sw t1,0xc(t0)
  sw zero,0x14(t0)
1:j 1b
fail:
  lui t0,0x10000
  li t1,1
  sw t1,0x14(t0)
  j 1b

.balign 64
cache_target:
  addi a0,zero,42
  ret
