# SPDX-License-Identifier: MIT
"""A batteries-included device host for embedding 0xvm in Python apps.

``Host`` implements the System, Console, Screen, Controller, and Timer port
ranges described in ``docs/Machine-Contract.md``. Applications can use it as
is, subclass it, or install their own :class:`VmDevice` callbacks.
"""

from __future__ import annotations

import ctypes
import time
from collections import deque
from typing import Callable, Deque, Optional

from ._ffi import (
    LIB,
    VM_CAPS_CONSOLE,
    VM_CAPS_CONTROLLER,
    VM_CAPS_SCREEN,
    VM_CAPS_TIMER,
    VM_CONSOLE_GETC,
    VM_CONSOLE_GETI,
    VM_CONSOLE_GETS,
    VM_CONSOLE_GETS_ADDR,
    VM_CONSOLE_GETS_LEN,
    VM_CONSOLE_GETS_MAX,
    VM_CONSOLE_PUTC,
    VM_CONSOLE_PUTF,
    VM_CONSOLE_PUTI,
    VM_CONSOLE_PUTS,
    VM_CONSOLE_PUTS_ADDR,
    VM_CONSOLE_PUTS_LEN,
    VM_CONTROLLER_KEY,
    VM_CONTROLLER_MOUSE_BUTTONS,
    VM_CONTROLLER_MOUSE_X,
    VM_CONTROLLER_MOUSE_Y,
    VM_CONTROLLER_QUIT,
    VM_HOST_YIELD,
    VM_RAM_SIZE,
    VM_SCREEN_BLIT,
    VM_SCREEN_CLEAR,
    VM_SCREEN_COLOR,
    VM_SCREEN_DRAW,
    VM_SCREEN_FILL,
    VM_SCREEN_HEIGHT,
    VM_SCREEN_PALETTE,
    VM_SCREEN_PALETTE_ENTRIES,
    VM_SCREEN_PIXEL,
    VM_SCREEN_SPRITE,
    VM_SCREEN_SRC,
    VM_SCREEN_STRIDE,
    VM_SCREEN_TILE,
    VM_SCREEN_TRANSPARENT,
    VM_SCREEN_WIDTH,
    VM_SYS_CAPS,
    VM_SYS_DEBUG,
    VM_SYS_HALT,
    VM_SYS_VERSION,
    VM_TIMER_MS,
    VM_ROM_VERSION,
    VmDevice,
    VmDeviceRead,
    VmDeviceWrite,
    VmState,
    VmStatus,
)
from .framebuffer import Framebuffer

__all__ = [
    "Host",
    "Console",
    "Controller",
    "Screen",
    "Timer",
    "DeviceError",
    "VmHalt",
]


class DeviceError(Exception):
    """A host device refused a port access (mapped to ``VM_ERR_IO``)."""


class VmHalt(Exception):
    """A host device requested a clean halt (``VM_SYS_HALT``)."""


