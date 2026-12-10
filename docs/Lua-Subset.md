# 0xvm Lua Subset

> Language guide for the `0xluac` compiler.

`0xluac` (version 0.1) compiles a deliberately small Lua-like language to
`0xasm` source. It does not emit a ROM directly: the generated assembly is
passed through `0xasm`, which supplies labels, line data, and the VMIM ROM
wrapper. This keeps the generated program inspectable in `0xdb`.

For the compiler's development history, see [Compiler Design](Compiler-Design.md).
For the assembly output language, see [Assembly Language](Assembly-Language.md).
For the target machine, see the [Machine Contract](Machine-Contract.md).

## 1. Build pipeline

```sh
0xluac program.lua -o build/program.asm -m build/program.lumap
./build/0xasm build/program.asm -o build/program.rom
./build/0xvm build/program.rom
```

The optional `-m/--map` file is a Lua source-line sidecar for `0xdb`.

## 2. Command line

```sh
0xluac SOURCE -o OUTPUT [-m MAP]
```

`0xluac` is the installed form of the same command; the name avoids a collision
with the Lua `luac` compiler. The package requires Python 3.10 or newer.

| Flag / argument | Meaning |
| --- | --- |
| `SOURCE` | input `.lua` file |
| `-o OUTPUT`, `--output OUTPUT` | required generated `0xasm` path |
| `-m MAP`, `--map MAP` | write a Lua source-line map |
| `-v`, `--version` | print compiler version |
| `-h`, `--help` | print help |

Install the command with:

```sh
pip3 install -e .
# or
make luac-install
```

Compile errors are printed with a `0xluac:` prefix. Lexer, parser, and import
errors include `line N` and, for modules, the file name; most semantic codegen
errors are plain messages.

## 3. Lexical rules

### Comments

```lua
-- A line comment runs to the end of the line.
local x = 1 -- trailing comment
```

### Identifiers and keywords

Identifiers start with a letter or `_` and continue with letters, digits, or
`_`. Reserved words are:

```
local print if then elseif else end while do for
function return break continue const import
and or not repeat until true false
```

Comparisons produce the integers `1` and `0`. Logical `and`, `or`, and `not`
operate on integer truthiness: `0` is false and any non-zero value is true.
`true` and `false` are aliases for `1` and `0`.

### Literals

```lua
local dec = 42
local hex = 0xFFC040
local text = "hello\n"
local quoted = 'single quotes work too'
```

Integer literals are decimal or `0x` hexadecimal. String literals support
`\n`, `\r`, `\t`, `\\`, `\"`, `\'`, and `\xNN` escapes. Floating-point literals
are not part of the subset.

## 4. Values and storage

### Integers

All numeric values are signed 64-bit cells. Arithmetic follows the VM's
two's-complement wrapping rules. Comparison results are `0` or `1`.

### Static data

`const` declarations with `bytes`, `words`, or `quads` create global data labels
in the generated assembly. They are initialized at compile time and remain
writable VM memory at runtime.

```lua
const WIDTH = 320
const BASE = 0x100
const row = bytes { 0x80, 0x40, 0x20 }
const offsets = words { BASE, BASE + 2, -1 }
const glyphs = quads { 0x0102030405060708, -1 }

print(row[0])
print(offsets[1])
print(glyphs[0] >> 56)
```

| Constructor | Element width | Generated directive |
| --- | ---: | --- |
| `bytes { ... }` | 1 byte | `DB` |
| `words { ... }` | 4 bytes | `DW` |
| `quads { ... }` | 8 bytes | `DQ` |

Indexing uses element units: `words[1]` is the second 4-byte word, not byte
offset 1.

Static zeroed arrays can also be created with `byte_array(n)` and
`word_array(n)`. The count must be a positive literal.

```lua
local bytes = byte_array(4)
bytes[0] = 65
local words = word_array(3)
words[2] = -2
```

### Strings

A string value is an `(address, length)` pair. A string local occupies two VM
cells: the address of its bytes and its length.

```lua
local title = "0XVM TYPE"
print(title)               -- string + newline
print(strlen(title))       -- 9
print(title[0])            -- 48, the byte at index 0
```

String literals are interned into static data. Indexing a string is read-only.
String equality with `==`, concatenation, string function parameters, string
returns, and general table values are not supported; use `strcmp` for equality.

### Heap pointers

`alloc_bytes(n)` and `alloc_words(n)` allocate runtime buffers and return
pointers. Indexing is typed by the allocation; pointer arithmetic uses **byte**
offsets.

