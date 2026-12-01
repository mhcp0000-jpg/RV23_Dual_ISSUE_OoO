.section .text.init,"ax"
.option norvc
.globl _start

# Save all 32 vector registers. Whole-register transfers honor vstart,
# so save and clear it before the first transfer.
.macro transfer direction, buffer
  la t0,\buffer
  \direction v0,(t0)
  addi t0,t0,128
  \direction v8,(t0)
  addi t0,t0,128
  \direction v16,(t0)
  addi t0,t0,128
  \direction v24,(t0)
.endm

.macro save_context buffer
  la t0,\buffer
  csrr t1,vl
  sd t1,512(t0)
  csrr t1,vtype
  sd t1,520(t0)
  csrr t1,vcsr
  sd t1,528(t0)
  csrrw t1,vstart,zero
  sd t1,536(t0)
  transfer vs8r.v,\buffer
.endm

.macro restore_context buffer
  csrwi vstart,0
  transfer vl8re8.v,\buffer
  la t0,\buffer
  ld t1,512(t0)
  ld t2,520(t0)
  vsetvl zero,t1,t2
  ld t1,528(t0)
  csrw vcsr,t1
  ld t1,536(t0)
  csrw vstart,t1
.endm

.macro check_csr csr,value
  csrr t1,\csr
  li t2,\value
  bne t1,t2,fail
.endm

_start:
  la t0,m_trap
  csrw mtvec,t0
  li t0,-1
  csrw pmpaddr0,t0
  li t0,31
  csrw pmpcfg0,t0
  csrw medeleg,zero
  csrw mie,zero
  csrw hgatp,zero
  csrw vsatp,zero
  li t0,0x600
  csrw mstatus,t0
  transfer vl8re8.v,host_input
  vsetivli zero,4,e32,m1,tu,mu
  li t0,-1
  csrw vcsr,t0
  csrwi vxsat,0
  check_csr vcsr,6
  csrwi vxrm,0
  check_csr vcsr,0
  csrw vxrm,t0
  check_csr vcsr,6
  csrw vxsat,t0
  check_csr vcsr,7
  csrw vstart,t0
readonly_begin:
  csrw vl,zero
  csrw vtype,zero
  csrw vlenb,zero
readonly_end:
  check_csr vl,4
  check_csr vtype,16
  check_csr vstart,127
  check_csr vlenb,16
  check_csr vxrm,3
  check_csr vxsat,1
  save_context host_save
  li s0,0
  la t0,guest_init
  j enter_guest

guest_init:
  transfer vl8re8.v,guest_input
  vsetivli zero,7,e16,m2,tu,mu
  csrwi vcsr,2
  csrwi vstart,3
  save_context guest_save
guest_saved:
  ecall

guest_restore:
  restore_context guest_save
  check_csr vl,7
  check_csr vtype,9
  check_csr vxrm,1
  check_csr vxsat,0
  check_csr vcsr,2
  check_csr vstart,3
  csrwi vstart,0
  transfer vs8r.v,observed
  la a0,guest_input
  call check_payload
guest_checked:
  ecall

m_trap:
  csrr t1,mcause
  li t2,2
  beq t1,t2,readonly_trap
  li t2,10
  bne t1,t2,fail
  csrr t1,vsstatus
  bgez t1,fail
  srli t1,t1,9
  andi t1,t1,3
  li t2,3
  bne t1,t2,fail
  csrr t1,mstatus
  bgez t1,fail
  srli t1,t1,9
  andi t1,t1,3
  bne t1,t2,fail
  csrr t1,mepc
  bnez s0,finish
  la t2,guest_saved
  bne t1,t2,fail
  restore_context host_save
  check_csr vl,4
  check_csr vtype,16
  check_csr vcsr,7
  check_csr vstart,127
  csrwi vstart,0
  transfer vs8r.v,observed
  la a0,host_input
  call check_payload
  li s0,1
  la t0,guest_restore
enter_guest:
  csrw mepc,t0
  li t0,0x400
  csrw vsstatus,t0
  li t0,(1<<39)|(1<<11)|0x400
  csrw mstatus,t0
  mret
readonly_trap:
  csrr t1,mepc
  la t2,readonly_begin
  bltu t1,t2,fail
  la t2,readonly_end
  bgeu t1,t2,fail
  lwu t2,0(t1)
  csrr t3,mtval
  bne t2,t3,fail
  addi t1,t1,4
  csrw mepc,t1
  mret
finish:
  la t2,guest_checked
  bne t1,t2,fail
  li t1,1
  j report
fail:
  li t1,3
report:
  la t0,tohost
  sd t1,0(t0)
1:j 1b

check_payload:
  la t0,observed
  li t3,64
1:
  ld t1,0(t0)
  ld t2,0(a0)
  bne t1,t2,fail
  addi t0,t0,8
  addi a0,a0,8
  addi t3,t3,-1
  bnez t3,1b
  ret

.section .rodata,"a"
.balign 16
host_input:
.set word,0
.rept 64
  .dword 0x123456789abc0000 + word
.set word,word+1
.endr
guest_input:
.set word,0
.rept 64
  .dword 0xfedcba9876540000 + word
.set word,word+1
.endr
.section .bss,"aw",@nobits
.balign 16
host_save: .skip 544
guest_save: .skip 544
observed: .skip 512
.section .tohost,"aw"
.balign 8
.globl tohost,fromhost
tohost: .dword 0
fromhost: .dword 0
