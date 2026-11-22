; C-runtime harness: replaces main() (0000:0000) in a copy of NFL.EXE 2.01, so the game's
; own C runtime has started exactly as in the game, then calls the runtime's sscanf,
; fopen / getc / ungetc / fgets / fscanf / fclose and sprintf on test records and writes
; the results.
;
;   IN.BIN  records:
;     0                         end
;     1 fmt\0 str\0             sscanf(str, fmt, a0..a19)
;     2 name\0 mode\0 ops 0     fopen(name, mode), the ops, fclose
;     3 fmt\0 n(word) bytes[n]  sprintf(buf, fmt, ...) with the n argument bytes as the
;                                variable arguments (as the caller's pushes leave them)
;        ops: 'g'               getc
;             'u' c             ungetc(c)
;             'f' n             fgets(buf, n)
;             's' fmt\0         fscanf(fp, fmt, a0..a19)
;   OUT.BIN, per sscanf / fscanf: return value (word), then the 20 x 24-byte argument area
;     (filled with AAh before the call); per getc / ungetc: the return value (word);
;     per fgets: 1 / 0 (non-null / null), then a 256-byte buffer (filled with AAh);
;     a failed fopen: FFFFh and its ops are skipped;
;     per sprintf: the return value (word), then the 256-byte buffer (filled with AAh).
;
; Runtime routines are called through far pointers computed from CS (main's segment is the
; load segment, EXE segment 0000), so the code needs no relocations.
bits 16
cpu 8086
org 0

NARGS   equ 20
ARGSZ   equ 24
AREA    equ NARGS * ARGSZ           ; 480
INMAX   equ 8000h                    ; largest IN.BIN (the runtime's malloc refuses 64 KB)

%macro RT 1                          ; call runtime routine through table entry %1
    mov ds, [cs:dgroup]
    call far [cs:%1]
%endmacro

start:
    push bp
    mov bp, sp
    mov [cs:dgroup], ds
    mov ax, cs                       ; fix up the call table: segment += CS
    mov si, calls
    mov cx, NCALLS
.fix:
    add [cs:si + 2], ax
    add si, 4
    loop .fix
    ; two far blocks from the runtime's malloc: input file, output record
    mov ax, INMAX
    push ax
    RT p_malloc
    add sp, 2
    mov [cs:inseg], dx
    mov [cs:inoff], ax
    mov ax, 1024
    push ax
    RT p_malloc
    add sp, 2
    mov [cs:outseg], dx
    mov [cs:outoff], ax
    ; read IN.BIN with DOS
    mov ds, [cs:dgroup]
    push cs
    pop ds
    mov dx, n_in
    mov ax, 3D00h
    int 21h
    jc fail
    mov bx, ax
    mov ds, [cs:inseg]
    mov dx, [cs:inoff]
    mov cx, INMAX
    mov ah, 3Fh
    int 21h
    mov ah, 3Eh
    int 21h
    push cs
    pop ds
    mov dx, n_out
    xor cx, cx
    mov ah, 3Ch
    int 21h
    jc fail
    mov [cs:hout], ax
    mov ax, [cs:inoff]
    mov [cs:ip_], ax

next:
    call rdbyte
    cmp al, 1
    je do_sscanf
    cmp al, 2
    je do_file
    cmp al, 3
    je do_sprintf
    ; end: close OUT.BIN, exit 0
    mov bx, [cs:hout]
    mov ah, 3Eh
    int 21h
    mov ax, 4C00h
    int 21h
fail:
    mov ax, 4C01h
    int 21h

; ---- sscanf: fmt at ip, str after it
do_sscanf:
    mov ax, [cs:ip_]
    mov [cs:fmt], ax
    call skipstr
    mov ax, [cs:ip_]
    mov [cs:str_], ax
    call skipstr
    call clear_area
    call push_args
    push word [cs:inseg]
    push word [cs:fmt]
    push word [cs:inseg]
    push word [cs:str_]
    RT p_sscanf
    add sp, 8 + NARGS * 4
    call put_area
    jmp next

; ---- sprintf: fmt, argument count, argument bytes
do_sprintf:
    mov ax, [cs:ip_]
    mov [cs:fmt], ax
    call skipstr
    call rdbyte
    mov [cs:n_], al
    call rdbyte
    mov [cs:n_ + 1], al
    mov es, [cs:outseg]              ; buffer at out + 2, 256 bytes of AAh
    mov di, [cs:outoff]
    add di, 2
    mov cx, 256
    mov al, 0AAh
    cld
    rep stosb
    mov cx, [cs:n_]                  ; the arguments onto the stack, in order
    sub sp, cx
    mov di, sp
    push ss
    pop es
    push ds
    mov ds, [cs:inseg]
    mov si, [cs:ip_]
    rep movsb
    pop ds
    mov [cs:ip_], si
    push word [cs:inseg]
    push word [cs:fmt]
    push word [cs:outseg]
    mov ax, [cs:outoff]
    add ax, 2
    push ax
    RT p_sprintf
    add sp, 8
    add sp, [cs:n_]
    mov es, [cs:outseg]
    mov di, [cs:outoff]
    mov [es:di], ax
    mov cx, 258
    call write_out
    jmp next

; ---- file test
do_file:
    mov ax, [cs:ip_]
    mov [cs:fmt], ax                 ; name
    call skipstr
    mov ax, [cs:ip_]
    mov [cs:str_], ax                ; mode
    call skipstr
    push word [cs:inseg]
    push word [cs:str_]
    push word [cs:inseg]
    push word [cs:fmt]
    RT p_fopen
    add sp, 8
    mov [cs:fp], ax
    mov [cs:fp + 2], dx
    or ax, dx
    jnz .ops
    mov ax, 0FFFFh
    call putword
.skip:                               ; skip the ops
    call rdbyte
    or al, al
    jz next
    cmp al, 's'
    jne .s1
    call skipstr
    jmp .skip
.s1:
    cmp al, 'g'
    je .skip
    call rdbyte                      ; the operand of 'u' / 'f'
    jmp .skip
.ops:
    call rdbyte
    or al, al
    jz .close
    cmp al, 'g'
    je .getc
    cmp al, 'u'
    je .ungetc
    cmp al, 'f'
    je .fgets
    ; 's'
    mov ax, [cs:ip_]
    mov [cs:fmt], ax
    call skipstr
    call clear_area
    call push_args
    push word [cs:inseg]
    push word [cs:fmt]
    push word [cs:fp + 2]
    push word [cs:fp]
    RT p_fscanf
    add sp, 8 + NARGS * 4
    call put_area
    jmp .ops
.getc:
    push word [cs:fp + 2]
    push word [cs:fp]
    RT p_getc
    add sp, 4
    call putword
    jmp .ops
.ungetc:
    push word [cs:fp + 2]
    push word [cs:fp]
    call rdbyte
    xor ah, ah
    push ax
    RT p_ungetc
    add sp, 6
    call putword
    jmp .ops
.fgets:
    call rdbyte
    xor ah, ah
    mov [cs:n_], ax
    mov es, [cs:outseg]              ; buffer at out + 2, 256 bytes of AAh
    mov di, [cs:outoff]
    add di, 2
    mov cx, 256
    mov al, 0AAh
    cld
    rep stosb
    push word [cs:fp + 2]
    push word [cs:fp]
    push word [cs:n_]
    push word [cs:outseg]
    mov ax, [cs:outoff]
    add ax, 2
    push ax
    RT p_fgets
    add sp, 10
    or ax, dx
    jz .f0
    mov ax, 1
.f0:
    mov es, [cs:outseg]
    mov di, [cs:outoff]
    mov [es:di], ax
    mov cx, 258
    call write_out
    jmp .ops
.close:
    push word [cs:fp + 2]
    push word [cs:fp]
    RT p_fclose
    add sp, 4
    jmp next

; ---- helpers
rdbyte:                              ; al = next input byte
    push ds
    push si
    mov ds, [cs:inseg]
    mov si, [cs:ip_]
    mov al, [si]
    inc word [cs:ip_]
    pop si
    pop ds
    ret

skipstr:                             ; ip past the next NUL
    call rdbyte
    or al, al
    jnz skipstr
    ret

clear_area:                          ; out+2 .. out+2+AREA = AAh
    mov es, [cs:outseg]
    mov di, [cs:outoff]
    add di, 2
    mov cx, AREA
    mov al, 0AAh
    cld
    rep stosb
    ret

push_args:                           ; push far pointers to a19 .. a0 (a0 pushed last)
    pop word [cs:ret_]
    mov cx, NARGS
    mov ax, [cs:outoff]
    add ax, 2 + AREA - ARGSZ
.l:
    push word [cs:outseg]
    push ax
    sub ax, ARGSZ
    loop .l
    jmp word [cs:ret_]

put_area:                            ; out = return value, then the area; write it
    mov es, [cs:outseg]
    mov di, [cs:outoff]
    mov [es:di], ax
    mov cx, 2 + AREA
    jmp write_out

putword:                             ; write ax
    mov es, [cs:outseg]
    mov di, [cs:outoff]
    mov [es:di], ax
    mov cx, 2
write_out:                           ; write cx bytes from the out block to OUT.BIN
    push ds
    mov bx, [cs:hout]
    mov dx, [cs:outoff]
    mov ds, [cs:outseg]
    mov ah, 40h
    int 21h
    pop ds
    ret

; ---- data
n_in    db 'IN.BIN', 0
n_out   db 'OUT.BIN', 0
calls:                               ; offset, EXE segment (CS added at start)
p_malloc dw 000Ah, 1622h
p_sscanf dw 0007h, 1692h
p_fscanf dw 000Ch, 1673h
p_fopen  dw 0000h, 1650h
p_fclose dw 0006h, 1680h
p_getc   dw 07FBh, 13F3h
p_ungetc dw 000Ah, 18B1h
p_fgets  dw 0007h, 1678h
p_sprintf dw 00AEh, 160Eh
NCALLS  equ ($ - calls) / 4
dgroup  dw 0
inseg   dw 0
inoff   dw 0
outseg  dw 0
outoff  dw 0
hout    dw 0
ip_     dw 0
fmt     dw 0
str_    dw 0
fp      dw 0, 0
n_      dw 0
ret_    dw 0
        dw 0                         ; last word: target of the relocation entries of main