class Console:
    """Console ports with a byte input queue and captured output."""

    def __init__(self, eof: int = 0) -> None:
        self.output = bytearray()
        self.input = bytearray()
        self.debug = False
        self.eof = int(eof) & 0xFF
        self.puts_addr = 0
        self.puts_len = 0
        self.gets_addr = 0
        self.gets_max = 0
        self.gets_len = 0
        self._on_write: Optional[Callable[[bytes], None]] = None

    @property
    def text(self) -> str:
        return self.output.decode("utf-8", "replace")

    def on_write(self, callback: Optional[Callable[[bytes], None]]) -> None:
        self._on_write = callback

    def feed_input(self, data: str | bytes | bytearray | memoryview) -> None:
        if isinstance(data, str):
            data = data.encode("utf-8")
        self.input.extend(bytes(data))

    def take_output(self) -> bytes:
        data = bytes(self.output)
        self.output.clear()
        return data

    def _emit(self, data: bytes) -> None:
        self.output.extend(data)
        if self._on_write is not None:
            self._on_write(data)

    def _line(self) -> bytes:
        if not self.input:
            return b""
        try:
            end = self.input.index(0x0A)
        except ValueError:
            line = bytes(self.input)
            self.input.clear()
            return line
        line = bytes(self.input[:end])
        del self.input[: end + 1]
        if line.endswith(b"\r"):
            line = line[:-1]
        return line

    def read_port(self, port: int) -> int:
        if port == VM_CONSOLE_GETC:
            if self.input:
                return self.input.pop(0)
            return self.eof
        if port == VM_CONSOLE_GETI:
            line = self._line().decode("ascii", "ignore").strip()
            try:
                return int(line, 10) if line else 0
            except ValueError:
                return 0
        if port == VM_CONSOLE_GETS_LEN:
            return self.gets_len
        raise DeviceError(f"console read port 0x{port:02X}")

    def write_port(self, port: int, value: int, vm: VmState) -> None:
        if port == VM_CONSOLE_PUTC:
            self._emit(bytes(((value & 0xFF),)))
        elif port == VM_CONSOLE_PUTI:
            self._emit(f"{value}\n".encode("ascii"))
        elif port == VM_CONSOLE_PUTF:
            self._emit(f"{LIB.vm_bits_to_f64(value):.17g}\n".encode("ascii"))
        elif port == VM_CONSOLE_PUTS_ADDR:
            self.puts_addr = value & 0xFFFF
        elif port == VM_CONSOLE_PUTS_LEN:
            self.puts_len = value & 0xFFFF
        elif port == VM_CONSOLE_PUTS:
            end = self.puts_addr + self.puts_len
            if end > VM_RAM_SIZE:
                raise DeviceError("PUTS range outside RAM")
            raw = bytes(vm.mem[self.puts_addr:end])
            self._emit(raw + b"\n")
        elif port == VM_CONSOLE_GETS_ADDR:
            self.gets_addr = value & 0xFFFF
        elif port == VM_CONSOLE_GETS_MAX:
            self.gets_max = value & 0xFFFF
        elif port == VM_CONSOLE_GETS:
            if self.gets_max == 0 or self.gets_addr + self.gets_max > VM_RAM_SIZE:
                raise DeviceError("GETS range outside RAM")
            line = self._line()[: self.gets_max]
            vm.mem[self.gets_addr : self.gets_addr + len(line)] = line
            self.gets_len = len(line)
        else:
            raise DeviceError(f"console write port 0x{port:02X}")


_DEFAULT_PALETTE = (
    (0x06, 0x09, 0x07),  # 0 canvas
    (0xF2, 0xF6, 0xF0),  # 1 ink
    (0x2A, 0x35, 0x2C),  # 2 structure
    (0xB9, 0xE5, 0xAD),  # 3 accent
)


def _unpack_rect(value: int) -> tuple[int, int, int, int]:
    value &= 0xFFFFFFFFFFFFFFFF
    return (
        (value >> 48) & 0xFFFF,
        (value >> 32) & 0xFFFF,
        (value >> 16) & 0xFFFF,
        value & 0xFFFF,
    )


