; SPDX-License-Identifier: MIT
; v2 assembly animated plasma using DEI (0x80) and DEO (0x81) across
; System (0x00..0x03), Screen (0x20..0x25), Controller (0x30..0x31),
; and Timer (0x40) ports.

; Device ports
PORT_SYS_CAPS    EQU 0x03
PORT_SYS_HALT    EQU 0x02
PORT_SCR_W       EQU 0x20
PORT_SCR_H       EQU 0x21
PORT_SCR_COLOR   EQU 0x22
PORT_SCR_PIXEL   EQU 0x23
PORT_SCR_DRAW    EQU 0x24
PORT_SCR_CLEAR   EQU 0x25
PORT_CTL_KEY     EQU 0x30
PORT_CTL_QUIT    EQU 0x31
PORT_TIMER_MS    EQU 0x40

; Capability bits
CAP_SCREEN       EQU 0x02
CAP_TIMER        EQU 0x08

; Key codes
KEY_UP           EQU 1
KEY_DOWN         EQU 2
KEY_SPACE        EQU 5
KEY_ESC          EQU 7

; Zero-page working variables (0x0000..0x00FF, big-endian 64-bit cells)
ZP_W             EQU 0x0000
ZP_H             EQU 0x0008
ZP_PHASE         EQU 0x0010
ZP_SPEED         EQU 0x0018
ZP_PAUSED        EQU 0x0020
ZP_LAST_MS       EQU 0x0028

ORG 0x0100

start:
    ; Verify screen capability (0x02); halt if missing.
    DEI PORT_SYS_CAPS
    PUSH CAP_SCREEN
    AND
    JMP_Z halt_vm

    ; Read screen dimensions.
    DEI PORT_SCR_W
    PUSH ZP_W
    STORE64

    DEI PORT_SCR_H
    PUSH ZP_H
    STORE64

    ; Initialize simulation state in zero page.
    PUSH 0
    PUSH ZP_PHASE
    STORE64

    PUSH 2
    PUSH ZP_SPEED
    STORE64

    PUSH 0
    PUSH ZP_PAUSED
    STORE64

    ; Seed timer if timer capability (0x08) is present.
    DEI PORT_SYS_CAPS
    PUSH CAP_TIMER
    AND
    JMP_Z no_timer_init
    DEI PORT_TIMER_MS
    PUSH ZP_LAST_MS
    STORE64
no_timer_init:

frame_loop:
    ; Check controller quit flag.
    DEI PORT_CTL_QUIT
    PUSH 1
    EQ
    JMP_Z check_key
    JMP halt_vm

check_key:
    DEI PORT_CTL_KEY
    DUP
    JMP_Z after_input

    DUP
    PUSH KEY_ESC
    EQ
    JMP_Z chk_space
    DROP
    JMP halt_vm

chk_space:
    DUP
    PUSH KEY_SPACE
    EQ
    JMP_Z chk_up
    DROP
    PUSH ZP_PAUSED
    LOAD64
    PUSH 1
    XOR
    PUSH ZP_PAUSED
    STORE64
    JMP after_input

chk_up:
    DUP
    PUSH KEY_UP
    EQ
    JMP_Z chk_down
    DROP
    PUSH ZP_SPEED
    LOAD64
    PUSH 1
    ADD
    PUSH ZP_SPEED
    STORE64
    JMP after_input

chk_down:
    PUSH KEY_DOWN
    EQ
    JMP_Z drop_key
    PUSH ZP_SPEED
    LOAD64
    PUSH 1
    SUB
    DUP
    PUSH 1
    LT
    JMP_Z store_speed
    DROP
    PUSH 1
store_speed:
    PUSH ZP_SPEED
    STORE64
    JMP after_input

drop_key:
    DROP

after_input:
    ; Advance phase when unpaused (using timer delta if available, else speed).
    PUSH ZP_PAUSED
    LOAD64
    PUSH 0
    NE
    JMP_Z render_frame

    DEI PORT_SYS_CAPS
    PUSH CAP_TIMER
    AND
    JMP_Z step_by_speed

    DEI PORT_TIMER_MS
    DUP
    PUSH ZP_LAST_MS
    LOAD64
    SUB
    DUP
    PUSH 15
    LT
    JMP_Z apply_dt
    DROP
    DROP
    JMP render_frame

apply_dt:
    SWAP
    PUSH ZP_LAST_MS
    STORE64
    PUSH ZP_SPEED
    LOAD64
    MUL
    PUSH 16
    SHR
    DUP
    PUSH 1
    LT
    JMP_Z add_phase
    DROP
    PUSH 1
    JMP add_phase

step_by_speed:
    PUSH ZP_SPEED
    LOAD64

add_phase:
    PUSH ZP_PHASE
    LOAD64
    ADD
    PUSH 255
    AND
    PUSH ZP_PHASE
    STORE64

render_frame:
    ; Clear screen to dark navy (0x081020).
    PUSH 0x081020
    DEO PORT_SCR_COLOR
    PUSH 0
    DEO PORT_SCR_CLEAR

    ; Outer loop: y = 0 .. H-1 (kept in local 0 via ENTER/LOCAL_GET/LOCAL_SET)
    ENTER 2
    PUSH 0
    LOCAL_SET 0

row_loop:
    LOCAL_GET 0
    PUSH ZP_H
    LOAD64
    LT
    JMP_Z row_done

    ; Inner loop: x = 0 .. W-1 (local 1)
    PUSH 0
    LOCAL_SET 1

col_loop:
    LOCAL_GET 1
    PUSH ZP_W
    LOAD64
    LT
    JMP_Z row_next

    ; Compute 8-bit wave index: ((x * 3) + (y * 5) + phase) & 255
    LOCAL_GET 1
    PUSH 3
    MUL
    LOCAL_GET 0
    PUSH 5
    MUL
    ADD
    PUSH ZP_PHASE
    LOAD64
    ADD
    PUSH 255
    AND

    ; Map index 0..255 to 16-entry palette (index >> 4)
    PUSH 4
    SHR
    PUSH 3
    SHL
    PUSH palette
    ADD
    LOAD64
    DEO PORT_SCR_COLOR

    ; Pack pixel coordinate: (x << 16) | (y & 0xFFFF)
    LOCAL_GET 1
    PUSH 16
    SHL
    LOCAL_GET 0
    PUSH 0xFFFF
    AND
    OR
    DEO PORT_SCR_PIXEL

    LOCAL_GET 1
    PUSH 1
    ADD
    LOCAL_SET 1
    JMP col_loop

row_next:
    LOCAL_GET 0
    PUSH 1
    ADD
    LOCAL_SET 0
    JMP row_loop

row_done:
    RET

    PUSH 0
    DEO PORT_SCR_DRAW
    JMP frame_loop

halt_vm:
    PUSH 0
    DEO PORT_SYS_HALT
    HALT

; 16-entry big-endian 64-bit palette table (low 24 bits hold RGB)
palette:
    DQ 0x09162E, 0x0C2244, 0x10315E, 0x15437B
    DQ 0x1B589B, 0x2270BD, 0x2C8CDD, 0x39A8F0
    DQ 0x4FC2FA, 0x6FD6FC, 0x92E5FD, 0xB5F0FE
    DQ 0xD4F7FF, 0xEAFBFF, 0xF7FDFF, 0xFFFFFF