```lua
local text = alloc_bytes(4)
text[0] = 65
local tail = text + 2
tail[0] = 66
print(text[2])             -- 66
free(text)
```

`alloc_words(3)` reserves three 4-byte elements. `words + 8` points at the
third word because 8 is a byte offset.

`free` requires a bare local with a tracked pointer descriptor (produced by an
allocation or by pointer arithmetic on one). It does not check that the address
is a live block start, so the VM may still return `VM_ERR_BAD_ADDR`.

## 5. Declarations

### Locals

```lua
local x = 1
local empty            -- initialized to 0
local w, h = screen_size()
local a, b = 1, 2
x = x + 2
```

`local name = expr` declares a local. The initializer is optional and defaults
to `0`. Multiple locals may be initialized from multiple expressions; missing
right-hand values default to `0` and extra values are evaluated but discarded.
Locals have function-wide scope: declarations in nested blocks share the same
function frame and are visible throughout that function. They are initialized
when execution reaches the declaration.

Top-level locals are not global. Each function has its own frame and can see
only constants, data labels, its parameters, and its own locals. Use `const`
data tables for shared mutable state.

### Local functions

```lua
local function double(x)
    return x * 2
end

print(double(21))
```

`local function name(...)` declares a top-level function like `function`, but
marks the name as local to the enclosing scope. As with regular functions,
nested function definitions are not supported.

### Constants

```lua
const FRAME_MS = 66
const MASK = 0xFF
const COLOR = 0xFFC040
```

`const name = expr` evaluates a compile-time integer expression and emits an
`EQU` in the generated assembly. Constant expressions use the same operators as
normal expressions but may only reference constants and literals. All top-level
scalar constants are folded before code emission, so runtime code may
forward-reference them; constant initializers themselves are folded in source
order.

`const name = bytes/words/quads { ... }` creates a static data label rather than
a scalar constant. Unlike the name suggests, that label is writable VM memory.

### Functions

```lua
function add(a, b)
    return a + b
end

print(add(2, 3))
```

Functions are top-level only. They may call functions defined later in the
file, call themselves recursively, and be used as expressions or statements. A
function with no explicit `return` returns `0`.

### Imports

```lua
import "modules/main"
```

Imports are resolved relative to the importing file. A different suffix is
replaced with `.lua`; absolute paths are also accepted. Each file is expanded
once; duplicate and circular imports are errors. Constants, data labels,
functions, and top-level statements are spliced into one generated program at
the import point. There are no namespaces or export/private distinction: all
imported declarations share one symbol table, and duplicate symbols are
errors.

## 6. Expressions

### Operators

From lowest to highest precedence:

| Level | Operators | Meaning |
| --- | --- | --- |
| logical OR | `or` | short-circuit, returns the deciding operand |
| logical AND | `and` | short-circuit, returns the deciding operand |
| comparison | `== ~= < <= > >=` | integer comparisons |
| bitwise OR | `|` | bitwise OR |
| bitwise XOR | `~` | bitwise XOR |
| bitwise AND | `&` | bitwise AND |
| shift | `<< >>` | left / right shift |
| additive | `+ -` | addition / subtraction |
| multiplicative | `* / %` | multiplication / division / remainder |
| unary | `not - ~` | logical not / negation / bitwise complement |
| primary | `expr`, `name(args)`, `value[index]`, `(expr)` | grouping, calls, indexing |

Parentheses may be used to override precedence. `and` and `or` short-circuit and
return the deciding operand, like Lua; `not` returns `1` for `0` and `0` for any
non-zero value. Concatenation, exponentiation, varargs, and method calls are not
supported. Arithmetic on a string is a compile error.

### Data constructors

`bytes { ... }`, `words { ... }`, and `quads { ... }` may appear where an
expression is expected. Values must be compile-time integer expressions.

### Indexing

```lua
local byte = row[i]
row[i] = byte + 1
```

Indexing works on static arrays, heap pointers, and strings. Static array and
string indices are in element units; heap pointer indices are in allocation
element units. Only literal indices with a known size/offset are checked at
compile time. Dynamic indices and runtime pointer offsets are unchecked and
fall through to the VM's address checks.

## 7. Statements

### Assignment

```lua
x = expr
row[0] = expr
pointer[i] = expr
a, b = b, a
```

