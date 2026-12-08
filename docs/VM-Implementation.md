# VM Implementation

> How this repository assembles programs, runs them, and tests the frozen
> [Machine Contract](Machine-Contract.md).

## 1. Overview

This project is a small, single-threaded stack VM in the spirit of Uxn. Source
text becomes a byte payload, the payload is wrapped in a `VMIM` ROM, and a host
loads it into 64 KiB of RAM and runs it until a halt or error. `0xvm` can also
assemble a source file on the fly.

The core is deliberately simple. It keeps registers, stacks, and metadata in a
fixed `VmState`, reads instructions from RAM, and calls a host callback when a
program touches a device. Buffers never grow at runtime, and the core has no
stdio calls.

## 2. Code layout

| Path | Role |
| --- | --- |
| `include/vm.h`, `src/vm.c` | Machine state, decoder, interpreter, loader, heap allocator, and device dispatch |
| `include/asm.h`, `src/asm.c` | Two-pass assembler: expressions, macros, data, and ROM writer |
| `include/dis.h`, `src/dis.c` | Instruction decoder used by `0xdis`, `0xdb`, and tests |
| `apps/asm`, `apps/dis`, `apps/rom` | The `0xasm`, `0xdis`, and `0xrom` tools |
| `apps/db/` | `0xdb`, a scripted debugger with breakpoints and source views |
| `apps/common/` | File and ROM helpers, plus the System/Console device implementation |
| `apps/test/main.c` | Entry point for `0xtest` |
| `hosts/cli`, `hosts/sdl3`, `hosts/wasm` | Terminal, SDL3, and browser hosts |
| `stdlib/*.asm` | Opt-in port names and macros for common tasks |
| `examples/`, `tests/` | Example programs, golden outputs, and test suites |
| `Makefile`, `make/*.mk` | Build, check, and example targets |
| `scripts/build_docs.py` | Builds the single-page docs from `docs/*.md` |

The core, assembler, and decoder are packaged as `build/lib0xvm.a` and
`build/lib0xvm.so`. Native tools and hosts link the static library. The browser
build compiles `src/*.c` together with its host source instead. Third-party
applications can link the same library; see [Embedding 0xvm](Embedding.md) for
the C lifecycle and the Python, Rust, and JavaScript bindings.

## 3. State and loading

The whole machine is one struct. Nothing in it owns heap memory, and the device
context belongs to the host:

```c
typedef struct {
    void *ctx;
    VmDeviceRead read;   /* VmStatus(void *, VmState *, uint8_t, int64_t *) */
    VmDeviceWrite write; /* VmStatus(void *, VmState *, uint8_t, int64_t) */
} VmDevice;

typedef struct {
    uint16_t ret_ip;   /* byte address to resume at after RET */
    uint16_t prev_fp;  /* caller's frame pointer */
} VmFrame;

typedef struct {
    uint16_t addr;
    uint16_t size;     /* allocated size, rounded up to 8 */
    uint8_t  live;     /* 1 = in use, 0 = available for reuse */
} VmBlock;

typedef struct VmState {
    uint16_t ip;       /* byte address of the next instruction in mem */
    uint16_t sp;       /* live cells on the operand stack */
    uint16_t fp;       /* index of the current frame's first local */
    uint16_t fsp;      /* live call frames */
    uint16_t hp;       /* allocator bump pointer; starts at 0x4000 */
    uint64_t ticks;    /* successfully executed instructions */

    int64_t  stack[256];
    uint8_t  mem[65536];
    VmFrame  frames[64];
    VmBlock  blocks[64];
    uint16_t block_count;
    VmDevice dev;      /* host callbacks; preserved across resets */
} VmState;
```

`vm_init()` zeroes the struct, sets `hp = 0x4000`, and clears device callbacks.
`vm_free()` resets to that state but keeps the callbacks. Image loading also
keeps them, since they are host wiring rather than reset state.

