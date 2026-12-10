# Compiler Design

> How `0xluac` turns a small Lua subset into 0xasm source.

`0xluac` compiles a small Lua-like language to
[0xasm](Assembly-Language.md). It writes assembly text, not a VMIM ROM. The
normal pipeline is:

```text
.lua -> 0xluac -> .asm -> 0xasm -> .rom
```

Keeping assembly as the output makes generated programs easy to inspect. It
also lets `0xasm` provide labels, source locations, and the final ROM layout.

For the user-facing language rules, see the
[Lua Subset](Lua-Subset.md).

## 1. Goals

The compiler is designed around a few simple constraints:

- **Small target.** The VM has a 64-bit stack machine, fixed memory, and a
  device page. The language stays close to those limits.
- **Readable output.** Generated assembly should be understandable in `0xdis`
  and debuggable in `0xdb`.
- **Clear failure modes.** Unsupported features should produce compile errors,
  not surprising runtime behavior.
- **One merged program.** Imports, constants, data, and functions are compiled
  into one assembly program with one symbol space.

## 2. Compiler pipeline

The compiler is split into small modules under `luac/`:

| Module | Responsibility |
| --- | --- |
| `lexer.py` | Tokenizes source, comments, literals, and keywords |
| `parser.py` | Builds AST nodes for statements and expressions |
| `nodes.py` | Defines the AST node types |
| `modules.py` | Resolves imports and splices imported files |
| `codegen.py` | Emits 0xasm and optional line-map entries |
| `cli.py` | Handles `compile`, output files, and map writing |

`compile_file` loads the root source, expands imports, and passes the merged
program to code generation. `compile_source` is a convenience for in-memory
source; it rejects unresolved imports because imports need file context.

## 3. Imports and program shape

`import "name"` is a top-level statement. The loader resolves `name.lua`
relative to the importing file. If a path already ends with `.lua`, it is used
as written.

Import rules are intentionally strict:

- each file is expanded once
- duplicate imports are errors
- circular imports are errors
- missing imports report the importing file and line

Expanded modules share one program. Their constants, data labels, functions,
and top-level statements are merged into the same output. This keeps code
generation simple, but it also means names are global within the compiled
program.

## 4. Code generation model

The generated assembly has a regular layout:

1. `INCLUDE "console.asm"` and any other required stdlib files
2. scalar `EQU` constants
3. top-level code, ending with `HALT`
4. function bodies, each ending with `RET`
5. static data labels for strings, arrays, and data tables

Data is emitted after code so the assembler's normal entry jump skips over it.

### Values

The compiler uses plain VM cells for most values:

| Lua value | Generated representation |
| --- | --- |
| Integer | One signed 64-bit cell |
| Comparison result | `0` or `1` |
| String value | Two cells: address and length |
| Static data label | Address of emitted bytes/words/quads |
| Heap pointer | Address returned by `ALLOC` |

Strings are not objects. A string local or expression is carried as an
`(address, length)` pair. This makes string literals, slices, and stdlib string
calls possible without adding a runtime string type.

### Locals and calls

Each function gets its own frame. Arguments are copied into local slots at
entry, and the body uses `ENTER`, `LOCAL_GET`, and `LOCAL_SET`. An
uninitialized `local x` is lowered to a zero store. Multiple assignment uses
hidden frame slots to evaluate every right-hand expression before any target is
written, which makes swaps and overlapping assignments safe.

`local function name(...)` is collected like a regular top-level function; the
`local` marker only affects the name's visibility in the source scope.

Calls use the VM call stack directly:

- expression calls leave one result on the stack
- statement calls discard the result
- missing `return` produces `0`
- forward calls work because function labels are resolved by the assembler

Top-level locals belong to the main frame. Functions cannot read another
function's locals, so shared mutable state is usually stored in `const` data
tables.

## 5. Data and memory

Static data declarations create labels in emitted assembly:

```lua
const WIDTH = 320
const glyphs = bytes { 0x00, 0x7E }
const words = words { 1, 2, 3 }
```

`bytes`, `words`, and `quads` emit `DB`, `DW`, and `DQ` data. Scalar
constants emit `EQU` values.

The compiler also supports heap allocations:

- `alloc_bytes(n)` reserves raw bytes
- `alloc_words(n)` reserves 4-byte word elements
- `free(ptr)` emits `FREE`

Pointer arithmetic is byte-based. Indexing is typed by the allocation or static
data width, so `words[i]` reads word `i`, while `ptr + 4` moves by four bytes.

Bounds checks are compile-time only when the compiler can prove them, such as
literal indices into static tables. Dynamic indexing falls through to normal VM
address behavior.

## 6. Control flow and expressions

The supported control flow maps directly to VM jumps:

- `if` / `elseif` / `else`
- `while`
- numeric `for`, with an optional positive or negative step
- `repeat ... until`
- `break` and `continue`
- function calls and `return`

`elseif` is lowered as nested condition blocks. `for` stores its limit and step
in hidden locals and selects the comparison direction at runtime, so a
non-constant step still works. `repeat` places its condition after the body and
jumps back while the condition is zero. Loop `break` and `continue` targets are
tracked by a codegen loop stack.

Expressions cover integer arithmetic, comparisons, bitwise operators, logical
`and`/`or`/`not`, hex literals, indexing, calls, and supported built-in
constructors. Comparisons and `not` produce integer `0` or `1`, matching the
VM's boolean style. `and` and `or` short-circuit and evaluate to one of their
operands, so the codegen emits `DUP`/`JMP_Z` guards around the right side.

## 7. Intrinsics and stdlib bindings

Some names are handled specially by the compiler instead of being compiled as
ordinary user functions.

Device intrinsics map to stdlib macros or device operations, including screen,
controller, timer, and sleep support. String bindings map to stdlib string
helpers or inline code generation where that is simpler.

This keeps the Lua source small while still producing ordinary assembly that can
be audited. The generated file includes only the stdlib modules it needs.

## 8. Debug map

When `0xluac` is run with `-m`, it writes a `.lumap` sidecar file. The map
records generated assembly lines and the Lua source line that produced them.

`0xdb` can load the ROM, generated assembly, and Lua map together. That gives
source-level stepping and line breakpoints for Lua programs without adding Lua
debug metadata to the ROM format.

## 9. Capstone programs

Two larger examples exercise most of the subset:

- `first-party/typography.lua` is a small text editor. It uses data tables for
  mutable state, a bitmap font table, keyboard input, drawing, and a timed
  frame loop.
- `first-party/raycaster.lua` is a first-person maze demo. It uses fixed-point
  math, lookup tables, DDA raycasting, collision checks, and a minimap.

The repository checks these demos through `make lua-check`,
`make lua-typography-check`, `make lua-raycaster-check`, and browser smoke
tests where available. These checks keep the compiler honest as the subset
grows.