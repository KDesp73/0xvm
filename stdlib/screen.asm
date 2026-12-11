; SPDX-License-Identifier: MIT
; Screen device conveniences (host-provided; see docs/Machine-Contract.md).
; Include this once; it pulls in ports.asm for the port constants.

INCLUDE "ports.asm"

IFNDEF STD_SCREEN
EQU STD_SCREEN 1

; -> [..., width, height]
MACRO SCREEN_SIZE
    DEI SCREEN_WIDTH
    DEI SCREEN_HEIGHT
ENDMACRO

; [..., packed RGB] -> set the colour used by PLOT and CLEAR
MACRO SET_COLOR
    DEO SCREEN_COLOR
ENDMACRO

; [..., x, y] -> plot one pixel with the current colour
MACRO PLOT_XY x, y
    PUSH (%x << 16) | %y
    DEO SCREEN_PIXEL
ENDMACRO

; [..., packed x/y] -> plot one pixel (x in the high 16 bits, y in the low)
MACRO PLOT
    DEO SCREEN_PIXEL
ENDMACRO

; present the dirty region (the DEO value is ignored)
MACRO DRAW
    PUSH 0
    DEO SCREEN_DRAW
ENDMACRO

; fill the framebuffer with the current colour (value ignored)
MACRO CLEAR
    PUSH 0
    DEO SCREEN_CLEAR
ENDMACRO

; [..., packed index/RGB] -> define one palette entry (index << 24 | RGB)
MACRO SET_PALETTE
    DEO SCREEN_PALETTE
ENDMACRO

; [..., x, y, w, h] -> fill a rectangle with the current colour
MACRO FILL_XYWH x, y, w, h
    PUSH (((%x) & 0xFFFF) << 48) | (((%y) & 0xFFFF) << 32) | (((%w) & 0xFFFF) << 16) | ((%h) & 0xFFFF)
    DEO SCREEN_FILL
ENDMACRO

; [..., packed x/y/w/h] -> fill a rectangle with the current colour
MACRO FILL
    DEO SCREEN_FILL
ENDMACRO

; [..., address] -> source address for the next BLIT, TILE, or SPRITE
MACRO SET_SRC
    DEO SCREEN_SRC
ENDMACRO

; [..., stride] -> source row stride for BLIT (0 means the blit width)
MACRO SET_STRIDE
    DEO SCREEN_STRIDE
ENDMACRO

; [..., x, y, w, h] -> copy an indexed rectangle from RAM
MACRO BLIT_XYWH x, y, w, h
    PUSH (((%x) & 0xFFFF) << 48) | (((%y) & 0xFFFF) << 32) | (((%w) & 0xFFFF) << 16) | ((%h) & 0xFFFF)
    DEO SCREEN_BLIT
ENDMACRO

; [..., packed x/y/w/h] -> copy an indexed rectangle from RAM
MACRO BLIT
    DEO SCREEN_BLIT
ENDMACRO

; [..., x, y] -> draw the 8x8 1-bit tile at SRC using the current colour
MACRO TILE_XY x, y
    PUSH ((%x) << 16) | (%y)
    DEO SCREEN_TILE
ENDMACRO

; [..., packed x/y] -> draw the 8x8 1-bit tile at SRC
MACRO TILE
    DEO SCREEN_TILE
ENDMACRO

; [..., x, y] -> draw the 8x8 2-bit sprite at SRC (palette index 0 is clear)
MACRO SPRITE_XY x, y
    PUSH ((%x) << 16) | (%y)
    DEO SCREEN_SPRITE
ENDMACRO

; [..., packed x/y] -> draw the 8x8 2-bit sprite at SRC
MACRO SPRITE
    DEO SCREEN_SPRITE
ENDMACRO

ENDIF
