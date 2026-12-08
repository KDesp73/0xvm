# SPDX-License-Identifier: MIT
"""High-level Python wrapper around a ``VmState``."""

from __future__ import annotations

import ctypes
from pathlib import Path
from typing import Iterable, Optional, Union

from ._ffi import (
    LIB,
    VM_IMAGE_MAX,
    VM_IMAGE_START,
    VM_RAM_SIZE,
    VmState,
    VmStatus,
)
from .host import Host

__all__ = ["Vm", "VmError"]

RomSource = Union[str, Path, bytes, bytearray, memoryview]


class VmError(RuntimeError):
    """Raised when a ROM/image cannot be loaded."""

    def __init__(self, status: VmStatus) -> None:
        self.status = status
        super().__init__(f"{status.name}: {LIB.vm_status_str(int(status)).decode()}")


class Vm:
    """Owns one 0xvm machine and its default host devices.

    Example::

        from zeroxvm import Vm, VmStatus

        with Vm() as vm:
            vm.load_rom("build/snake.rom")
            status = vm.run(2_000_000)
            print(vm.host.console.text)

    The VM itself is a plain ``VmState``; use :attr:`state` when you need direct
    register/RAM/stack access. The high-level helpers below cover the common
    embedding cases.
    """

    def __init__(
        self,
        *,
        width: int = 320,
        height: int = 240,
        screen: bool = True,
        controller: bool = True,
        timer: bool = True,
        host: Optional[Host] = None,
        eof: int = 0,
    ) -> None:
        self._state = VmState()
        self._status = VmStatus.VM_OK
        self._closed = False
        self.host = host or Host(
            width,
            height,
            screen=screen,
            controller=controller,
            timer=timer,
            eof=eof,
        )
        LIB.vm_init(ctypes.byref(self._state))
        LIB.vm_set_device(ctypes.byref(self._state), ctypes.byref(self.host.device))

    # ------------------------------------------------------------- lifecycle

    def __enter__(self) -> "Vm":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def close(self) -> None:
        if not self._closed:
            LIB.vm_free(ctypes.byref(self._state))
            self._closed = True

    def reset(self) -> None:
        """Reset registers, RAM, stack, heap, and transient host I/O state."""
        self._ensure_open()
        LIB.vm_free(ctypes.byref(self._state))
        self.host.reset_runtime()
        self._status = VmStatus.VM_OK

    def set_host(self, host: Host) -> None:
        """Install a different host without resetting the machine."""
        self._ensure_open()
        self.host = host
        LIB.vm_set_device(ctypes.byref(self._state), ctypes.byref(host.device))

    # ---------------------------------------------------------------- loading

    def load_rom(self, rom: RomSource) -> VmStatus:
        """Load a complete ``VMIM`` ROM. Returns ``VM_OK`` or raises VmError."""
        self._ensure_open()
        if isinstance(rom, (str, Path)):
            data = Path(rom).read_bytes()
        else:
            data = bytes(rom)
        if not data:
            raise VmError(VmStatus.VM_ERR_BAD_IP)
        buf = (ctypes.c_uint8 * len(data)).from_buffer_copy(data)
        status = VmStatus(LIB.vm_load_rom(ctypes.byref(self._state), buf, len(data)))
        if status != VmStatus.VM_OK:
            raise VmError(status)
        self._status = status
        return status

    def load_image(self, payload: RomSource, entry: int = VM_IMAGE_START) -> VmStatus:
        """Load a bare payload at ``VM_IMAGE_START`` (no ROM header)."""
        self._ensure_open()
        if isinstance(payload, (str, Path)):
            data = Path(payload).read_bytes()
        else:
            data = bytes(payload)
        if not data or len(data) > VM_IMAGE_MAX:
            raise VmError(VmStatus.VM_ERR_BAD_IP)
        buf = (ctypes.c_uint8 * len(data)).from_buffer_copy(data)
        status = VmStatus(
            LIB.vm_load_image(ctypes.byref(self._state), buf, len(data), entry & 0xFFFF)
        )
        if status != VmStatus.VM_OK:
            raise VmError(status)
        self._status = status
        return status

    # -------------------------------------------------------------- execution

    def step(self) -> VmStatus:
        self._ensure_open()
        self._status = VmStatus(LIB.vm_step(ctypes.byref(self._state)))
        return self._status

    def run(self, max_steps: int = 0) -> VmStatus:
        """Run until halt/error, or for at most ``max_steps`` instructions.

        ``max_steps=0`` means no limit. Exhausting a nonzero budget returns
        ``VM_OK`` and the caller can resume later.
        """
        self._ensure_open()
        if max_steps < 0:
            raise ValueError("max_steps must be >= 0")
        self._status = VmStatus(
            LIB.vm_run(ctypes.byref(self._state), ctypes.c_uint64(max_steps))
        )
        return self._status

    # ---------------------------------------------------------------- queries

    @property
    def state(self) -> VmState:
        """The raw ``VmState``. Treat its internals as read-mostly."""
        return self._state

    @property
    def status(self) -> VmStatus:
        return self._status

    @property
    def status_name(self) -> str:
        return LIB.vm_status_str(int(self._status)).decode()

    @property
    def halted(self) -> bool:
        return self._status == VmStatus.VM_HALTED

    @property
    def ticks(self) -> int:
        return int(self._state.ticks)

    @property
    def ip(self) -> int:
        return int(self._state.ip)

    @property
    def sp(self) -> int:
        return int(self._state.sp)

    @property
    def fp(self) -> int:
        return int(self._state.fp)

    @property
    def fsp(self) -> int:
        return int(self._state.fsp)

    @property
    def hp(self) -> int:
        return int(self._state.hp)

    @property
    def stack(self) -> list[int]:
        return list(self._state.stack[: self._state.sp])

    @property
    def memory(self) -> memoryview:
        return memoryview(self._state.mem)

    def read_memory(self, addr: int, length: int) -> bytes:
        if addr < 0 or length < 0 or addr + length > VM_RAM_SIZE:
            raise ValueError("memory range outside RAM")
        return bytes(self._state.mem[addr : addr + length])

    def write_memory(self, addr: int, data: Iterable[int] | bytes | bytearray) -> None:
        payload = bytes(data)
        if addr < 0 or addr + len(payload) > VM_RAM_SIZE:
            raise ValueError("memory range outside RAM")
        self._state.mem[addr : addr + len(payload)] = payload

    # ----------------------------------------------------------------- helpers

    def _ensure_open(self) -> None:
        if self._closed:
            raise RuntimeError("Vm is closed")

    @staticmethod
    def status_str(status: VmStatus) -> str:
        return LIB.vm_status_str(int(status)).decode()
