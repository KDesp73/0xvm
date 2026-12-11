# Machine Contract (v2)

> The frozen ABI shared by the assembler, emulator, ROMs, and hosts. ABI v2
> replaces v1's core I/O opcodes with a device page; old `PRINT*`/`READ*`
> opcodes are not compatible.

## 1. Scope and decisions

This ABI is implemented and frozen. It describes what a ROM can rely on, not
the internals of one host. Opcode numbers, the memory map, the image format,
and device ports are stable so that ROMs outlive their assembler.

| Question | Decision |
| --- | --- |
| Base architecture | Keep the 64-bit core: 64-bit cells, 64-bit arithmetic, floats, `CALL`/`ENTER`/`LOCAL_*` |
| Address space | 64 KiB, byte-addressed, 16-bit addresses |
| Instruction encoding | 8-bit opcode with fixed, per-opcode immediate widths |
| I/O | Host device callbacks through `DEI`/`DEO`; no I/O opcodes in the core |

Non-goals are moving a running machine between hosts, growing memory at
runtime, and host-specific I/O policy in the core. The machine is local and
ROMs are its distribution unit.

## 2. Design principles

1. **Implementation-first.** A feature is worth adding only if a second
   emulator can implement it cheaply.
2. **Frozen ABI.** Opcode numbers, memory map, image format, and device ports
   do not change casually.
3. **ROM is the distribution unit.** Programs ship as byte images, not as text
   that every host must parse again.
4. **Thin host boundary.** The core knows only bytes, stacks, RAM, and two port
   opcodes. Screens, keyboards, and files belong to host devices.

## 3. Numbers and state

- A **cell** is 64 bits (`int64_t`). `ADD`, `SUB`, `MUL`, shifts, and bitwise
  operations use two's-complement wrapping arithmetic.
- Floats are raw IEEE-754 bit patterns in cells; the VM has no type tags.
- Addresses and instruction pointers are 16-bit unsigned (`uint16_t`).
- All multi-byte values, both immediates and RAM values, are big-endian.
- `ticks` counts successfully executed instructions, including `HALT` and
  device-driven halts.

The state holds registers, one operand stack, call-frame metadata, allocator
metadata, addressable RAM, and host device callbacks. Stacks and metadata live
**outside** addressable RAM, as in Uxn; only `mem` is reachable by load/store
instructions.

| Field | Width | Meaning |
| --- | --- | --- |
| `ip` | 16-bit | Byte address of the next instruction in `mem` |
| `sp` | 16-bit | Number of live cells on the operand stack (0..256) |
| `fp` | 16-bit | Index in the stack of the current frame's first local |
| `fsp` | 16-bit | Number of live call frames (0..64) |
| `hp` | 16-bit | Allocator bump pointer into the heap; initial value `0x4000` |
| `ticks` | 64-bit | Successfully executed instructions |
| `dev` | pointers | Host read/write callbacks plus an opaque context |

Device callbacks are host wiring, not machine state: `vm_free()` and image
loading preserve callbacks installed after `vm_init()`. A fresh `vm_init()`
starts with no callbacks, so a host installs them before running a ROM.

Fixed capacities:

- operand stack: **256 cells** (2048 bytes outside RAM)
- call frames: **64** entries (`ret_ip`, `prev_fp`)
- allocator blocks: **64** entries (`addr`, `size`, `live`)
- addressable RAM: **65536 bytes** (`mem[0x0000..0xFFFF]`)
- device ports: **256** entries outside RAM

No buffer grows at runtime. Overflow, underflow, and exhausted metadata are
errors, not wrap-around behaviour.

## 4. Memory map

```
0x0000 ─────────────── zero page (256 bytes)
0x0100 ─────────────── ROM image: code + data
0x3FFF ─────────────── end of image region
0x4000 ─────────────── heap start (hp = 0x4000)
0xFFFF ─────────────── end of RAM

device page: 256 ports outside RAM (DEI/DEO only)
```

- The loader writes the ROM payload at `0x0100`. Maximum payload size is
  `0x3F00` bytes (16128).
- `0x0000..0x00FF` is ordinary addressable RAM, intended for frequently used
  variables. The ROM does not pre-fill it.
- `ALLOC` returns addresses in `0x4000..0xFFFF`; the heap grows upward from
  `0x4000`. Allocation sizes are rounded up to a multiple of 8.
