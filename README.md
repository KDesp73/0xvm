# 0xvm

0xvm is a small stack-based virtual machine written in C. It has its own
assembly language, tools, and optional graphical hosts. You can write a program,
assemble it into a ROM, and run it in a terminal, a window, or a browser.

![logo](./assets/boot.rom.png)

## Build

```sh
make help          # list available targets
make all           # build everything available on this machine
```

Optional SDL3 and browser hosts are built when their toolchains are installed.

## Project manifest

`0xvm.toml` declares project metadata, ROM targets, task shortcuts, and watch
paths. `0xbuild` validates it and drives Make; it needs Python 3.11+.

```sh
make manifest-check                    # validate the manifest and tool tests
./scripts/0xbuild list                 # list tasks and ROM targets
./scripts/0xbuild build boot snake     # assemble ROMs from the manifest
./scripts/0xbuild watch test           # rerun tests when watched files change
make watch WATCH_TARGET=rom:snake      # watch one ROM target
```

See [Project manifest](docs/Project-Manifest.md) for the schema and commands.

## Run

```sh
./build/0xvm examples/counter.asm
./build/0xvm -t examples/gcd.asm
./build/0xvm              # built-in boot ROM when no file is given
```

Assemble and inspect a ROM:

```sh
./build/0xasm examples/counter.asm -o build/counter.rom
./build/0xrom build/counter.rom
./build/0xdis build/counter.rom
```

Export a ROM for embedding or sharing:

```sh
./build/0xexport build/counter.rom -o build/counter.h  # C byte array
./build/0xexport build/counter.rom -o build/counter.c  # generated C launcher
./build/0xexport build/counter.rom -o build/counter.html # single-file browser host
```

`0xexport` infers the target from `-o`: `.h`/`.hh`/`.hpp`/`.hxx` for a header,
`.c` for a launcher, and `.html`/`.htm` for a single-file page. Pass
`--target=header|html|launcher` to override it. HTML export requires
`make wasm` first.

Run a graphical example:

```sh
make sdl
./build/0xvm-sdl          # built-in boot ROM when no file is given
./build/0xvm-sdl first-party/snake.asm
./build/0xvm-sdl first-party/paint.asm
./build/0xvm-sdl first-party/typography.asm
```

## Browser

```sh
make wasm
python3 -m http.server 8000 --directory build
```

Open <http://localhost:8000/> for the single-page showcase, or
<http://localhost:8000/0xvm-wasm.html> for the bare host. The showcase embeds a
trimmed host view with the screen, Run/Pause, Restart, load file, ROM buttons,
screen-size presets, and console panel; it boots `boot.rom` by default. Arrow
keys, space, enter, and escape control programs.

## Debug

```sh
./build/0xdb examples/gcd.asm
```

Type `help` inside the debugger for commands.

## Lua compiler

```sh
make lua-check
0xluac first-party/raycaster.lua -o build/lua-raycaster.asm -m build/lua-raycaster.lumap
./build/0xasm build/lua-raycaster.asm -o build/lua-raycaster.rom
./build/0xvm-sdl build/lua-raycaster.rom
```

## Checks

```sh
make test
make conformance-check
make export-check
make sdl-check
make wasm-check
make boot-check
make lua-check
make bindings-check
make fuzz                        # libFuzzer pass over the assembler, ROM loader, and VM
make fuzz FUZZ_STANDALONE=1      # deterministic fallback without libFuzzer
```

## Benchmarks

```sh
make bench
make bench-compare
```

## Documentation

- [Assembly language](docs/Assembly-Language.md) - write programs for 0xvm
- [Lua subset](docs/Lua-Subset.md) - compile a small Lua-like language to
  assembly
- [Machine contract](docs/Machine-Contract.md) - the VM ABI and ROM format
- [VM implementation](docs/VM-Implementation.md) - how the core works internally
- [Embedding API](docs/Embedding.md) - run ROMs inside apps with C, Python,
  Rust, or JavaScript
- [Hosts](hosts/README.md) - the CLI, SDL3, and browser hosts
- [Compiler design](docs/Compiler-Design.md) - how the Lua compiler is
  structured
- [Design language](docs/Design-Language.md) - visual style for hosts and ROMs
- [Project manifest](docs/Project-Manifest.md) - ROM targets, tasks, and watch paths
- [Roadmap](docs/Roadmap.md) - what's done and what's next
