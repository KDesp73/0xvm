# Hosts

Executable front ends live here. They link against the same `lib0xvm` core and
the shared tools/Console helpers in `apps/common/`; none of them add code to the
VM core or change the v2 ABI.

| Directory | Binary/assets | Devices |
| --- | --- | --- |
| `cli/` | `build/0xvm` | System, Console over terminal stdin/stdout |
| `sdl3/` | `build/0xvm-sdl` | System, Console, Screen, Controller, timer |
| `wasm/` | `build/0xvm-wasm.js`, `build/0xvm-wasm.wasm`, `build/0xvm-wasm.html` | System, Console, Screen, Controller, timer in a browser |

Build and run:

```sh
make                         # help
make all                     # build every available host
make sdl                     # build only the SDL3 host
make wasm                    # build only the browser host

./build/0xvm -f examples/gcd.asm
./build/0xvm-sdl -f examples/snake.asm
./build/0xvm-sdl -f examples/typography.asm

make wasm
python3 -m http.server 8000 --directory build
# open http://localhost:8000/ for the showcase with the embedded host
# or http://localhost:8000/0xvm-wasm.html for the bare host
```

`make wasm` also generates `build/index.html` from `site/index.html`,
`build/0xvm-embed.html` from `site/host.html`, and copies the boot screen image
into `build/`. The showcase embeds the trimmed host view: screen, run controls,
ROM buttons, and console, without the bare page's header or centered container.
Its ROM buttons load the examples built by the same target.

All three hosts boot the built-in `boot.rom` when no `-f` file is given. The
browser page embeds that ROM in the WASM module, so startup needs no separate
fetch; the native CLI and SDL hosts load the same baked bytes. A local ROM file
can still be selected in the page or passed with `-f`. The page's Console is a
text panel; Screen and Controller map to a canvas and keyboard events. Both
graphical hosts present a frame only on `VM_SCREEN_DRAW`; `CLEAR` and `PIXEL`
update an offscreen framebuffer.

`build/boot_rom.h` is generated from `build/boot.rom` by
`scripts/embed_rom.py`. Since `boot.rom` is assembled from `examples/boot.asm`,
the typography sources, and the standard library, changing any of those inputs
regenerates the header and rebuilds every host.
