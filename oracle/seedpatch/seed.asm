; NFL Challenge 2.01 - seed patch (8086 code).
; Replaces the seed routine at EXE segment 1553h offset 00A3h (called at program
; start and at every new game) and the unused srand() that follows it (010Ah),
; ending before rand() at 0124h.
; If SEED.NFL exists and starts with a decimal number (0..4294967295) the number
; becomes the generator's 32-bit state.  Otherwise the original behaviour:
; state = ticks_hi*65536 + (signed)ticks_lo from INT 1Ah.
bits 16
org 0xa3
    push bp
    mov  bp, sp
    sub  sp, 16                 ; read buffer [bp-16]
    push ds                     ; save DGROUP
    push cs
    pop  ds
    mov  dx, fname
    mov  ax, 3D00h              ; open SEED.NFL read-only
    int  21h
    jc   clock_pop
    xchg bx, ax                 ; bx = handle
    push ss
    pop  ds
    lea  dx, [bp-16]
    mov  si, dx
    mov  cx, 15
    mov  ah, 3Fh                ; read up to 15 bytes
    int  21h
    xchg cx, ax                 ; cx = bytes read
    mov  ah, 3Eh                ; close
    int  21h
    xor  bx, bx                 ; value = dx:bx
    xor  dx, dx
    jcxz clock_pop
    lodsb
    sub  al, '0'
    cmp  al, 9
    ja   clock_pop              ; does not start with a digit -> clock seed
dig:
    cbw
    push ax
    mov  ax, bx                 ; di:ax = v
    mov  di, dx
    shl  ax, 1
    rcl  di, 1
    shl  ax, 1
    rcl  di, 1                  ; v*4
    add  bx, ax
    adc  dx, di                 ; v*5
    shl  bx, 1
    rcl  dx, 1                  ; v*10
    pop  ax
    add  bx, ax
    adc  dx, 0
    dec  cx
    jz   have
    lodsb
    sub  al, '0'
    cmp  al, 9
    jbe  dig
have:
    pop  ds
    xchg ax, bx
    jmp  short setstate
clock_pop:
    pop  ds
    xor  ax, ax
    int  1Ah                    ; CX:DX = BIOS ticks
    xchg ax, dx
    cwd                         ; same result as the original float arithmetic
    add  dx, cx
setstate:
    mov  [0xb2d0], ax
    mov  [0xb2d2], dx
    push cs
    call 0x000b                 ; original generator init (taps, constants)
    mov  sp, bp
    pop  bp
    retf
fname: db 'SEED.NFL', 0
dummy: dw 0                     ; target for relocation entries no longer used
