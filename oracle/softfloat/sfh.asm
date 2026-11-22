; Soft-float harness: runs NFL.EXE 2.01's own floating-point routines (a copy of
; segment 13F3, bytes 0..71Fh) on test records, under a DOS emulator.
; This file assembles to the harness shell (sfh_shell.bin, 3840 bytes); build.py
; appends the runtime bytes taken from your NFL.EXE to make SFH.COM, so no game code
; is stored in the repository.
;   nasm -f bin sfh.asm -o sfh_shell.bin
;   IN.BIN  : 24-byte records  op(2) T(8) D(8) I(4) pad(2)
;   OUT.BIN : 16-byte records  R(8) F(4) pad(4)
; R = the value the routine leaves on the stack (double, or int/long in the low
; bytes); F = the float written to memory by st32.
bits 16
cpu 8086
org 0x100

RT_OFF  equ 0x1000                  ; runtime copy at cs:1000 -> segment cs+100h

start:
    mov  ax, cs
    add  ax, RT_OFF >> 4
    mov  [rseg], ax
    ; relocate the two far calls into 02F1 (d2i at 027D, d2l at 02BD)
    mov  bx, RT_OFF + 0x27d
    mov  [bx], ax
    mov  bx, RT_OFF + 0x2bd
    mov  [bx], ax
    ; open input, create output
    mov  dx, fin
    mov  ax, 0x3d00
    int  0x21
    jc   fail
    mov  [hin], ax
    mov  dx, fout
    xor  cx, cx
    mov  ah, 0x3c
    int  0x21
    jc   fail
    mov  [hout], ax

next:
    mov  bx, [hin]
    mov  cx, 24
    mov  dx, rec
    mov  ah, 0x3f
    int  0x21
    cmp  ax, 24
    jb   done
    ; clear output
    xor  ax, ax
    mov  di, outb
    mov  cx, 8
    push ds
    pop  es
    cld
    rep  stosw
    mov  [savesp], sp
    mov  bx, [rec]
    shl  bx, 1
    jmp  [optab + bx]

; ---- helpers ------------------------------------------------------------------
%macro PUSHD 1                      ; push the double at %1 (high word first)
    push word [%1 + 6]
    push word [%1 + 4]
    push word [%1 + 2]
    push word [%1]
%endmacro

%macro CALLRT 1
    mov  word [target], %1
    call far [target]
%endmacro

pop8:                               ; pop 8 bytes into outb (called with jmp)
    pop  word [outb]
    pop  word [outb + 2]
    pop  word [outb + 4]
    pop  word [outb + 6]
    jmp  write
pop2:
    pop  word [outb]
    jmp  write
pop4:
    pop  word [outb]
    pop  word [outb + 2]
    jmp  write

write:
    mov  sp, [savesp]
    mov  bx, [hout]
    mov  cx, 16
    mov  dx, outb
    mov  ah, 0x40
    int  0x21
    jmp  next

done:
    mov  bx, [hout]
    mov  ah, 0x3e
    int  0x21
    mov  ax, 0x4c00
    int  0x21
fail:
    mov  ax, 0x4c01
    int  0x21

; ---- operations ---------------------------------------------------------------
%macro BINOP 2                      ; label, entry
%1:
    PUSHD recD
    PUSHD recT
    CALLRT %2
    jmp  pop8
%endmacro
%macro CMPOP 2
%1:
    PUSHD recD
    PUSHD recT
    CALLRT %2
    jmp  pop2
%endmacro

BINOP op_add, 0x02f1
BINOP op_sub, 0x02e8
BINOP op_rsub, 0x02df
BINOP op_mul, 0x0426
BINOP op_div, 0x04ec
CMPOP op_eq, 0x05a7
CMPOP op_ne, 0x05af
CMPOP op_gt, 0x05b7
CMPOP op_ge, 0x05bf
CMPOP op_lt, 0x05c7
CMPOP op_le, 0x05cf

op_neg:
    PUSHD recT
    CALLRT 0x0244
    jmp  pop8
op_i2d:
    push word [recI]
    CALLRT 0x03e9
    jmp  pop8
op_u2d:
    push word [recI]
    CALLRT 0x03c4
    jmp  pop8
op_l2d:
    push word [recI + 2]
    push word [recI]
    CALLRT 0x03d8
    jmp  pop8
op_ul2d:
    push word [recI + 2]
    push word [recI]
    CALLRT 0x03b3
    jmp  pop8
op_d2i:
    PUSHD recT
    CALLRT 0x0254
    jmp  pop2
op_d2l:
    PUSHD recT
    CALLRT 0x0294
    jmp  pop4
op_ld32:
    push ds
    mov  ax, recI
    push ax
    CALLRT 0x0648
    jmp  pop8
op_st32:
    PUSHD recT
    push ds
    mov  ax, fbuf
    push ax
    CALLRT 0x068e
    mov  ax, [fbuf]
    mov  [outb + 8], ax
    mov  ax, [fbuf + 2]
    mov  [outb + 10], ax
    jmp  pop8

optab:
    dw op_add, op_sub, op_rsub, op_mul, op_div, op_neg
    dw op_eq, op_ne, op_gt, op_ge, op_lt, op_le
    dw op_i2d, op_u2d, op_l2d, op_ul2d, op_d2i, op_d2l, op_ld32, op_st32

fin:    db 'IN.BIN', 0
fout:   db 'OUT.BIN', 0
hin:    dw 0
hout:   dw 0
savesp: dw 0
target: dw 0
rseg:   dw 0
rec:    dw 0                        ; op
recT:   times 8 db 0
recD:   times 8 db 0
recI:   times 4 db 0
        dw 0
outb:   times 16 db 0
fbuf:   dd 0

    times RT_OFF - ($ - $$) - 0x100 db 0
; the runtime copy (NFL.EXE segment 13F3, 0x720 bytes) is appended here by build.py