`vm_load_image()` and `vm_load_rom()` zero RAM and metadata, copy the payload
to `0x0100`, set `ip` to the entry point, set `hp = 0x4000`, and leave
`ticks = 0`. The entry must lie inside the payload. `vm_load_rom()` first checks
the 16-byte header and requires the buffer to be exactly header plus payload.
Malformed images return `VM_ERR_BAD_IP` without changing the state.

RAM is 64 KiB. `0x0000..0x00FF` is the zero page, `0x0100..0x3FFF` holds the
image (at most `0x3F00` bytes), and `0x4000..0xFFFF` is the heap region. Loads
and stores may reach any byte of RAM as long as the full access fits; `hp`
only bounds `ALLOC`. The 256 device ports are outside RAM and reachable only
through `DEI` and `DEO`.

## 4. Fetch, decode, and step

`vm_inst_size()` reports the encoded size of an opcode. `decode()` reads
`mem[ip]`, uses a 256-entry table for the immediate width, checks that the
whole instruction fits in RAM, and fills in the opcode, immediate, and the
address after the instruction. Direct jump and call targets are absolute byte
addresses. `CALL_I` and `JMP_I` are one-byte opcodes that take the target from
the stack. `vm_opcode_name()` prints `RESERVED` for unassigned values.

`vm_step()` runs one instruction. Normally `ip` becomes the address after that
instruction; jumps, calls, `RET`, `HALT`, and device halts change that rule.
`HALT` and a callback returning `VM_HALTED` leave `ip` on the current
instruction. `ticks` increases only after a successful step.

`vm_run(vm, max_steps)` repeats `vm_step()` until it returns a non-`VM_OK`
status or the budget is used up. `max_steps == 0` means no limit; exhausting a
nonzero budget returns `VM_OK`, so the caller can resume later.

Every instruction checks its preconditions before changing state. Binary ops
check stack depth, `DIV`/`MOD` check the divisor, jumps check their targets
before consuming values, and `ALLOC` checks size, rounding, stack room, heap
room, and metadata room before touching `hp` or the block list. A failed step
leaves registers, RAM, stack, frames, and metadata exactly as they were.

## 5. Instruction behavior

The [Assembly Language](Assembly-Language.md) reference lists every
instruction and its stack effect. The interpreter follows those rules; these
are the implementation details that are easy to miss when reading `src/vm.c`:

| Area | What the code does |
| --- | --- |
| Arithmetic | Uses unsigned operations and casts back to `int64_t`, avoiding undefined signed overflow. `DIV`/`MOD` check for zero first and handle `b == -1` specially. |
| Comparisons and logic | Push `1` or `0`, so they feed `JMP_Z` directly. `SHL`/`SHR` mask the count to `0..63`; `SHR` is logical. |
| Stack shuffling | `SWAP`, `OVER`, `ROT`, and `PICK` validate depth; `PICK` rejects an index outside the remaining stack. |
| Control flow | `JMP_Z` and `JMP_I` validate targets before popping. `CALL` saves the next address and `fp`; `CALL_I` pops its target first. `RET` restores both and leaves one result for the caller. |
| Locals | `ENTER n` zeroes `n` slots on the operand stack. `LOCAL_GET`/`LOCAL_SET` check the index against the current frame's local region. |
| Heap | `ALLOC` requires a positive size, rounds up to 8, and reuses a fitting dead block before bumping `hp`. A reused block may split into a live prefix and a dead suffix. `FREE` accepts a live block's start address. |
| RAM | Loads and stores are big-endian. Stores take the address on top of the stack. Out-of-range access returns `VM_ERR_BAD_ADDR`. |
| Floats | Cells hold raw IEEE-754 bits. `memcpy` helpers convert between bits and `double`. `FTOI` maps NaN to `0` and saturates out-of-range or infinite values to `INT64_MIN` or `INT64_MAX`. |
| Devices | `DEI` checks stack room and a callback; `DEO` checks depth before reading the value. Both interpret `VM_OK`, `VM_HALTED`, and `VM_ERR_IO` from the host. |

`ALLOC` replaces its size operand with the returned address. `RET` requires a
result on the stack. A device callback returns `VM_OK`, `VM_HALTED`, or
`VM_ERR_IO`; other statuses are treated as `VM_ERR_IO`. On a device halt,
`DEO` has consumed its cell and `DEI` has not pushed a result. Side effects
outside `VmState` are not rolled back, so callbacks must avoid changing VM
state unless they can succeed.

