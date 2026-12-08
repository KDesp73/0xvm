# Embedding bindings

> Run 0xvm ROMs inside applications.

`lib0xvm` is the C library behind the CLI, SDL3, browser, debugger, and tools.
The bindings in this directory wrap the same frozen v2 machine contract; they
do not add opcodes or change ROMs.

| Binding | Package | How it links | Check |
| --- | --- | --- | --- |
| C | `include/vm.h` | `build/bindings/lib0xvm.a` / `.so` | `make test` |
| Python | `zeroxvm` | `ctypes` to `build/bindings/lib0xvm.so` | `make python-binding-check` |
| Rust | `zeroxvm` | build script compiles `src/vm.c` | `make rust-binding-check` |
| JavaScript | `zeroxvm` | Emscripten WASM host | `make js-binding-check` |

All three bindings include a default host with System, Console, Screen,
Controller, and Timer devices, plus console capture, framebuffer access, input
queues, and bounded `run()` slices. See the full guide:
[`docs/Embedding.md`](../docs/Embedding.md).

```sh
make bindings             # build an unsanitized lib0xvm for embedding
make bindings-check       # run every binding test available on this machine
```

- [Python](python/README.md)
- [Rust](rust/README.md)
- [JavaScript](js/README.md)
