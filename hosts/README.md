# Hosts

> Executable front ends for 0xvm.

Hosts run the same VM core and ROM format, but offer different ways to interact
with a program. They all share the core library and Console behavior. None add
VM opcodes or change the v2 ABI.

## 1. Available hosts

| Directory | Binary or assets | Devices |
| --- | --- | --- |
| `cli/` | `build/0xvm` | System and Console over terminal stdin/stdout |
| `sdl3/` | `build/0xvm-sdl` | System, Console, Screen, Controller, timer |
| `wasm/` | `build/0xvm-wasm.js`, `build/0xvm-wasm.wasm`, `build/0xvm-wasm.html` | System, Console, Screen, Controller, timer in the browser |

Both native hosts link `lib0xvm` directly. Applications that want a window,
console, or browser canvas of their own can do the same; see
[Embedding 0xvm](../docs/Embedding.md) and the language bindings under
[`bindings/`](../bindings/README.md).

## 2. Build and run

```sh
make                         # list targets
make all                     # build every available host
make sdl                     # build only the SDL3 host
make wasm                    # build only the browser host

./build/0xvm examples/gcd.asm
./build/0xvm-sdl first-party/snake.asm
./build/0xvm-sdl first-party/typography.asm

make wasm
python3 -m http.server 8000 --directory build
# open http://localhost:8000/ for the showcase with the embedded host
# or http://localhost:8000/0xvm-wasm.html for the bare host
```

`make wasm` also builds `build/index.html` from `site/index.html`,
`build/0xvm-embed.html` from `site/host.html`, and copies the boot screen image
into `build/`. The showcase uses a trimmed host view with the screen, run
controls, ROM buttons, and console. Its ROM buttons load the examples built by
the same target.

## 3. Behavior notes

- All three hosts boot the built-in `boot.rom` when no `-f` file is given.
- The browser host embeds `boot.rom` in the WASM module, so startup needs no
  separate fetch. Native hosts load the same baked bytes.
- Native hosts take a ROM with `-f`. The browser page also lets you pick a local
  ROM file.
- The browser maps Screen to a canvas and Controller to keyboard and pointer
  events. Pointer coordinates are reported in framebuffer pixels. SDL3
  and browser hosts present an initial blank frame at startup; after that, they
  present only when a program writes `VM_SCREEN_DRAW`. `CLEAR` and `PIXEL`
  update an offscreen framebuffer.

`build/boot_rom.h` is generated from `build/boot.rom` by
`scripts/embed_rom.py`. Since `boot.rom` is assembled from `first-party/boot.asm`,
the typography sources, and the standard library, changing any of those inputs
regenerates the header and rebuilds every host.

## 4. Exporting a ROM

`0xexport` packages a `.rom` for embedding or for direct sharing. It follows the
same CLI convention as the other `0x*` tools:

```sh
./build/0xexport build/snake.rom -o build/snake.h
./build/0xexport build/snake.rom -o build/snake.c
make wasm
./build/0xexport build/snake.rom -o snake.html
```

The output extension chooses `.html`/`.htm` for a single-file browser host,
`.h`/`.hh`/`.hpp`/`.hxx` for a C array header, and `.c` for a generated native
launcher. Pass `--target=header|html|launcher` to override the inference. HTML
export embeds the JS runtime, WASM module, and ROM, so it needs `make wasm` (or
`--wasm-dir`) at export time but no other files at runtime.

The generated launcher is a source host, not a prebuilt binary. Build it against
`build/bindings/lib0xvm.a`; it provides System and Console devices and reads
input from stdin. See [Embedding 0xvm](../docs/Embedding.md) for headers, build
commands, and optional flags.
