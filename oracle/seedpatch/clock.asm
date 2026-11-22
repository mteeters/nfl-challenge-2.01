; NFL Challenge 2.01 - virtual clock patch (8086 code).
; Replaces the game's only clock reader, EXE segment 0AABh offset 0D38h, which
; called DOS 21h/2Ch and stored hours/minutes/seconds/hundredths in DGROUP.
; New behaviour: every call advances a private counter by STEP hundredths of a
; second, so all timed waits take a fixed number of clock reads and the game no
; longer depends on machine speed.  Start time 12:00:00.00.
bits 16
org 0xd38
    mov  ax, [cs:t_lo]
    mov  dx, [cs:t_hi]
    add  ax, [cs:step]
    adc  dx, 0
    mov  [cs:t_lo], ax
    mov  [cs:t_hi], dx
    mov  bx, 6000
    div  bx                     ; ax = minutes since midnight, dx = hundredths in minute
    push dx
    xor  dx, dx
    mov  bx, 60
    div  bx                     ; ax = hours, dx = minute
    mov  [0x670f], dx           ; minutes   (DOS CL)
    xor  dx, dx
    mov  bx, 24
    div  bx
    mov  [0x6701], dx           ; hours     (DOS CH)
    pop  ax
    mov  bl, 100
    div  bl                     ; al = seconds, ah = hundredths
    mov  cl, ah
    xor  ah, ah
    mov  [0x670b], ax           ; seconds   (DOS DH)
    mov  al, cl
    mov  [0x670d], ax           ; hundredths (DOS DL)
    retf
step:  dw 1                     ; hundredths per clock read
t_lo:  dw 0xEB00                ; 12:00:00.00 = 4,320,000 hundredths
t_hi:  dw 0x0041
dummy: dw 0                     ; target for the relocation entry no longer used