Simple, indexed, and multiple assignment are supported. Multiple assignment
evaluates every right-hand expression before storing any target, so swaps and
overlapping assignments behave like Lua.

### Output

```lua
print(42)          -- signed decimal + newline
print("hello")     -- string bytes + newline
print(a, b)        -- each value on its own line
print_str(text)    -- string bytes + newline
```

`print` selects the Console integer or string printer for each argument. Each
argument is printed on its own line.

### Conditionals

```lua
if x == 0 then
    print("zero")
elseif x < 0 then
    print("negative")
else
    print("positive")
end
```

`elseif` and `else` are optional. Conditions are integer expressions; `0` is
false and any non-zero value is true. Combine conditions with `and`, `or`, and
`not` instead of nesting:

```lua
if x > 0 and y > 0 then
    print("in the first quadrant")
elseif x ~= 0 or y ~= 0 then
    print("on an axis")
end
```

### Loops

```lua
local i = 0
while i < 10 do
    i = i + 1
    if i == 3 then
        continue
    end
    if i == 8 then
        break
    end
end

for j = 1, 3 do
    print(j)
end

for k = 10, 1, -2 do
    print(k)
end

local n = 0
repeat
    n = n + 1
until n == 3
```

`while` runs until its condition is zero. `for name = start, limit do` counts
from `start` to `limit` inclusive with an implicit step of `1`; `limit` is
evaluated once. An optional third value sets the step, which may be negative:
`for i = start, limit, step do`. `repeat ... until cond` runs its body once and
then repeats while `cond` is zero. `break` and `continue` are valid only inside
loops.

### Calls

```lua
add(1, 2)          -- statement call; result discarded
local sum = add(1, 2)
```

Calls to unknown functions, or calls with the wrong argument count, are compile
errors.

### Return

`return expr` is valid only inside a function. A function returns exactly one
integer cell; string returns are compile errors. A bare `return`, or a function
with no explicit `return`, returns `0`.

## 8. Function ABI and scope

Generated functions compile to `CALL`/`RET` frames:

- Arguments are copied into zeroed locals at function entry.
- All locals collected anywhere in the function body share one `ENTER` frame.
- The result is the value left on the stack for `RET`.
- Functions always leave one result cell, defaulting to `0`.
- Nested functions and closures are not supported.

Function names are global within the merged program. Imported functions and
top-level functions share the same namespace.

## 9. String bindings

| Binding | Arguments | Result / effect |
| --- | --- | --- |
| `print_str(s)` | string | write string + newline |
| `strlen(s)` | string | byte length |
| `strcmp(a, b)` | string, string | signed byte difference: `0` if equal, sign gives the order |
| `slice(s, start, count)` | string, integer, integer | clamped substring view `(addr, len)` |
| `strcpy(dest, s)` | pointer, string | copy bytes into `dest`; no capacity check |
| `strfind(s, needle)` | string, string | first index or `-1` |
| `strchr(s, byte)` | string, integer | first index of byte or `-1` |

`slice` requires compile-time, non-negative `start` and `count` values. It
clamps the requested range to the string and returns a view into the original
bytes; a start beyond the end yields an empty string. Use `strcpy` into a heap
buffer when a copy is needed. `strchr` searches for a byte value, not a
one-character string.

```lua
local part = slice("0XVM TYPE", 5, 4)
print(part)
print(strlen(part))
```

String bindings automatically include `stdlib/strings.asm` in the generated
assembly. String function parameters and string returns are not supported, so
pass labels or indices when sharing text across functions.

## 10. Device intrinsics

| Intrinsic | Arguments | Result / effect | Stdlib include |
| --- | ---: | --- | --- |
| `screen_size()` | 0 | width, height (multi-local only) | `screen.asm` |
| `set_color(rgb)` | 1 | set current colour | `screen.asm` |
| `plot(x, y)` | 2 | write one pixel | `screen.asm` |
| `draw()` | 0 | present the frame | `screen.asm` |
| `clear()` | 0 | fill with current colour | `screen.asm` |
| `read_key()` | 0 | next Controller code, `0` if none | `controller.asm` |
| `quit_requested()` | 0 | `1` after close request | `controller.asm` |
| `mouse_x()` | 0 | pointer `x` in framebuffer pixels | `controller.asm` |
| `mouse_y()` | 0 | pointer `y` in framebuffer pixels | `controller.asm` |
| `mouse_buttons()` | 0 | button bitmask (`0x01` left, `0x02` right, `0x04` middle) | `controller.asm` |
| `now_ms()` | 0 | milliseconds since host start | `timer.asm` |
| `sleep(ms)` | 1 | host sleep / wait request | direct `DEO 0x41` |