Status names come from `vm_status_str()`. The full list is `VM_OK`,
`VM_HALTED`, `VM_ERR_BAD_IP`, `VM_ERR_BAD_OP`, `VM_ERR_STACK_OVERFLOW`,
`VM_ERR_STACK_UNDERFLOW`, `VM_ERR_HEAP_OVERFLOW`, `VM_ERR_BAD_ADDR`,
`VM_ERR_DIV_ZERO`, `VM_ERR_IO`, `VM_ERR_BAD_FRAME`, and `VM_ERR_BAD_LOCAL`.

## 6. Devices and hosts

The core has no I/O code. `VmDevice` holds a read callback, a write callback,
and an opaque host context. `host_read()` and `host_write()` in
`apps/common/host.c` route a port to a registered range; unknown ports return
`VM_ERR_IO`.

| Host | Source | Devices |
| --- | --- | --- |
| `0xvm` | `hosts/cli/main.c` | System and Console; `-t` trace, `-D` tick prefix, `-p` profile |
| `0xvm-sdl` | `hosts/sdl3/main.c` | System, Console, Screen, Controller, timer, and a host sleep port |
| Browser | `hosts/wasm/main.c`, `app.js`, `library.js` | The same set over a canvas, keyboard events, and a timer |

The SDL3 and browser hosts advertise their extra devices through
`VM_SYS_CAPS`. Screen writes update an offscreen framebuffer and `DRAW`
presents it. Console `PUTS` and `GETS` latch an address and length and validate
the RAM range before touching `mem`; `GETS` strips the newline and records its
length for `GETS_LEN`. Reads block until input arrives. `-D` sets
`VM_SYS_DEBUG`, which the Console uses to prefix formatted output with
`[vm tick=N]`. Port `0x41` is a host-specific sleep or frame-yield extension,
not part of the ABI.

## 7. Assembler

`src/asm.c` is a line-oriented, two-pass assembler. One instruction or
directive goes on each line; mnemonics and directive names are
case-insensitive, while labels and constants are case-sensitive. Comments start
with `;`, `#`, or `//` and are ignored inside quoted strings. Labels have the
form `name:` and resolve to absolute byte addresses.

The first pass records labels, instructions, data, and directives. The second
pass assigns addresses and emits bytes in this layout:

```
VM_IMAGE_START + 0:  JMP <code_start>       (3-byte entry stub)
VM_IMAGE_START + 3:  static data from DB/DW/DQ/STR/ALIGN
VM_IMAGE_START + n:  encoded instructions
```

`DB`, `DW`, `DQ`, `STR`, and `ALIGN` add static data. `STR` recognizes `\n`,
`\r`, `\t`, `\0`, `\\`, `\"`, and `\xNN` escapes, and `ALIGN n` pads the data
area to a multiple of `n` (1..4096). Labels on data directives point into RAM,
so programs use `LOAD*`/`STORE*` to read them; the payload is never copied into
the heap. The result must fit in `VM_IMAGE_MAX` (16128 bytes).

Integer expressions are accepted by `PUSH`, `ENTER`, `LOCAL_GET`/`LOCAL_SET`,
jump targets, `DEI`/`DEO` ports, `EQU`, and numeric data. They support decimal
and `0x` hex literals, unary `+ - ~`, C-like binary operators, parentheses, and
earlier constants. Arithmetic wraps in `uint64_t`; division by zero is an
error; shifts of 64 or more yield zero; and `-9223372036854775808` is accepted
as `INT64_MIN`. `PUSHF` takes a float literal instead.

`INCLUDE`, `IF`/`ELIF`/`ELSE`/`ENDIF`, `IFDEF`/`IFNDEF`, and
`MACRO`/`ENDMACRO` are expanded by the assembler and emit no VM opcode.
Includes search the including file's directory, then `0xasm -I` directories,
then the built-in `stdlib/` directory; nesting is limited to 32 levels and
cycles are rejected. Macro parameters appear as `%1` or `%p1`, and `%%` gives a
unique prefix for repeatable labels such as `%%done:`. Inactive conditional
branches are still checked for balanced directives.