class Screen:
    """Screen ports backed by a host framebuffer."""

    def __init__(self, width: int = 320, height: int = 240) -> None:
        self.framebuffer = Framebuffer(width, height)
        self.color = (0, 0, 0)
        self.palette = [(0, 0, 0)] * VM_SCREEN_PALETTE_ENTRIES
        self.palette[: len(_DEFAULT_PALETTE)] = list(_DEFAULT_PALETTE)
        self.src = 0
        self.stride = 0

    @property
    def width(self) -> int:
        return self.framebuffer.width

    @property
    def height(self) -> int:
        return self.framebuffer.height

    def read_port(self, port: int) -> int:
        if port == VM_SCREEN_WIDTH:
            return self.width
        if port == VM_SCREEN_HEIGHT:
            return self.height
        raise DeviceError(f"screen read port 0x{port:02X}")

    def write_port(self, port: int, value: int, vm: Optional[VmState] = None) -> None:
        if port == VM_SCREEN_COLOR:
            value &= 0xFFFFFF
            self.color = ((value >> 16) & 0xFF, (value >> 8) & 0xFF, value & 0xFF)
        elif port == VM_SCREEN_PIXEL:
            x = (value >> 16) & 0xFFFF
            y = value & 0xFFFF
            if x >= self.width or y >= self.height:
                raise DeviceError("pixel outside framebuffer")
            self.framebuffer.set_pixel(x, y, self.color)
        elif port == VM_SCREEN_CLEAR:
            self.framebuffer.clear(self.color)
        elif port == VM_SCREEN_DRAW:
            self.framebuffer.present()
        elif port == VM_SCREEN_FILL:
            x, y, w, h = _unpack_rect(value)
            self.framebuffer.fill_rect(x, y, w, h, self.color)
        elif port == VM_SCREEN_SRC:
            self.src = value & 0xFFFF
        elif port == VM_SCREEN_STRIDE:
            self.stride = value & 0xFFFF
        elif port == VM_SCREEN_PALETTE:
            index = (value >> 24) & 0xFF
            rgb = value & 0xFFFFFF
            self.palette[index] = (
                (rgb >> 16) & 0xFF,
                (rgb >> 8) & 0xFF,
                rgb & 0xFF,
            )
        elif port in (VM_SCREEN_BLIT, VM_SCREEN_TILE, VM_SCREEN_SPRITE):
            if vm is None:
                raise DeviceError("screen blit needs VM RAM")
            if port == VM_SCREEN_BLIT:
                x, y, w, h = _unpack_rect(value)
                self._blit(vm, x, y, w, h)
            else:
                x = (value >> 16) & 0xFFFF
                y = value & 0xFFFF
                if port == VM_SCREEN_TILE:
                    self._tile(vm, x, y)
                else:
                    self._sprite(vm, x, y)
        else:
            raise DeviceError(f"screen write port 0x{port:02X}")

    def _blit(self, vm: VmState, x: int, y: int, w: int, h: int) -> None:
        if w <= 0 or h <= 0:
            return
        stride = self.stride or w
        end = self.src + (h - 1) * stride + w
        if end > VM_RAM_SIZE:
            raise DeviceError("blit source outside RAM")
        for row in range(h):
            start = self.src + row * stride
            line = bytes(vm.mem[start : start + w])
            for col, index in enumerate(line):
                if index != VM_SCREEN_TRANSPARENT:
                    self.framebuffer.set_pixel(
                        x + col, y + row, self.palette[index]
                    )

    def _tile(self, vm: VmState, x: int, y: int) -> None:
        if self.src + 8 > VM_RAM_SIZE:
            raise DeviceError("tile source outside RAM")
        tile = bytes(vm.mem[self.src : self.src + 8])
        for row, bits in enumerate(tile):
            for col in range(8):
                if bits & (0x80 >> col):
                    self.framebuffer.set_pixel(x + col, y + row, self.color)

    def _sprite(self, vm: VmState, x: int, y: int) -> None:
        if self.src + 16 > VM_RAM_SIZE:
            raise DeviceError("sprite source outside RAM")
        data = bytes(vm.mem[self.src : self.src + 16])
        plane0, plane1 = data[:8], data[8:]
        for row in range(8):
            for col in range(8):
                bit = 7 - col
                index = ((plane0[row] >> bit) & 1) | (((plane1[row] >> bit) & 1) << 1)
                if index:
                    self.framebuffer.set_pixel(
                        x + col, y + row, self.palette[index]
                    )


class Controller:
    """Keyboard, quit, and pointer input state."""

    def __init__(self) -> None:
        self.keys: Deque[int] = deque()
        self.quit = False
        self.mouse_x = 0
        self.mouse_y = 0
        self.mouse_buttons = 0

    def push_key(self, code: int) -> None:
        if code != 0:
            self.keys.append(int(code))

    def set_mouse(self, x: int, y: int, buttons: int = 0) -> None:
        self.mouse_x = int(x)
        self.mouse_y = int(y)
        self.mouse_buttons = int(buttons) & 0x7

    def request_quit(self) -> None:
        self.quit = True

    def read_port(self, port: int) -> int:
        if port == VM_CONTROLLER_KEY:
            return self.keys.popleft() if self.keys else 0
        if port == VM_CONTROLLER_QUIT:
            return 1 if self.quit else 0
        if port == VM_CONTROLLER_MOUSE_X:
            return self.mouse_x
        if port == VM_CONTROLLER_MOUSE_Y:
            return self.mouse_y
        if port == VM_CONTROLLER_MOUSE_BUTTONS:
            return self.mouse_buttons
        raise DeviceError(f"controller read port 0x{port:02X}")


