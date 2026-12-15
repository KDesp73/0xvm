# Embedding 0xvm

> How to run ROMs inside your own application with `lib0xvm` and the Python,
> Rust, and JavaScript bindings.

The 0xvm core is a library. The CLI, the SDL3 window, the browser page, and the
debugger are all hosts that link the same frozen v2
[Machine Contract](Machine-Contract.md). You can build the same kind of host in
your own program: load a ROM, answer device ports, run bounded slices, and read
the framebuffer or console output.

- [1. Build the library](#1-build-the-library)
- [2. A minimal C host](#2-a-minimal-c-host)
- [3. Loading ROMs and images](#3-loading-roms-and-images)
- [4. Running in slices](#4-running-in-slices)
- [5. Device callbacks](#5-device-callbacks)
- [6. Memory, stack, and registers](#6-memory-stack-and-registers)
- [7. Framebuffer hosts](#7-framebuffer-hosts)
- [8. Errors and safety](#8-errors-and-safety)
- [9. Language bindings](#9-language-bindings)
- [10. Tests and packaging](#10-tests-and-packaging)
- [11. Exporting ROMs](#11-exporting-roms)

## 1. Build the library

```sh
make bindings
```

This produces an optimized, non-sanitized copy of the core:

| File | Use |
| --- | --- |
| `build/bindings/lib0xvm.a` | Static library for native hosts and C applications |
| `build/bindings/lib0xvm.so` | Shared library for `ctypes`, `dlopen`, and other FFI |

The regular `make libs` target builds `build/lib0xvm.a` and `build/lib0xvm.so`,
which is what the repository tools link. A debug build instruments those with
ASan/UBSan, and sanitizer-instrumented shared libraries cannot be loaded into a
normal Python or third-party process. Use `make bindings` (or
`make libs type=RELEASE`) for embedding.

On macOS the shared library is built with `-dynamiclib`, so
`ctypes.CDLL("build/bindings/lib0xvm.so")` works without renaming it to
`.dylib`.

The public header is [`include/vm.h`](../include/vm.h). It declares the complete
machine state, status codes, opcode numbers, port numbers, and the core
functions. Assembler and disassembler APIs live in `include/asm.h` and
`include/dis.h` if the embedding application also wants to build or inspect
programs at runtime.

The core has no global mutable state, no stdio calls, and no heap allocation.
Two `VmState` values can run independently in one process as long as their
device callbacks use different contexts.

## 2. A minimal C host

```c
#include <stdio.h>
#include <stdlib.h>

#include "vm.h"

typedef struct {
    long long timer_ms;
} App;

static VmStatus app_read(void *ctx, VmState *vm, uint8_t port, int64_t *out)
{
    App *app = ctx;
    (void)vm;

    switch (port) {
        case VM_SYS_VERSION: *out = VM_ROM_VERSION; return VM_OK;
        case VM_SYS_CAPS:    *out = VM_CAPS_CONSOLE; return VM_OK;
        case VM_CONSOLE_GETC: *out = 0; return VM_OK; /* EOF */
        case VM_TIMER_MS:    *out = app->timer_ms; return VM_OK;
        default:             return VM_ERR_IO;
    }
}

static VmStatus app_write(void *ctx, VmState *vm, uint8_t port, int64_t value)
{
    (void)ctx;
    (void)vm;

    switch (port) {
        case VM_CONSOLE_PUTC:
            putchar((int)(value & 0xFF));
            return VM_OK;
        case VM_SYS_DEBUG:
            return VM_OK;
        case VM_SYS_HALT:
            return VM_HALTED;
        default:
            return VM_ERR_IO;
    }
}

int main(int argc, char **argv)
{
    if (argc != 2) {
        fprintf(stderr, "usage: %s <rom>\n", argv[0]);
        return 2;
    }

    FILE *file = fopen(argv[1], "rb");
    if (!file) return 2;
    fseek(file, 0, SEEK_END);
    long size = ftell(file);
    rewind(file);
    if (size <= 0 || size > 64 * 1024) {
        fclose(file);
        return 2;
    }

    uint8_t *rom = malloc((size_t)size);
    if (!rom || fread(rom, 1, (size_t)size, file) != (size_t)size) {
        free(rom);
        fclose(file);
        return 2;
    }
    fclose(file);

    App app = {0};
    VmDevice device = { .ctx = &app, .read = app_read, .write = app_write };
    VmState vm;

    vm_init(&vm);
    vm_set_device(&vm, &device);

    VmStatus status = vm_load_rom(&vm, rom, (size_t)size);
    free(rom);
    if (status != VM_OK) {
        fprintf(stderr, "load failed: %s\n", vm_status_str(status));
        return 1;
    }

    status = vm_run(&vm, 0); /* 0 = no instruction budget */
    fprintf(stderr, "[%s] ticks=%llu ip=0x%04X\n",
            vm_status_str(status), (unsigned long long)vm.ticks, vm.ip);
    return status == VM_HALTED || status == VM_OK ? 0 : 1;
}
```

Compile it against the static library:

```sh
cc embed.c build/bindings/lib0xvm.a -lm -o embed
./embed build/conformance-v2.rom
```

`apps/common/host.c` contains the full System/Console implementation used by
the native hosts. Copy it, subclass it, or write only the ports your app needs.

## 3. Loading ROMs and images

There are two inputs:

| Function | Input |
| --- | --- |
| `vm_load_rom(vm, bytes, len)` | A complete `VMIM` ROM: 16-byte header plus payload |
| `vm_load_image(vm, payload, len, entry)` | A bare payload copied to `VM_IMAGE_START` |

`vm_load_rom` validates the magic, format version, reserved header bytes,
payload length, exact buffer length, and entry point. `vm_load_image` validates
the payload size and that `entry` lies inside the payload. Both return
`VM_ERR_BAD_IP` for malformed input.

Loading resets the whole machine:

- `ip` becomes the ROM entry point.
- `hp` becomes `VM_HEAP_START`.
- RAM, the operand stack, frames, and allocator metadata are cleared.
- The installed `VmDevice` callbacks are preserved.

It does **not** reset state owned by your host, such as queued console input,
pointer positions, or pending key presses. If a load should behave like a fresh
launch, clear that state yourself. The bundled hosts expose `reset_runtime()`
or equivalent helpers for this reason.

The boot ROM is built into the browser and native hosts, but there is no magic
"run the boot ROM" call in `lib0xvm`. An embedding application should ship or
fetch the `.rom` it wants to run, or read `build/boot.rom` from the repository.

## 4. Running in slices

```c
VmStatus vm_step(VmState *vm);
VmStatus vm_run(VmState *vm, uint64_t max_steps);
```

`vm_step` executes one instruction. `vm_run` executes until a non-`VM_OK`
status or until `max_steps` instructions have retired. Passing `0` means "no
budget"; the call runs until halt or error.

A nonzero budget that is exhausted returns `VM_OK`, not `VM_HALTED`. This is how
a host cooperates with an event loop:

```c
for (;;) {
    VmStatus status = vm_run(&vm, 250000);
    if (status != VM_OK) break;
    if (host_should_quit()) break;
    host_present_frame();
    host_pump_events();
}
```

`ticks` counts successfully executed instructions. It is useful for budgets,
debug overlays, and deterministic tests.

A device callback can return `VM_ERR_IO` to pause the VM when input is not ready.
The instruction is not retired and no machine state changes, so the host can
call `vm_run` again later with the same IP. The browser host uses this for
`GETC`/`GETS`/`GETI`, which is why its input queue must be filled after
`vmw_load` rather than before.

## 5. Device callbacks

A device is two function pointers plus a host context:

```c
typedef VmStatus (*VmDeviceRead)(void *ctx, VmState *vm,
                                 uint8_t port, int64_t *out);
typedef VmStatus (*VmDeviceWrite)(void *ctx, VmState *vm,
                                  uint8_t port, int64_t value);

typedef struct {
    void *ctx;
    VmDeviceRead read;
    VmDeviceWrite write;
} VmDevice;
```

Return `VM_OK` after writing `*out`, return `VM_HALTED` for a clean exit, or
return `VM_ERR_IO` to reject the access. The VM never calls a device on an
unassigned port unless the program executes `DEI`/`DEO` for it; unknown ports
are the host's responsibility.

The reference port map is in
[`Machine-Contract.md`](Machine-Contract.md) and
[`include/vm.h`](../include/vm.h):

| Range | Device | Required? |
| --- | --- | --- |
| `0x00`–`0x03` | System: version, debug flag, halt, capabilities | Yes |
| `0x10`–`0x1B` | Console: bytes, integers, floats, lines | Yes |
| `0x20`–`0x2C` | Screen: size, colour, pixel, draw, clear, fill, blitter, palette | Optional |
| `0x30`–`0x34` | Controller: keys, quit, pointer | Optional |
| `0x40` | Timer: milliseconds since host start | Optional |

Advertise only the devices you implement through `VM_SYS_CAPS`. Well-behaved
ROMs check the bitmask before using optional ports.

The native and browser hosts also recognize `0x41` as a host extension that asks
the host to yield until the next frame. It is intentionally outside the frozen
machine contract and is not required for an embedder.

A callback must not throw, longjmp, or call back into the same VM. In C it must
return normally. In the Python and Rust bindings, exceptions and panics must be
caught at the FFI boundary and translated to `VM_ERR_IO`; the bundled bindings
do this for you.

## 6. Memory, stack, and registers

`VmState` is public. Read it directly when you need to inspect or patch a
running machine:

| Field | Meaning |
| --- | --- |
| `ip` | Byte address of the next instruction |
| `sp` | Live cells on the operand stack |
| `fp`, `fsp` | Current frame base and live call-frame count |
| `hp` | Heap bump pointer, starts at `0x4000` |
| `ticks` | Retired instructions |
| `stack[256]` | Operand stack, index `0..sp-1` is live |
| `mem[65536]` | Addressable RAM |
| `frames[64]` | Return address and previous frame pointer |
| `blocks[64]` | Allocator metadata |
| `dev` | Installed callbacks |

Rules of thumb:

- Treat `mem` as byte-addressed RAM and check `addr + len <= VM_RAM_SIZE`.
- A program's image occupies `0x0100..0x3EFF`; the heap starts at `0x4000`.
- The operand stack is **not** part of `mem`. It is separate storage.
- Don't rewrite `ip`, `sp`, or `fp` unless you are implementing a debugger or a
  save-state loader. Malformed values produce `VM_ERR_BAD_IP`,
  `VM_ERR_BAD_FRAME`, or bad local errors at the next step.
- Loading a ROM copies the payload into RAM but does not copy the 16-byte
  header.

The Python, Rust, and JavaScript bindings expose read/write helpers and direct
register getters. Use them instead of hand-decoding memory when possible.

## 7. Framebuffer hosts

The Screen device owns a colour, a palette, and an RGBA or RGB framebuffer.
The machine does not own the framebuffer; your host does. A typical host:

1. Allocates an RGBA or RGB buffer of `width * height` and a 256-entry palette.
2. Implements `SCREEN_WIDTH` and `SCREEN_HEIGHT` reads.
3. On `SCREEN_COLOR`, record the current RGB triple.
4. On `SCREEN_PIXEL`, decode `x = value >> 16` and `y = value & 0xFFFF`,
   bounds-check, and write the pixel.
5. On `SCREEN_CLEAR` or `SCREEN_FILL`, fill the whole buffer or packed
   `x/y/w/h` rectangle with the current colour.
6. On `SCREEN_SRC` and `SCREEN_STRIDE`, record the source address and row
   stride. On `SCREEN_BLIT`, copy palette indices from RAM; `0xFF` is
   transparent.
7. On `SCREEN_TILE` or `SCREEN_SPRITE`, decode one 8-byte 1-bit or 16-byte
   2-bit tile from RAM. Palette index `0` is transparent for sprites.
8. On `SCREEN_PALETTE`, set the entry selected by `value >> 24`.
9. Track the union of changed pixels and present that dirty rectangle on
   `SCREEN_DRAW`.

If the pixel is out of bounds, return `VM_ERR_IO`; do not silently clamp unless
your host documents that behavior. Rectangle fills and blits clip to the
framebuffer. The bundled Python, Rust, JavaScript, SDL3, and browser hosts share
these semantics.

Each `SCREEN_DRAW` is a natural frame boundary. For a graphical app, run a budget
of instructions per animation frame and present only when `DRAW` fired. The
browser host also yields on the `0x41` extension so a ROM can ask to sleep until
the next frame.

The Python `Framebuffer` can save PNG or PPM using only the standard library.
The Rust `Framebuffer` writes PPM. The JavaScript `Screen` can produce
`ImageData` or draw straight into a canvas context.

## 8. Errors and safety

`VmStatus` values are stable and language-agnostic:

| Value | Name | Meaning |
| --- | --- | --- |
| `0` | `VM_OK` | Running normally, or a budget was exhausted |
| `1` | `VM_HALTED` | Clean halt via `VM_SYS_HALT` |
| `2` | `VM_ERR_BAD_IP` | Entry or next IP outside the image |
| `3` | `VM_ERR_BAD_OP` | Unknown opcode |
| `4` | `VM_ERR_STACK_OVERFLOW` | Operand stack is full |
| `5` | `VM_ERR_STACK_UNDERFLOW` | Pop on an empty operand stack |
| `6` | `VM_ERR_HEAP_OVERFLOW` | Allocator ran out of metadata or RAM |
| `7` | `VM_ERR_BAD_ADDR` | RAM access outside `0x0000..0xFFFF` |
| `8` | `VM_ERR_DIV_ZERO` | Integer or float division by zero |
| `9` | `VM_ERR_IO` | Device rejected the access or input is not ready |
| `10` | `VM_ERR_BAD_FRAME` | Return with no call frame |
| `11` | `VM_ERR_BAD_LOCAL` | Local index outside the current frame |

Use `vm_status_str(status)` for display and `vm_opcode_name(op)` for debugging.
The bindings mirror these names as enums, constants, or string helpers.

`VM_ERR_IO` is the only status a host should use for "try again later". The VM
rolls back the failing instruction and leaves RAM, stacks, and registers
unchanged. Every other error is terminal for that run unless the host explicitly
repairs state.

The core never allocates. A malformed ROM cannot make the library allocate
unbounded memory. It can still run forever if the ROM loops and the host passes
`max_steps = 0`, so untrusted ROMs should always be given a budget or a
watchdog.

## 9. Language bindings

The bindings live under [`bindings/`](../bindings/README.md). Each one includes a
default host, console capture, framebuffer access, input queues, and examples.

### Python

```python
from zeroxvm import Vm

with Vm() as vm:
    vm.load_rom("build/snake.rom")
    vm.host.controller.push_key(5)
    status = vm.run(2_000_000)
    print(vm.host.console.text)
```

The Python package is a `ctypes` wrapper that searches `build/bindings/` and
`build/` for the shared library. Build an embedding library first, then install
the package in editable mode:

```sh
make bindings
python3 -m pip install -e bindings/python
python3 bindings/python/examples/run_rom.py build/conformance-v2.rom \
    --input $'B-7\nhey\n'
```

See [`bindings/python/README.md`](../bindings/python/README.md).

### Rust

```rust
use zeroxvm::{Host, Vm};

let mut vm = Vm::with_host(Host::default());
vm.load_rom(&std::fs::read("build/snake.rom")?)?;
let status = vm.run(2_000_000);
print!("{}", vm.host().console_text());
```

The crate compiles `src/vm.c` in its build script, so it is self-contained. Set
`LIB0XVM_DIR` to link a prebuilt `lib0xvm.a` instead.

```sh
cargo run --manifest-path bindings/rust/Cargo.toml --example run_rom -- \
    build/conformance-v2.rom --input $'B-7\nhey\n'
```

See [`bindings/rust/README.md`](../bindings/rust/README.md).

### JavaScript

```js
import { readFile } from 'node:fs/promises';
import { createVm } from './bindings/js/0xvm.mjs';

const vm = await createVm();
vm.load(await readFile('build/conformance-v2.rom'));
const status = vm.run();
process.stdout.write(vm.console.text);
```

The JavaScript binding wraps the Emscripten host built by `make wasm`. It works
in Node and browsers, has no npm dependencies, and can render straight to a
canvas.

```sh
make wasm
node bindings/js/examples/run-rom.mjs build/conformance-v2.rom \
    --input $'B-7\nhey\n'
```

See [`bindings/js/README.md`](../bindings/js/README.md) and
[`bindings/js/examples/browser.html`](../bindings/js/examples/browser.html) for
a complete keyboard, pointer, console, and file-loader page.

Each binding maps to the same concepts:

| C | Python | Rust | JavaScript |
| --- | --- | --- | --- |
| `vm_init` | `Vm()` | `Vm::new()` | `createVm()` |
| `vm_load_rom` | `vm.load_rom()` | `vm.load_rom()` | `vm.load()` |
| `vm_load_image` | `vm.load_image()` | `vm.load_image()` | not exposed |
| `vm_step` | `vm.step()` | `vm.step()` | `vm.step()` |
| `vm_run` | `vm.run()` | `vm.run()` | `vm.run()` |
| `vm->ticks` | `vm.ticks` | `vm.ticks()` | `vm.ticks` |
| `vm->mem` | `vm.read_memory()` | `vm.read_memory()` | `vm.readMemory()` |

## 10. Tests and packaging

From a source checkout:

```sh
make bindings-check
```

The aggregate target runs whichever bindings are available on the machine. Use
the individual targets when iterating:

```sh
make python-binding-check
make rust-binding-check
make js-binding-check
```

Each check builds or links the same core, loads a tiny hand-built ROM, runs it,
and asserts console output, ticks, screen pixels, and memory access. The Python
check also boots `build/boot.rom` when it exists.

For distribution:

- Ship `lib0xvm` and `include/vm.h` for C hosts.
- Ship the Python package and document `LIB0XVM_PATH` for non-standard library
  locations.
- Ship the Rust crate with its build script, or point `LIB0XVM_DIR` at a
  prebuilt library.
- Ship `0xvm-wasm.js` and `0xvm-wasm.wasm` with the JavaScript module.
- Keep the ROM format `VM_ROM_VERSION = 2` and the port map frozen. New host
  extensions belong on new ports, not in the core contract.

The v2 contract is intentionally small so an embedding API does not need to
track compiler or assembler internals. If you only need to run ROMs, link the
core, implement the ports you support, and call `vm_run` in slices.

## 11. Exporting ROMs

`0xexport` turns a validated VMIM ROM into three ready-to-use outputs. Like the
other `0x*` tools, it takes an input ROM and a single `-o` output path:

```sh
./build/0xexport build/conformance-v2.rom -o build/conformance.h
./build/0xexport build/conformance-v2.rom -o build/conformance.c
make wasm
./build/0xexport build/conformance-v2.rom -o build/conformance.html
```

There are no subcommands. `--target` (or `-t`) selects the mode explicitly:

| Target | Output | Result |
| --- | --- | --- |
| `header` | `.h`, `.hh`, `.hpp`, `.hxx` | `static const unsigned char` array plus a `_LEN` macro |
| `launcher` | `.c` | Complete native C host with the ROM embedded and System/Console devices |
| `html` | `.html`, `.htm` | Single HTML file with the ROM, JS runtime, and WASM module embedded |

When `--target` is omitted, the target is inferred from the output extension as
shown above. An unrecognized extension is an error; pass `--target` explicitly
for output files with other names. An explicit `--target` always wins over the
extension.

The generated header's symbol comes from the output stem, sanitized into a C
identifier. For `build/conformance.h` that is `CONFORMANCE` and
`CONFORMANCE_LEN`. Use `--name` to choose a different identifier or page title.
Include the header in one translation unit, then pass the array to `vm_load_rom`:

```c
#include "conformance.h"

VmStatus status = vm_load_rom(&vm, CONFORMANCE, CONFORMANCE_LEN);
```

The launcher is source, not a binary. Build it from the repository root against
the embedding library:

```sh
cc conformance.c build/bindings/lib0xvm.a -Iinclude -lm -o conformance
./conformance
```

It implements the System and Console ports needed by conformance ROMs, streams
output to stdout, and reads input from stdin. Screen, controller, and timer
ports are not included; start from `apps/common/host.c` when a ROM needs them.

The HTML target embeds the ROM, `0xvm-wasm.js`, and `0xvm-wasm.wasm` as base64
data and instantiates WASM from memory, so the page needs no sibling files at
runtime. It still needs those assets at export time: run `make wasm` first, or
pass `--wasm-dir DIR` if they live elsewhere. `--width` and `--height` set the
initial framebuffer size; the default is 320 × 240.

Check all three modes with `make export-check`. HTML validation is skipped when
Emscripten is unavailable.