The standard library is opt-in. `stdlib/arith.asm` defines `INC`, `DEC`, and
`NEG`; `stdlib/locals.asm` defines `GET` and `SET`; `stdlib/console.asm` defines
the port macros; and `stdlib/all.asm` includes every library file. Each file is
guarded with `IFNDEF`, so including it twice is harmless, and a program may
override a macro with its own definition.

`AsmProgram.lines` maps each payload byte to its source line, using 0 for
generated bytes and the call site for macro output. `asm_line_of()` takes an
absolute RAM address, which is what the CLI's `-t` trace prints. Parse errors
carry a line number and, when available, an included file path.

## 8. ROMs and tools

`asm_make_rom()` writes the 16-byte `VMIM` header described in the
[Machine Contract](Machine-Contract.md), followed by the payload.
`asm_write_rom()` saves those bytes to a file. The loader rejects bad magic,
wrong versions, nonzero flags or reserved bytes, bad payload lengths, and an
entry point outside the payload.

```sh
./build/0xvm examples/counter.asm     # assemble, wrap, load, run
./build/0xasm examples/counter.asm    # write counter.rom
./build/0xvm counter.rom              # load and run the ROM
./build/0xdis counter.rom             # decode the payload
./build/0xrom counter.rom             # inspect the header
```

| Tool | Job |
| --- | --- |
| `0xasm` | Assemble source to a ROM; `-I` adds include directories |
| `0xvm` | Run source or a ROM; with no `-f`, boot the built-in ROM |
| `0xdis` | Decode source or a ROM payload |
| `0xrom` | Print and validate a ROM header |
| `0xdb` | Debug with breakpoints, stepping, stack/frame/heap views, and source lines |

`0xdis` starts at the entry point, follows the entry `JMP` past static data,
and decodes linearly to the end of the payload. Reserved bytes print as
`RESERVED (0xNN)`, and immediates that cross the payload end are reported as
decode errors. `0xdb` can also read a Lua line-map sidecar so generated assembly
can be stepped by Lua source line.

## 9. Building and testing

```sh
make all                 # build libraries, tools, hosts, docs, tests, and ROMs
make test                # unit tests, conformance, debugger/Lua checks, and host smoke checks
make shared              # build only the shared library
make type=RELEASE test   # optimized build without sanitizers
```

The Makefile discovers every `tests/*.c` file and links it with `apps/test`
into `build/0xtest`. Debug builds enable AddressSanitizer and
UndefinedBehaviorSanitizer.

- `0xtest` covers VM arithmetic, jumps, stack shuffling, RAM widths, heap
  reuse, calls and locals, floats, devices, assembling, ROM loading,
  disassembly, and atomic errors.
- `tests/conformance.asm` is an executable v2 image. It checks the exact
  transcript in `tests/conformance.expected` with input `B-7\nhey\n` and ends
  through a device halt. `make conformance-check` runs it in the CLI;
  `make sdl-check` runs it with dummy video.
- Scripted checks cover `0xdb`, Lua golden programs, the boot ROM, Snake,
  typography, and the browser host when Emscripten is available.

For a quick start:

```sh
./build/0xvm examples/counter.asm
```

This prints the loop's `0..5` and the final `60`. `gcd.asm` prints `21`;
`features.asm` combines data labels, constants, locals, floats, and Console
I/O; `statistics.asm` reads values from stdin and prints statistics.

## 10. Current limitations

- Floats have no runtime type tag. Mixing integer and float operations on the
  same cell is the program's responsibility.
- System and Console are always supplied. Screen, Controller, and timer need a
  host that provides them, and port `0x41` is a host extension.
- There is no interrupt or event-vector mechanism; those ports remain
  reserved.
- The image region has no relocation or protection beyond the loader's
  payload-length check.
- `INCLUDE` reads local files. ROMs are self-contained and do not carry the
  source they were built from.
