# 0xvm Design Language

> Visual conventions for first-party hosts, the boot ROM, and personal ROMs.

This guide describes the house style used across 0xvm. It is a shared visual
language, not a restriction on third-party ROMs. A ROM can follow it closely,
borrow parts of it, or use a completely different look.

For the machine interface behind these visuals, see the
[Machine Contract](Machine-Contract.md). For host behavior, see
`hosts/README.md` in the repository.

## 1. Scope

The house style applies to:

- first-party hosts
- the built-in boot ROM
- first-party and personal ROMs that want a consistent 0xvm look

Third-party ROMs are free to define their own palette, layout, typography, and
drawing style. Hosts should keep chrome minimal so a ROM can control most of
the screen.

## 2. Visual principles

1. **Small palette.** First-party visuals use four color roles. The limited
   palette keeps screens clear and easy to read.
2. **Grid-first layout.** UI elements align to an 8 by 8 pixel tile grid.
   Edges stay crisp; avoid blur, gradients, and drop shadows.
3. **Low chrome.** Put titles, status text, and controls inside the ROM or
   system view when possible. The host window should not compete with the ROM.
4. **Data looks like UI.** Memory views, registers, cursors, and game graphics
   can use the same tile and pixel primitives.

## 3. Screen model

The Screen device gives ROMs a pixel framebuffer. Colors are written as RGB
values, so the four slots below are naming conventions, not VM state. The house
style treats the framebuffer as a tile-friendly canvas.

| Property | House convention |
| --- | --- |
| Tile | 8 by 8 pixels |
| Common reference size | 320 by 240 pixels |
| Scaling | Integer scale factors such as 1x, 2x, or 3x |
| Layers | Background for panels and text, foreground for cursors and overlays |

The reference size is a convention, not a hardware limit. Hosts may choose
their own window or canvas size, and ROMs should read the Screen size from the
device ports when layout needs to adapt.

## 4. Palette roles

First-party visuals assign meaning to four palette slots. The values below are
examples; first-party hosts currently use Deep Ink. Hosts and ROMs may choose
other colors, but the roles should stay recognizable.

| Slot | Role | Deep Ink | Paper |
| ---: | --- | --- | --- |
| `0` | Canvas / background | `#060907` | `#FBFCF8` |
| `1` | Primary ink / text / active borders | `#F2F6F0` | `#0B100C` |
| `2` | Structure / muted frames / grids | `#2A352C` | `#C7D0C6` |
| `3` | Accent / focus / cursor / highlight | `#B9E5AD` | `#4E8B5A` |

Use slot `1` on slot `0` for most text. Reserve slot `3` for focus, active
controls, cursors, and small highlights. Large areas filled with the accent
color make the screen noisy and reduce its effect.

## 5. Tile formats

The house style uses two simple tile formats as reference conventions for
graphics data:

| Format | Size | Pixels | Typical use |
| --- | ---: | --- | --- |
| `.icn` | 8 bytes | 8 by 8, 1-bit | Fonts, icons, borders, simple masks |
| `.chr` | 16 bytes | 8 by 8, 2-bit | Sprites, shaded emblems, UI art |

An `.icn` tile stores one byte per row. Each bit selects foreground or
background. A `.chr` tile stores two 8-byte bitplanes, producing values from
`0` to `3` for the four palette roles.

These formats are optional data conventions. A ROM may store graphics in any
layout that fits its program.

The Screen blitter consumes the same layouts. `SCREEN_TILE` draws one 8-byte
`.icn` tile with the current colour, and `SCREEN_SPRITE` draws one 16-byte
`.chr` tile through palette slots `0..3` with slot `0` transparent. For larger
images, set `SCREEN_SRC` to the data address and use `SCREEN_BLIT` with a row
stride; each source byte is a palette index and `0xFF` is a transparent colour
key. `SCREEN_FILL` covers solid panels without a per-pixel loop. `DRAW` presents
the accumulated dirty rectangle, so an animation can clear and redraw only the
regions it owns.

## 6. Typography and UI primitives

### Bitmap font

The house bitmap font uses an 8 by 8 cell. Glyphs should keep hexadecimal
digits, punctuation, and brackets easy to distinguish. A compact font can also
reserve glyph slots for UI symbols such as arrows, markers, and status icons.

### Common UI pieces

| Primitive | House treatment |
| --- | --- |
| Hairline box | 1-pixel border in slot `2` |
| Header strip | 8-pixel row with inverted colors, title left, status right |
| Button | Flat rectangle; idle uses slot `2`, active uses slot `3` |
| Track / scrollbar | Simple slot `2` track with a slot `1` or `3` thumb |
| Cursor | Crisp foreground shape that stays visible over light and dark areas |

Buttons and panels should stay flat. Avoid rounded corners, gradients, and
animated shadows in first-party system views.

## 7. Boot screen and host alignment

The boot ROM is the default first-party visual reference. It is assembled from
`first-party/boot.asm` and uses the same bytes in the CLI, SDL3, and browser hosts.

The boot ROM checks `SYS_CAPS` and chooses one path:

- **Text-only hosts** print the block-glyph logo from `docs/LOGO.txt`, followed
  by author, license, and VM information.
- **Screen hosts** draw the logo from `assets/logo.png` as a 200 by 144 image,
  then show centered author, license, and VM information below it.

The screen layout uses the Deep Ink palette roles, an inverted header strip, a
hairline box, and an accent status line. It stays visible until Escape or a
window close request.

Browser hosts load the built-in boot ROM automatically. The page provides
Run/Pause, Restart, file loading, screen-size presets, and console controls.
Changing the screen size restarts the current ROM at the selected resolution.

When a host needs extra space around the ROM image, pad with slot `0` and keep
the ROM content at an integer scale. Terminal hosts that emulate pixels should
map the same four palette roles to terminal colors as closely as possible.