class Timer:
    """Monotonic millisecond timer exposed through ``VM_TIMER_MS``."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._start = time.monotonic()

    def ms(self) -> int:
        return int((time.monotonic() - self._start) * 1000.0)


class Host:
    """Default host for embedded Python applications.

    ``Host`` owns the device callbacks. Keep it alive for as long as the VM is
    running, or pass it to :class:`zeroxvm.Vm` which stores it for you.
    """

    def __init__(
        self,
        width: int = 320,
        height: int = 240,
        *,
        screen: bool = True,
        controller: bool = True,
        timer: bool = True,
        eof: int = 0,
    ) -> None:
        self.console = Console(eof=eof)
        self.screen = Screen(width, height) if screen else None
        self.controller = Controller() if controller else None
        self.timer = Timer() if timer else None
        self.yielded = False

        self._read_cb = VmDeviceRead(self._read)
        self._write_cb = VmDeviceWrite(self._write)
        self._device = VmDevice(None, self._read_cb, self._write_cb)

    @property
    def device(self) -> VmDevice:
        """The ``VmDevice`` value to install with ``vm_set_device``."""
        return self._device

    @property
    def caps(self) -> int:
        caps = VM_CAPS_CONSOLE
        if self.screen is not None:
            caps |= VM_CAPS_SCREEN
        if self.controller is not None:
            caps |= VM_CAPS_CONTROLLER
        if self.timer is not None:
            caps |= VM_CAPS_TIMER
        return caps

    def reset_runtime(self) -> None:
        """Clear transient I/O state without discarding captured output."""
        self.console.input.clear()
        self.console.puts_addr = self.console.puts_len = 0
        self.console.gets_addr = self.console.gets_max = self.console.gets_len = 0
        if self.controller is not None:
            self.controller.keys.clear()
            self.controller.quit = False
            self.controller.set_mouse(0, 0, 0)
        if self.timer is not None:
            self.timer.reset()
        self.yielded = False

    def _read(self, _ctx, vm_ptr, port: int, out) -> int:
        try:
            vm = vm_ptr.contents
            if port == VM_SYS_VERSION:
                out[0] = VM_ROM_VERSION
            elif port == VM_SYS_DEBUG:
                out[0] = 1 if self.console.debug else 0
            elif port == VM_SYS_CAPS:
                out[0] = self.caps
            elif VM_CONSOLE_GETC <= port <= VM_CONSOLE_GETI:
                out[0] = self.console.read_port(port)
            elif self.screen is not None and VM_SCREEN_WIDTH <= port <= VM_SCREEN_HEIGHT:
                out[0] = self.screen.read_port(port)
            elif self.controller is not None and VM_CONTROLLER_KEY <= port <= VM_CONTROLLER_MOUSE_BUTTONS:
                out[0] = self.controller.read_port(port)
            elif self.timer is not None and port == VM_TIMER_MS:
                out[0] = self.timer.ms()
            elif port == VM_HOST_YIELD:
                out[0] = 0
            else:
                raise DeviceError(f"unhandled read port 0x{port:02X}")
            return int(VmStatus.VM_OK)
        except (DeviceError, VmHalt):
            return int(VmStatus.VM_ERR_IO)
        except Exception:
            return int(VmStatus.VM_ERR_IO)

    def _write(self, _ctx, vm_ptr, port: int, value: int) -> int:
        try:
            vm = vm_ptr.contents
            if port == VM_SYS_DEBUG:
                self.console.debug = value != 0
            elif port == VM_SYS_HALT:
                raise VmHalt
            elif VM_CONSOLE_PUTC <= port <= VM_CONSOLE_GETS:
                self.console.write_port(port, value, vm)
            elif self.screen is not None and VM_SCREEN_COLOR <= port <= VM_SCREEN_PALETTE:
                self.screen.write_port(port, value, vm)
            elif port == VM_HOST_YIELD:
                self.yielded = True
            else:
                raise DeviceError(f"unhandled write port 0x{port:02X}")
            return int(VmStatus.VM_OK)
        except VmHalt:
            return int(VmStatus.VM_HALTED)
        except DeviceError:
            return int(VmStatus.VM_ERR_IO)
        except Exception:
            return int(VmStatus.VM_ERR_IO)


def install_host(vm: ctypes.Structure, host: Host) -> None:
    """Install ``host`` on a raw ``VmState``. ``Vm`` calls this for you."""
    LIB.vm_set_device(ctypes.byref(vm), ctypes.byref(host.device))


# Re-export VmState for type checkers and advanced users.
_ = VmState