- Ports are **not** RAM addresses: `DEI`/`DEO` immediates select host devices,
  and no load/store instruction can reach them.

## 5. Instruction encoding

Every instruction begins with one opcode byte. The numbers are explicit
because retired I/O opcodes remain reserved:

- `0x00..0x40`, `0x46..0x7F`: current core opcodes and reserved slots.
- `0x0E` and `0x41..0x45`: permanently unassigned (retired v1 I/O opcodes).
- `0x80`: `DEI` (device input).
- `0x81`: `DEO` (device output).
- `0x82..0xFF`: reserved for future devices or vectors.

Immediate widths are fixed per opcode:

| Immediate | Opcodes | Total bytes | Encoding |
| --- | --- | ---: | --- |
| none | all others | 1 | — |
| 1 byte | `ENTER` (0x2E), `LOCAL_GET` (0x2F), `LOCAL_SET` (0x30), `DEI` (0x80), `DEO` (0x81) | 2 | unsigned index/port 0..255 |
| 2 bytes | `JMP` (0x09), `JMP_Z` (0x0A), `CALL` (0x2B) | 3 | big-endian absolute byte address |
| 8 bytes | `PUSH` (0x02), `PUSHF` (0x32) | 9 | big-endian `int64` / raw 64-bit double |

Fetching reads `mem[ip]`, looks up the immediate width, advances `ip` by
`1 + width`, and decodes the immediate from `mem`. Jump and call targets are
absolute byte addresses, not instruction indices.

`CALL_I` (0x2C) and `JMP_I` (0x31) are single-byte opcodes that take their
target from the stack.

## 6. Execution semantics

- `HALT` (0x00) leaves `ip` on the halt instruction and returns `VM_HALTED`.
- `RET` (0x2D) pops a result, restores `ip` and `fp` from the top frame, and
  leaves the result on the caller's stack.
- `CALL` (0x2B) pushes `{return_ip, fp}` and jumps; `ENTER n` reserves `n`
  zeroed locals at `[fp, fp+n)`; `LOCAL_GET`/`LOCAL_SET` index only that region.
- `ALLOC` pops a positive size, rounds it to 8, reuses a dead block when one
  fits, and otherwise bumps `hp`; `FREE` marks a live block dead.
- Loads and stores may address any byte in RAM, as long as the full access
  width fits in `0x0000..0xFFFF`. This lets programs read static data directly
  from the image region. `hp` constrains only `ALLOC`/`FREE`, not ordinary
  loads and stores. Multi-byte values use big-endian byte order.
- `DEI port` checks stack room, reads one cell from the host, then pushes it.
- `DEO port` requires a cell, writes it to the host, then pops it. A callback
  may return `VM_OK`, `VM_HALTED`, or `VM_ERR_IO`.

`PRINT`, `FPRINT`, `PRINT_STR`, `PRINT_CHAR`, `READ_INT`, and `READ_STR` are
not opcodes. They are optional macros in `stdlib/console.asm` that expand to
device port accesses in the payload; a program must opt in by including that
file. The same holds for `INC`/`DEC`/`NEG` and `GET`/`SET` in other standard
library files.

The source-level `INCLUDE`, `IF`/`IFDEF`/`IFNDEF`, and `MACRO` directives are
handled by the assembler. They emit no instruction and require no change to
any opcode, device port, or ROM header.

## 7. Reset and halt

On load:

1. all of `mem` is zeroed;
2. stacks, frames, and block metadata are zeroed; `sp = fp = fsp = 0`;
3. `hp = 0x4000`;
4. `ip` is set to the image entry point, normally `0x0100`;
5. `ticks = 0`;
6. installed device callbacks are preserved.

Execution proceeds until `HALT`, a device halt, or an error. There is no
interrupt mechanism in this contract; event vectors are reserved for a future
device extension.

## 8. Image format

ROM files use a 16-byte header followed by the payload:

| Offset | Size | Field |
| ---: | ---: | --- |
| 0 | 4 | Magic `56 4D 49 4D` (`"VMIM"`) |
| 4 | 1 | Format version, currently `2` |
| 5 | 1 | Flags, must be `0` |
| 6 | 2 | Reserved, must be `0` |
| 8 | 2 | Payload length, big-endian, `0..0x3F00` |
| 10 | 2 | Entry point, big-endian, normally `0x0100` |
| 12 | 4 | Reserved, must be `0` |

