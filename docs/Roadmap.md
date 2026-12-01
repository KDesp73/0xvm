# 0xvm roadmap

This roadmap tracks the work after the v2 VM core and assembler were complete.
Each milestone is validated with `make test`, which builds the core C tests,
runs the CLI conformance transcript, checks `0xdb`, and — when their optional
toolchains are present — checks the SDL and WASM hosts too.

## Done

1. **Opcode and assembler cleanup — [done].**
   - ABI v2 is frozen: 64-bit cells, 64 KiB byte-addressed RAM, 16-bit addresses,
     byte-encoded instructions, VMIM v2 ROMs, and a device page for all I/O.
   - `0xasm` supports the complete opcode set, expressions, conditionals,
     macros, and `INCLUDE`.
   - All readable pseudo-ops are opt-in macros from `stdlib/`. They are not VM
     opcodes and are not loaded implicitly.
   - `make test` runs the C unit tests and the golden CLI transcript.

2. **Finish the debugger — [done].**
   - `0xdb` provides `step`, `next`, `finish`, `until`, `continue`, breakpoints,
     stack/RAM/frame dumps, source listing, and scripted sessions.
   - Assembler symbols and source paths are exposed as source-level metadata;
     the ROM format is unchanged.
   - `apps/db/` is split into focused modules behind a shared `db.h`.
   - Optional follow-up: System inspection ports for `sp`, `fp`, tick count,
     and top-of-stack for guests that want to inspect themselves.

3. **Prove the host split with a second host — [done].**
   - Shared host layer and headless dispatch tests.
   - SDL3 host (`0xvm-sdl`) exposes Screen, Controller, and timer ports. It is
     detected via `pkg-config sdl3` and never becomes a core dependency.
   - Console text remains on terminal stdin/stdout in both hosts.
   - `examples/paint.asm` is an interactive demo of the SDL ports.

## Next

The toolchain, software layer, flagship SDL app, and browser host are complete.
The next milestone is a Lua-subset compiler targeting the stdlib runtime.

1. **Grow the software layer — [done].**
   - Turned `stdlib/` into a tested runtime, still entirely opt-in source macros.
     Every addition has a golden test under `tests/`.
     - Strings: length, compare, concat, substring, find, and copy, all based on
       the `(addr, len)` convention used by `PRINT_STR` / `READ_STR`. Numeric
       formatting stays in the host Console ports.
     - Collections: a dynamic array and a key/value table over an arena rather
       than one allocation per entry.
     - Allocator policy: arena/bump wrapper, explicit-free helper, and a
       documented refcount pattern.
     - Utilities: a deterministic RNG, min/max/clamp, and bit helpers.
   - Kept the debugger and conformance suite aligned with each addition.

2. **Flagship Snake app — [done].**
   - Add one app that exercises the whole stack at once. Snake on `0xvm-sdl`
     uses Screen, Controller, and timer ports, heap for the body, strings for
     the score, and RNG for food.
   - Keep console text I/O on terminal stdin/stdout; the SDL host exposes only
     Screen, Controller, and timer devices.

3. **Browser / WASM host — [done].**
   - Added a browser host behind the same `VmDevice` callback split so programs
     can be loaded from a file.
   - The canvas page boots a baked-in `boot.rom` (no separate fetch), keeps
     Run/Pause, Restart, load-file, screen-size presets, and console controls,
     and maps keyboard input to the portable Controller codes; the Node smoke
     check runs Snake headlessly.
   - Added a generated single-page showcase (`site/index.html` → `build/index.html`)
     with a trimmed embedded host view (`site/host.html` → `build/0xvm-embed.html`)
     that carries the screen, controls, ROM buttons, and console.
   - Kept the core, CLI tools, and native test suite free of host GUI dependencies.

4. **Lua-subset compiler — [next].**
   - Compile numbers, strings, tables, `if`/`while`/`for`, and plain functions
     to `0xasm` text.
   - Target the `stdlib/` runtime routines instead of emitting raw heap and
     memory manipulation.
   - Emit line/symbol metadata so `0xdb` steps through the source language.

5. **Richer debugger — [later].**
   - Watch/list expressions and conditional breakpoints once source-level
     variable metadata exists.
   - Consider typed source metadata for locals.
   - Consider a lightweight package/import convention on top of `INCLUDE`.

## Non-goals for the near term

- No new opcodes; ABI v2 is frozen and the current instruction set is sufficient.
- No vector/SIMD opcodes; scalar untyped cells remain the model.
- No host filesystem device; file access is via host-specific ports or offline
  tooling.
- No ABI change to ROMs for debugger metadata.
- No mandatory dependency added to `lib0xvm`, `0xvm`, or the assembler.
