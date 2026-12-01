# 0xvm

> A small, standalone C stack VM.

![logo](./assets/boot.rom.png)

## Build

```sh
make help          # list available targets
make all           # build everything available on this machine
```

Optional SDL3 and browser hosts are built when their toolchains are installed.

## Run

```sh
./build/0xvm -f examples/counter.asm
./build/0xvm -t -f examples/gcd.asm
./build/0xvm              # built-in boot ROM when no file is given
```

Assemble and inspect a ROM:

```sh
./build/0xasm -f examples/counter.asm -o build/counter.rom
./build/0xrom -f build/counter.rom
./build/0xdis -f build/counter.rom
```

Run a graphical example:

```sh
make sdl
./build/0xvm-sdl          # built-in boot ROM when no file is given
./build/0xvm-sdl -f examples/snake.asm
./build/0xvm-sdl -f examples/paint.asm
./build/0xvm-sdl -f examples/typography.asm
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
./build/0xdb -f examples/gcd.asm
```

Type `help` inside the debugger for commands.

## Lua compiler

```sh
make lua-check
python3 -m luac compile examples/typography.lua -o build/lua-typography.asm -m build/lua-typography.lumap
./build/0xasm -f build/lua-typography.asm -o build/lua-typography.rom
./build/0xvm-sdl -f build/lua-typography.rom
```

## Checks

```sh
make test
make conformance-check
make sdl-check
make wasm-check
make boot-check
make lua-check
```

## Benchmarks

```sh
make bench
make bench-compare
```

## More information

- [Host notes](hosts/README.md)
- [Design language](docs/Design-Language.md)
- [Assembly language](docs/Assembly-Language.md)
- [Lua subset](docs/Lua-Subset.md)
- [Machine contract](docs/Machine-Contract.md)
- [VM implementation](docs/VM-Implementation.md)
- [Compiler design](docs/Compiler-Design.md)
- [Roadmap](docs/Roadmap.md)
