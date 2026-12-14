# 0xvm roadmap

This roadmap tracks the main milestones after the v2 VM core and assembler were
finished.

Milestones are checked with `make test` and the checks listed in the README,
such as `make conformance-check`, `make sdl-check`, `make wasm-check`, and
`make lua-check`.

## Done

1. **Opcode and assembler cleanup — [done].**
   - ABI v2 is frozen: 64-bit cells, 64 KiB byte-addressed RAM, 16-bit
     addresses, byte-encoded instructions, VMIM v2 ROMs, and a device page for
     all I/O.
   - `0xasm` supports the complete opcode set, expressions, conditionals,
     macros, and `INCLUDE`.
   - Readable pseudo-ops are opt-in macros from `stdlib/`. They are not VM
     opcodes and are not loaded implicitly.
   - `make test` runs the C unit tests and the golden CLI transcript.

2. **Finish the debugger — [done].**
   - `0xdb` provides `step`, `next`, `finish`, `until`, `continue`, breakpoints,
     stack/RAM/frame dumps, source listing, and scripted sessions.
   - Assembler symbols and source paths are exposed as source-level metadata;
     the ROM format is unchanged.
   - `apps/db/` is split into focused modules behind a shared `db.h`.
   - A possible follow-up is System inspection ports for `sp`, `fp`, tick count,
     and the top of the stack.

3. **Prove the host split with a second host — [done].**
   - Added a shared host layer and headless dispatch tests.
   - The SDL3 host (`0xvm-sdl`) exposes Screen, Controller, and timer ports. It
     is detected with `pkg-config sdl3` and never becomes a core dependency.
   - Console text stays on terminal stdin/stdout in both hosts.
   - `first-party/paint.asm` is an interactive demo of the SDL ports.

4. **Grow the software layer — [done].**
   - Turned `stdlib/` into a tested runtime of opt-in source macros. Every
     addition has a golden test under `tests/`.
     - Strings: length, compare, concat, substring, find, and copy, based on the
       `(addr, len)` convention used by `PRINT_STR` / `READ_STR`. Numeric
       formatting stays in the host Console ports.
     - Collections: a dynamic array and a key/value table over an arena rather
       than one allocation per entry.
     - Allocation: arena and bump wrappers, an explicit-free helper, and a
       documented refcount pattern.
     - Utilities: a deterministic RNG, min/max/clamp, and bit helpers.
   - Kept the debugger and conformance suite aligned with each addition.

5. **Flagship Snake app — [done].**
   - Added a Snake app that exercises the whole stack at once. On `0xvm-sdl`,
     it uses Screen, Controller, and timer ports, heap for the body, strings
     for the score, and RNG for food.
   - Console text I/O stays on terminal stdin/stdout; the SDL host exposes only
     Screen, Controller, and timer devices.

6. **Browser / WASM host — [done].**
   - Added a browser host behind the same `VmDevice` callback split so programs
     can be loaded from a file.
   - The canvas page boots a baked-in `boot.rom`, keeps Run/Pause, Restart,
     load-file, screen-size presets, and console controls, and maps keyboard
     input to portable Controller codes. The Node smoke check runs Snake
     headlessly.
   - Added a generated single-page showcase (`site/index.html` →
     `build/index.html`) with a trimmed embedded host view (`site/host.html` →
     `build/0xvm-embed.html`).
   - Kept the core, CLI tools, and native tests free of host GUI dependencies.

7. **Lua-subset compiler — [done].**
   - Implemented `0xluac`, a Lua-subset compiler that emits `0xasm` text.
   - Supports numbers, strings, data tables, control flow, functions, imports,
     and device/runtime intrinsics for graphical programs.
   - Uses `stdlib/` runtime routines where appropriate instead of hand-emitting
     low-level memory logic.
   - Emits source-line metadata so `0xdb` can step through Lua source.

8. **CI and nightly benchmarks — [done].**
   - `.github/workflows/ci.yml` builds and tests on Linux, macOS, and Windows
     (MSYS2), with debug and release profiles, gcov/lcov coverage, and the
     default ASan/UBSan debug build.
   - `make fuzz` drives a libFuzzer harness over assembly source, VMIM ROMs,
     and raw images; CI runs it for a bounded pass and uploads crash artifacts.
   - `.github/workflows/nightly.yml` runs the benchmark suite daily, compares
     against the committed baseline, and uploads the results.

9. **Project manifest — [done].**
    - `0xvm.toml` records project identity, buildable ROM targets, task
      shortcuts, and watch paths.
    - `scripts/0xbuild` validates the manifest, builds ROM targets with the
      existing tools, runs tasks, and provides polling watch mode.
    - `make manifest-check`, `make manifest-list`, and `make watch` expose the
      manifest through the existing Make interface; CI validates the manifest
      on every build matrix job.

## Later

1. **Richer debugger — [later].**
   - Add watch/list expressions and conditional breakpoints once source-level
     variable metadata exists.
   - Consider typed source metadata for locals.
   - Consider a lightweight package/import convention on top of `INCLUDE`.

## Non-goals for the near term

- No new opcodes. ABI v2 is frozen and the current instruction set is
  sufficient.
- No vector or SIMD opcodes. Scalar untyped cells remain the model.
- No host filesystem device. File access is through host-specific ports or
  offline tooling.
- No ABI change to ROMs for debugger metadata.
- No mandatory dependency added to `lib0xvm`, `0xvm`, or the assembler.