The loader copies exactly `payload length` bytes to `mem[0x0100..]`, zeroes the
rest of RAM, and sets `ip` to the entry point. The entry point must lie inside
the loaded payload; otherwise loading fails.

## 9. Errors

Not every byte sequence is a valid program. Invalid opcodes, bad jump targets,
stack overflow or underflow, bad addresses, allocation failures, and device
failures return the existing `VM_ERR_*` statuses. A failed instruction leaves
all VM state unchanged, which the test suite requires and debuggers benefit
from. Uxn's "any byte sequence is a valid program" property is deliberately
not adopted.

A device callback that changes host state has effects outside `VmState`.
Callbacks must not mutate VM state unless they can complete successfully. On a
device halt, `ip` stays on the `DEI`/`DEO` instruction and `ticks` increments:
`DEO` consumes its cell, while `DEI` does not push a result.

## 10. Host boundary and ports

The core depends on no platform headers and performs no I/O itself. A host
provides a ROM image, a step/run loop, and callbacks with this shape:

```c
VmStatus read(void *ctx, VmState *vm, uint8_t port, int64_t *out);
VmStatus write(void *ctx, VmState *vm, uint8_t port, int64_t value);
```

Callbacks return `VM_OK`, `VM_HALTED`, or `VM_ERR_IO`. The callback context and
all formatting and input policy belong to the host.

The CLI and SDL3 hosts share the System/Console implementation in
`apps/common/host.c`. The browser host implements equivalent System/Console
callbacks in `hosts/wasm/main.c` and provides Screen, Controller, and timer ports
like SDL3:

| Port | Name | Access | Meaning |
| ---: | --- | --- | --- |
| `0x00` | `VM_SYS_VERSION` | read | ROM format version |
| `0x01` | `VM_SYS_DEBUG` | read/write | tick-prefix flag |
| `0x02` | `VM_SYS_HALT` | write | halt with `VM_HALTED` |
| `0x03` | `VM_SYS_CAPS` | read | host capability bitmask (see below) |
| `0x10` | `VM_CONSOLE_PUTC` | write | low byte to stdout |
| `0x11` | `VM_CONSOLE_GETC` | read | one byte from stdin (`0` on EOF) |
| `0x12` | `VM_CONSOLE_PUTI` | write | signed decimal + newline |
| `0x13` | `VM_CONSOLE_PUTF` | write | double bits + newline |
| `0x14` | `VM_CONSOLE_PUTS_ADDR` | write | RAM address of the string to write |
| `0x15` | `VM_CONSOLE_PUTS_LEN` | write | length of the string to write |
| `0x16` | `VM_CONSOLE_PUTS` | write | string + newline (value ignored) |
| `0x17` | `VM_CONSOLE_GETS_ADDR` | write | RAM address for input |
| `0x18` | `VM_CONSOLE_GETS_MAX` | write | maximum input length |
| `0x19` | `VM_CONSOLE_GETS` | write | read a line into RAM (value ignored) |
| `0x1A` | `VM_CONSOLE_GETS_LEN` | read | length from the last `GETS` |
| `0x1B` | `VM_CONSOLE_GETI` | read | one integer from stdin |
| `0x20` | `VM_SCREEN_WIDTH` | read | framebuffer width in pixels |
| `0x21` | `VM_SCREEN_HEIGHT` | read | framebuffer height in pixels |
| `0x22` | `VM_SCREEN_COLOR` | write | RGB colour in the low 24 bits |
| `0x23` | `VM_SCREEN_PIXEL` | write | `x` in the high 16 bits, `y` in the low 16 |
| `0x24` | `VM_SCREEN_DRAW` | write | present the dirty region (value ignored) |
| `0x25` | `VM_SCREEN_CLEAR` | write | fill with the current colour (value ignored) |
| `0x26` | `VM_SCREEN_FILL` | write | fill a rectangle; packed `x/y/w/h` |
| `0x27` | `VM_SCREEN_SRC` | write | RAM address of the next blit source |
| `0x28` | `VM_SCREEN_STRIDE` | write | source row stride (`0` means the blit width) |
| `0x29` | `VM_SCREEN_BLIT` | write | indexed rectangle from RAM; packed `x/y/w/h` |
| `0x2A` | `VM_SCREEN_TILE` | write | 8x8 1-bit tile at `SRC`; packed `x/y` |
| `0x2B` | `VM_SCREEN_SPRITE` | write | 8x8 2-bit sprite at `SRC`; packed `x/y` |
| `0x2C` | `VM_SCREEN_PALETTE` | write | palette entry: `index << 24 | RGB` |
| `0x30` | `VM_CONTROLLER_KEY` | read | next key-down, `0` if none (consumes) |
| `0x31` | `VM_CONTROLLER_QUIT` | read | `1` after a window-close request |
| `0x32` | `VM_CONTROLLER_MOUSE_X` | read | pointer `x` in framebuffer pixels |
| `0x33` | `VM_CONTROLLER_MOUSE_Y` | read | pointer `y` in framebuffer pixels |
| `0x34` | `VM_CONTROLLER_MOUSE_BUTTONS` | read | button bitmask: `0x01` left, `0x02` right, `0x04` middle |
| `0x40` | `VM_TIMER_MS` | read | milliseconds since host start |