`sleep` is a host extension outside the frozen VM ABI. SDL3 clamps the wait to
`0..1000` ms, the WASM host yields to the next animation frame, and the CLI
host provides no sleep device.

```lua
local w, h = screen_size()
set_color(0xB9E5AD)
plot(10, 10)
draw()

local key = read_key()
if quit_requested() == 1 then
    print("bye")
elseif key == 7 then
    print("escape")
end

if (mouse_buttons() & 1) == 1 then
    plot(mouse_x(), mouse_y())
    draw()
end
```

Combine device checks with `and`, `or`, and `not`; `and` and `or`
short-circuit, so guarded expressions are safe.

Screen, Controller, and timer devices depend on host capabilities. A CLI host
provides Console only. Generated programs that call these intrinsics will run
in CLI hosts only if the device branch is kept dormant, as in
`tests/lua/devices.lua`.

## 11. Generated assembly conventions

`0xluac` emits ordinary assembly with:

- `INCLUDE "console.asm"` always.
- `INCLUDE "screen.asm"`, `controller.asm`, `timer.asm`, or `strings.asm` when
  the corresponding intrinsics or bindings are used.
- `EQU` lines for scalar constants.
- Static `DB`/`DW`/`DQ` labels for data tables and interned strings.
- One `ENTER n` frame for the top-level program and one per function.
- A final `HALT` after top-level statements.
- Function labels emitted after main, allowing forward calls.
- Data labels emitted after code and functions, so the assembler's entry `JMP`
  skips them.

The output is intended to be readable and debuggable, not minified. The other
`stdlib/` modules are available to assembly authors, but only the built-ins in
this guide are callable from Lua source.

## 12. Source maps and debugging

```sh
0xluac first-party/typography.lua \
  -o build/lua-typography.asm -m build/lua-typography.lumap
./build/0xasm build/lua-typography.asm -o build/lua-typography.rom
./build/0xdb build/lua-typography.rom \
  -s build/lua-typography.asm -m build/lua-typography.lumap
```

The map is a tab-separated sidecar beginning with `# luac source map v1`. Each
entry maps a generated assembly line to a Lua file and line. For a ROM, `0xdb`
also needs `-s` with the generated assembly source for address-to-assembler-line
data; the Lua map then overlays Lua file and line information. Stepping,
listing, and line breakpoints can use Lua source lines.

## 13. Limitations

- No general tables, metatables, or userdata.
- No floating-point literals or arithmetic.
- No string function parameters or string returns.
- No nested functions or closures.
- No generic `for` or `goto`.
- No runtime bounds checking on arrays or pointers.
- `slice` offsets must be compile-time non-negative integers.
- Device intrinsics require a host that provides the corresponding device.

These limits are deliberate: the subset targets a small stack VM with fixed
memory and a transparent assembly output.

## 14. Examples and tests

| File | Demonstrates |
| --- | --- |
| `first-party/typography.lua` | full graphical text editor with data tables and intrinsics |
| `first-party/raycaster.lua` | first-person maze explorer with DDA raycasting |
| `first-party/game-of-life.lua` | Conway's Game of Life with mouse editing and an adaptive grid |
| `tests/lua/smoke.lua` | basic statements, loops, and output |
| `tests/lua/functions.lua` | forward calls, recursion, statement calls, locals |
| `tests/lua/control.lua` | `if`/`elseif`, `while`, `for`, `break`, `continue` |
| `tests/lua/logic.lua` | `and`, `or`, `not`, short-circuiting, precedence |
| `tests/lua/syntax.lua` | uninitialized locals, multiple assignment, loop steps, `repeat`, `true`/`false` |
| `tests/lua/arrays.lua` | byte/word storage and dynamic indices |
| `tests/lua/heap.lua` | allocation, typed pointer offsets, `free` |
| `tests/lua/data.lua` | constants, `bytes`/`words`/`quads`, big-endian layout |
| `tests/lua/bitops.lua` | hex literals, shifts, AND/OR/XOR, unary NOT |
| `tests/lua/strings.lua` | string values, indexing, slicing, string bindings |
| `tests/lua/devices.lua` | device intrinsics with a dormant CLI branch |
| `tests/lua/modules.lua` | imports and one-time module expansion |

Run the golden checks with:

```sh
make lua-check
```
