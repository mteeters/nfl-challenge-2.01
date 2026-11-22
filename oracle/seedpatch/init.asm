; NFL Challenge 2.01 - RNG init + virtual clock reset (8086 code).
; Replaces the generator init at EXE segment 1553h offset 000Bh (called by the
; seed routine at program start and at every new game).  Stores the same
; constants the original computed with long/float helpers, then resets the
; virtual clock (clock.asm) to 12:00:00.00 so that every seeded game starts
; from the same clock state, however long anyone spent in the menus.
bits 16
org 0x0b
    xor  ax, ax
    mov  word [0xb2d4], 5        ; tap q
    mov  word [0xb2d6], 0x18     ; tap p (24)
    mov  word [0xb2d8], 0x10     ; 1 << (5-1)
    mov  [0xb2da], ax
    mov  [0xb2dc], ax            ; 1 << (24-1) = 0x00800000
    mov  word [0xb2de], 0x80
    mov  word [0xb2e0], 0x32     ; 50 shifts per call
    mov  [0xb2e2], ax            ; 65536.0 as IEEE double 40F0000000000000
    mov  [0xb2e4], ax
    mov  [0xb2e6], ax
    mov  word [0xb2e8], 0x40F0
    mov  ax, 0x0AAB              ; segment of clock.asm (relocated at load)
seg_fix equ $-2
    mov  es, ax
    mov  word [es:0x0D82], 0xEB00 ; clock t_lo  = 12:00:00.00
    mov  word [es:0x0D84], 0x0041 ; clock t_hi
    retf
dummy: dw 0