`VM_SYS_CAPS` returns a bitmask of `VM_CAPS_CONSOLE` (`0x01`),
`VM_CAPS_SCREEN` (`0x02`), `VM_CAPS_CONTROLLER` (`0x04`), and `VM_CAPS_TIMER`
(`0x08`). A ROM can branch on this mask before touching optional devices. The
supplied hosts always provide the Console.

The rectangle ports pack `x`, `y`, `width`, and `height` into one cell:
`x << 48 | y << 32 | width << 16 | height`, with each field in the low 16 bits.
`FILL` clips the rectangle to the framebuffer. `BLIT` reads `width` bytes per
source row starting at `SRC`, advancing by `STRIDE` (or `width` when `STRIDE` is
`0`); each byte indexes the palette and `0xFF` is transparent.
`TILE` reads eight 1-bit rows from `SRC` and draws set bits with the current
colour. `SPRITE` reads two 8-byte bitplanes from `SRC`, combining them into
palette indices `0..3`; index `0` is transparent. `PALETTE` default entries are
the Deep Ink canvas, ink, structure, and accent colours; higher entries start
black.

`DRAW` presents only the union of pixels changed since the previous `DRAW`,
which lets a host update one texture rectangle instead of reading the whole
framebuffer. Hosts may present more than the dirty rectangle but must never
show less. `CLEAR`, `PIXEL`, `FILL`, `BLIT`, `TILE`, and `SPRITE` all update the
dirty region.

Screen, Controller, and timer ports are optional: using them depends on a host
that provides them, and reads of unprovided ports return `VM_ERR_IO`.
Controller key codes are `0` for none, `1..4` for up/down/left/right, `5` for
space, `6` for enter, `7` for escape, `8` for backspace, `9` for delete, and
`32..126` for printable ASCII. A key is delivered once and cleared by the
read. Port `0x41` is a sleep/yield extension in the SDL3 and browser hosts; it
is not part of this ABI. Other hosts may assign other ports as they wish.

Read ports are synchronous and blocking: `GETC`, `GETI`, and `GETS` wait for
host input and have no ready/status port. `GETC` reports EOF as `0`; `GETI`
reports EOF, unparseable input, and overflow as `0`; `GETS` reports EOF as an
empty line. Stream errors return `VM_ERR_IO`.

Instruction tracing (`-t`) and the `-D` tick prefix are host policies, not
machine state. `-D` enables `VM_SYS_DEBUG`, which the Console device reads when
formatting output.

## 11. Implementation notes

The core in `include/vm.h` and `src/vm.c` keeps all state in a fixed `VmState`
and fetches instructions from `mem`; it has no `realloc` or stdio calls. The
assembler emits v2 `VMIM` ROMs and maps source lines by absolute byte address.
`0xasm`, `0xdis`, `0xrom`, and `0xdb` are built from the same core and decoder;
`0xvm` accepts assembly source or a ROM. See
[VM Implementation](VM-Implementation.md) for the code layout.

`tests/conformance.asm` is an executable v2 image that exercises every opcode
and immediate shape, the full System/Console port set, and ends with a device
halt. Its output is compared with `tests/conformance.expected` using input
`B-7\nhey\n`: `make conformance-check` runs it through `0xvm`, `make sdl-check`
runs it through `0xvm-sdl` with dummy video, and `0xtest` runs it in a fresh
scripted host. The C tests also check atomic errors for reserved and retired
opcodes, truncated immediates at the RAM boundary, stack overflow and
underflow, division by zero, bad addresses and targets, bad frames and locals,
heap overflow, and device errors.
