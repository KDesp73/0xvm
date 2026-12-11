# SPDX-License-Identifier: MIT
"""Low-level ctypes declarations for lib0xvm.

The Python binding talks to the shared ``lib0xvm`` library through ``ctypes``.
No compilation step or third-party package is required, but the library must be
built first (``make bindings``). Set ``LIB0XVM_PATH`` (or ``OXVM_LIB``) to
override the library search path.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import os
from enum import IntEnum
from pathlib import Path
from typing import Final

__all__ = [
    "LIB",
    "VmStatus",
    "VmFrame",
    "VmBlock",
    "VmDevice",
    "VmState",
    "VmDeviceRead",
    "VmDeviceWrite",
    "VM_RAM_SIZE",
    "VM_IMAGE_START",
    "VM_IMAGE_MAX",
    "VM_HEAP_START",
    "VM_ROM_HEADER_SIZE",
    "VM_ROM_VERSION",
    "VM_CAPS_CONSOLE",
    "VM_CAPS_SCREEN",
    "VM_CAPS_CONTROLLER",
    "VM_CAPS_TIMER",
    "VM_SYS_VERSION",
    "VM_SYS_DEBUG",
    "VM_SYS_HALT",
    "VM_SYS_CAPS",
    "VM_CONSOLE_PUTC",
    "VM_CONSOLE_GETC",
    "VM_CONSOLE_PUTI",
    "VM_CONSOLE_PUTF",
    "VM_CONSOLE_PUTS_ADDR",
    "VM_CONSOLE_PUTS_LEN",
    "VM_CONSOLE_PUTS",
    "VM_CONSOLE_GETS_ADDR",
    "VM_CONSOLE_GETS_MAX",
    "VM_CONSOLE_GETS",
    "VM_CONSOLE_GETS_LEN",
    "VM_CONSOLE_GETI",
    "VM_SCREEN_WIDTH",
    "VM_SCREEN_HEIGHT",
    "VM_SCREEN_COLOR",
    "VM_SCREEN_PIXEL",
    "VM_SCREEN_DRAW",
    "VM_SCREEN_CLEAR",
    "VM_SCREEN_FILL",
    "VM_SCREEN_SRC",
    "VM_SCREEN_STRIDE",
    "VM_SCREEN_BLIT",
    "VM_SCREEN_TILE",
    "VM_SCREEN_SPRITE",
    "VM_SCREEN_PALETTE",
    "VM_SCREEN_PALETTE_ENTRIES",
    "VM_SCREEN_TRANSPARENT",
    "VM_CONTROLLER_KEY",
    "VM_CONTROLLER_QUIT",
    "VM_CONTROLLER_MOUSE_X",
    "VM_CONTROLLER_MOUSE_Y",
    "VM_CONTROLLER_MOUSE_BUTTONS",
    "VM_MOUSE_LEFT",
    "VM_MOUSE_RIGHT",
    "VM_MOUSE_MIDDLE",
    "VM_TIMER_MS",
    "VM_HOST_YIELD",
]


# --------------------------------------------------------------------- limits

VM_RAM_SIZE: Final = 0x10000
VM_ZERO_PAGE_SIZE: Final = 0x0100
VM_IMAGE_START: Final = 0x0100
VM_IMAGE_MAX: Final = 0x3F00
VM_HEAP_START: Final = 0x4000
VM_STACK_SIZE: Final = 256
VM_FRAME_COUNT: Final = 64
VM_BLOCK_COUNT: Final = 64
VM_ROM_HEADER_SIZE: Final = 16
VM_ROM_VERSION: Final = 2

VM_CAPS_CONSOLE: Final = 0x01
VM_CAPS_SCREEN: Final = 0x02
VM_CAPS_CONTROLLER: Final = 0x04
VM_CAPS_TIMER: Final = 0x08

VM_SYS_VERSION: Final = 0x00
VM_SYS_DEBUG: Final = 0x01
VM_SYS_HALT: Final = 0x02
VM_SYS_CAPS: Final = 0x03

VM_CONSOLE_PUTC: Final = 0x10
VM_CONSOLE_GETC: Final = 0x11
VM_CONSOLE_PUTI: Final = 0x12
VM_CONSOLE_PUTF: Final = 0x13
VM_CONSOLE_PUTS_ADDR: Final = 0x14
VM_CONSOLE_PUTS_LEN: Final = 0x15
VM_CONSOLE_PUTS: Final = 0x16
VM_CONSOLE_GETS_ADDR: Final = 0x17
VM_CONSOLE_GETS_MAX: Final = 0x18
VM_CONSOLE_GETS: Final = 0x19
VM_CONSOLE_GETS_LEN: Final = 0x1A
VM_CONSOLE_GETI: Final = 0x1B

VM_SCREEN_WIDTH: Final = 0x20
VM_SCREEN_HEIGHT: Final = 0x21
VM_SCREEN_COLOR: Final = 0x22
VM_SCREEN_PIXEL: Final = 0x23
VM_SCREEN_DRAW: Final = 0x24
VM_SCREEN_CLEAR: Final = 0x25
VM_SCREEN_FILL: Final = 0x26
VM_SCREEN_SRC: Final = 0x27
VM_SCREEN_STRIDE: Final = 0x28
VM_SCREEN_BLIT: Final = 0x29
VM_SCREEN_TILE: Final = 0x2A
VM_SCREEN_SPRITE: Final = 0x2B
VM_SCREEN_PALETTE: Final = 0x2C
VM_SCREEN_PALETTE_ENTRIES: Final = 256
VM_SCREEN_TRANSPARENT: Final = 0xFF

VM_CONTROLLER_KEY: Final = 0x30
VM_CONTROLLER_QUIT: Final = 0x31
VM_CONTROLLER_MOUSE_X: Final = 0x32
VM_CONTROLLER_MOUSE_Y: Final = 0x33
VM_CONTROLLER_MOUSE_BUTTONS: Final = 0x34
VM_MOUSE_LEFT: Final = 0x01
VM_MOUSE_RIGHT: Final = 0x02
VM_MOUSE_MIDDLE: Final = 0x04

VM_TIMER_MS: Final = 0x40

# Host extension used by the SDL3 and browser hosts: yield to the next frame.
VM_HOST_YIELD: Final = 0x41


class VmStatus(IntEnum):
    """Status returned by the VM and by device callbacks."""

    VM_OK = 0
    VM_HALTED = 1
    VM_ERR_BAD_IP = 2
    VM_ERR_BAD_OP = 3
    VM_ERR_STACK_OVERFLOW = 4
    VM_ERR_STACK_UNDERFLOW = 5
    VM_ERR_HEAP_OVERFLOW = 6
    VM_ERR_BAD_ADDR = 7
    VM_ERR_DIV_ZERO = 8
    VM_ERR_IO = 9
    VM_ERR_BAD_FRAME = 10
    VM_ERR_BAD_LOCAL = 11


# ------------------------------------------------------------------- structs


class VmFrame(ctypes.Structure):
    _fields_ = [
        ("ret_ip", ctypes.c_uint16),
        ("prev_fp", ctypes.c_uint16),
    ]


class VmBlock(ctypes.Structure):
    _fields_ = [
        ("addr", ctypes.c_uint16),
        ("size", ctypes.c_uint16),
        ("live", ctypes.c_uint8),
    ]


class VmState(ctypes.Structure):
    """Opaque storage for one VM.

    The layout mirrors ``VmState`` in ``include/vm.h``. It is public so hosts
    can inspect registers, memory, the operand stack, and allocator metadata.
    Treat it as read-mostly: mutate it only through the documented functions or
    purpose-built helpers.
    """


VmDeviceRead = ctypes.CFUNCTYPE(
    ctypes.c_int,
    ctypes.c_void_p,
    ctypes.POINTER(VmState),
    ctypes.c_uint8,
    ctypes.POINTER(ctypes.c_int64),
)
VmDeviceWrite = ctypes.CFUNCTYPE(
    ctypes.c_int,
    ctypes.c_void_p,
    ctypes.POINTER(VmState),
    ctypes.c_uint8,
    ctypes.c_int64,
)


class VmDevice(ctypes.Structure):
    _fields_ = [
        ("ctx", ctypes.c_void_p),
        ("read", VmDeviceRead),
        ("write", VmDeviceWrite),
    ]


VmState._fields_ = [
    ("ip", ctypes.c_uint16),
    ("sp", ctypes.c_uint16),
    ("fp", ctypes.c_uint16),
    ("fsp", ctypes.c_uint16),
    ("hp", ctypes.c_uint16),
    ("ticks", ctypes.c_uint64),
    ("stack", ctypes.c_int64 * VM_STACK_SIZE),
    ("mem", ctypes.c_uint8 * VM_RAM_SIZE),
    ("frames", VmFrame * VM_FRAME_COUNT),
    ("blocks", VmBlock * VM_BLOCK_COUNT),
    ("block_count", ctypes.c_uint16),
    ("dev", VmDevice),
]


# ---------------------------------------------------------------- shared lib


def _library_candidates() -> list[str]:
    env = os.environ.get("LIB0XVM_PATH") or os.environ.get("OXVM_LIB")
    if env:
        return [env]

    root = Path(__file__).resolve().parents[3]
    names = ("lib0xvm.so", "lib0xvm.dylib", "lib0xvm.dll", "0xvm.dll")
    candidates: list[str] = []
    for base in (
        Path.cwd(),
        root / "build" / "bindings",
        root / "build",
        root,
        Path("/usr/local/lib"),
        Path("/usr/lib"),
    ):
        for name in names:
            candidates.append(str(base / name))

    found = ctypes.util.find_library("0xvm")
    if found:
        candidates.append(found)
    return candidates


def _load_library() -> ctypes.CDLL:
    errors: list[str] = []
    for candidate in _library_candidates():
        try:
            return ctypes.CDLL(candidate)
        except OSError as exc:
            errors.append(f"{candidate}: {exc}")
    detail = "\n".join(f"  - {line}" for line in errors)
    raise OSError(
        "could not load lib0xvm. Build it with `make bindings` or set "
        "LIB0XVM_PATH to the shared library.\n" + detail
    )


LIB: ctypes.CDLL = _load_library()

LIB.vm_init.argtypes = [ctypes.POINTER(VmState)]
LIB.vm_init.restype = None
LIB.vm_free.argtypes = [ctypes.POINTER(VmState)]
LIB.vm_free.restype = None
LIB.vm_set_device.argtypes = [ctypes.POINTER(VmState), ctypes.POINTER(VmDevice)]
LIB.vm_set_device.restype = None
LIB.vm_load_image.argtypes = [
    ctypes.POINTER(VmState),
    ctypes.POINTER(ctypes.c_uint8),
    ctypes.c_size_t,
    ctypes.c_uint16,
]
LIB.vm_load_image.restype = ctypes.c_int
LIB.vm_load_rom.argtypes = [
    ctypes.POINTER(VmState),
    ctypes.POINTER(ctypes.c_uint8),
    ctypes.c_size_t,
]
LIB.vm_load_rom.restype = ctypes.c_int
LIB.vm_step.argtypes = [ctypes.POINTER(VmState)]
LIB.vm_step.restype = ctypes.c_int
LIB.vm_run.argtypes = [ctypes.POINTER(VmState), ctypes.c_uint64]
LIB.vm_run.restype = ctypes.c_int
LIB.vm_inst_size.argtypes = [ctypes.c_uint8]
LIB.vm_inst_size.restype = ctypes.c_uint
LIB.vm_status_str.argtypes = [ctypes.c_int]
LIB.vm_status_str.restype = ctypes.c_char_p
LIB.vm_opcode_name.argtypes = [ctypes.c_uint8]
LIB.vm_opcode_name.restype = ctypes.c_char_p
LIB.vm_bits_to_f64.argtypes = [ctypes.c_int64]
LIB.vm_bits_to_f64.restype = ctypes.c_double
LIB.vm_f64_to_bits.argtypes = [ctypes.c_double]
LIB.vm_f64_to_bits.restype = ctypes.c_int64
