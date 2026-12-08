# Rust binding

> Run 0xvm ROMs inside Rust applications.

The `zeroxvm` crate compiles `src/vm.c` in its build script, so a checkout needs
a C compiler and `ar`. Set `LIB0XVM_DIR=../../build/bindings` to link a prebuilt
`lib0xvm.a` from `make bindings` instead.

```sh
cargo test
cargo run --example run_rom -- ../../build/conformance-v2.rom \
  --input $'B-7\nhey\n'
```

## Example

```rust
use zeroxvm::{Host, Vm};

let mut vm = Vm::with_host(Host::default());
vm.load_rom(&std::fs::read("build/program.rom")?)?;
vm.host_mut().feed_input("Ada\n");
let status = vm.run(2_000_000);
print!("{}", vm.host().console_text());
```

`Host` provides System, Console, Screen, Controller, and Timer devices.
`Host::console_only()` drops the graphical devices for headless use.
`vm.host().screen()` returns the RGBA framebuffer after `SCREEN_DRAW`.

Use the low-level `zeroxvm::sys` module when you need a custom `VmDevice` or
direct access to `vm_*` functions. The safe wrapper keeps its machine state and
host boxed so callback pointers stay valid when a `Vm` is moved.

## Check

```sh
make rust-binding-check
```
