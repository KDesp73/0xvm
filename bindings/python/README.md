# Python binding

> Run 0xvm ROMs inside Python applications.

The package is a thin `ctypes` wrapper around `lib0xvm`. It needs no compiler at
import time, but the shared library must already be built:

```sh
make bindings
```

This builds an unsanitized `build/bindings/lib0xvm.so`. If the library is
somewhere else, point `LIB0XVM_PATH` at it:

```sh
export LIB0XVM_PATH="$PWD/build/bindings/lib0xvm.so"
```

## Install for development

```sh
python3 -m pip install -e bindings/python
```

## Run a ROM

```python
from zeroxvm import Vm, VmStatus

with Vm() as vm:
    vm.load_rom("build/snake.rom")
    vm.host.controller.push_key(5)
    status = vm.run(2_000_000)
    print(vm.host.console.text)
```

`Vm` installs a default `Host` with System, Console, Screen, Controller, and
Timer ports. `vm.host.screen.framebuffer` is an RGBA byte buffer you can blit to
a window, a web canvas bridge, or save with `to_png()`/`to_ppm()`.

Useful controls:

| Call | Effect |
| --- | --- |
| `vm.host.console.feed_input("...")` | Queue bytes for Console `GETC`/`GETS`/`GETI` |
| `vm.host.controller.push_key(code)` | Queue one Controller key code |
| `vm.host.controller.set_mouse(x, y, buttons)` | Update pointer state |
| `vm.host.screen.framebuffer.on_frame = fn` | Receive each `SCREEN_DRAW` |
| `vm.read_memory(addr, n)` / `vm.write_memory(addr, data)` | Inspect or patch RAM |
| `vm.run(max_steps)` | Run a bounded slice and resume later |

Pass `screen=False` for a headless embed, or provide your own `Host` subclass
and call `vm.set_host(host)`.

## Check

```sh
make python-binding-check
```

See [`examples/run_rom.py`](examples/run_rom.py) and
[`examples/capture_frame.py`](examples/capture_frame.py).
