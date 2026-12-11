# SPDX-License-Identifier: MIT
"""Tests for the Python embedding binding.

Run with ``make python-binding-check`` or:

    python3 -m unittest discover -s bindings/python/tests -v
"""

from __future__ import annotations

import struct
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from zeroxvm import (  # noqa: E402
    VM_CONSOLE_GETC,
    VM_CONSOLE_PUTC,
    VM_IMAGE_START,
    VM_SCREEN_BLIT,
    VM_SCREEN_CLEAR,
    VM_SCREEN_COLOR,
    VM_SCREEN_DRAW,
    VM_SCREEN_FILL,
    VM_SCREEN_PALETTE,
    VM_SCREEN_PIXEL,
    VM_SCREEN_SRC,
    VM_SCREEN_STRIDE,
    VM_SCREEN_TRANSPARENT,
    Vm,
    VmError,
    VmStatus,
)

OP_HALT = 0x00
OP_PUSH = 0x02
OP_DEI = 0x80
OP_DEO = 0x81


def push(value: int) -> bytes:
    return bytes((OP_PUSH,)) + (value & 0xFFFFFFFFFFFFFFFF).to_bytes(8, "big")


def deo(port: int, value: int) -> bytes:
    return push(value) + bytes((OP_DEO, port))


def dei(port: int) -> bytes:
    return bytes((OP_DEI, port))


def make_rom(payload: bytes, entry: int = VM_IMAGE_START) -> bytes:
    header = struct.pack(
        ">4sBBHHHI",
        b"VMIM",
        2,
        0,
        0,
        len(payload),
        entry,
        0,
    )
    assert len(header) == 16
    return header + payload


class VmTests(unittest.TestCase):
    def test_load_image_and_run(self) -> None:
        payload = (
            push(ord("H"))
            + bytes((OP_DEO, VM_CONSOLE_PUTC))
            + push(ord("i"))
            + bytes((OP_DEO, VM_CONSOLE_PUTC))
            + bytes((OP_HALT,))
        )
        with Vm(screen=False, controller=False, timer=False) as vm:
            vm.load_image(payload)
            self.assertEqual(vm.run(), VmStatus.VM_HALTED)
            self.assertEqual(vm.host.console.text, "Hi")
            self.assertEqual(vm.ticks, 5)
            self.assertEqual(vm.sp, 0)

    def test_load_rom(self) -> None:
        rom = make_rom(deo(VM_CONSOLE_PUTC, ord("A")) + bytes((OP_HALT,)))
        with Vm(screen=False) as vm:
            self.assertEqual(vm.load_rom(rom), VmStatus.VM_OK)
            self.assertEqual(vm.run(), VmStatus.VM_HALTED)
            self.assertEqual(vm.host.console.text, "A")

    def test_bad_rom_raises(self) -> None:
        with Vm(screen=False) as vm:
            with self.assertRaises(VmError):
                vm.load_rom(b"not a rom")

    def test_console_input(self) -> None:
        payload = (
            dei(VM_CONSOLE_GETC)
            + bytes((OP_DEO, VM_CONSOLE_PUTC))
            + bytes((OP_HALT,))
        )
        with Vm(screen=False) as vm:
            vm.host.console.feed_input("Z")
            vm.load_image(payload)
            self.assertEqual(vm.run(), VmStatus.VM_HALTED)
            self.assertEqual(vm.host.console.text, "Z")

    def test_screen_ports(self) -> None:
        packed = (1 << 16) | 2
        payload = (
            deo(VM_SCREEN_COLOR, 0xFF0000)
            + deo(VM_SCREEN_CLEAR, 0)
            + deo(VM_SCREEN_PIXEL, packed)
            + deo(VM_SCREEN_DRAW, 0)
            + bytes((OP_HALT,))
        )
        with Vm(width=8, height=8) as vm:
            vm.load_image(payload)
            self.assertEqual(vm.run(), VmStatus.VM_HALTED)
            screen = vm.host.screen
            assert screen is not None
            fb = screen.framebuffer
            self.assertEqual(fb.get_pixel(1, 2), (255, 0, 0, 255))
            self.assertEqual(fb.get_pixel(7, 7), (255, 0, 0, 255))
            self.assertEqual(fb.presented, 1)

    def test_screen_blitter(self) -> None:
        rect = lambda x, y, w, h: (x << 48) | (y << 32) | (w << 16) | h
        payload = (
            deo(VM_SCREEN_PALETTE, (1 << 24) | 0x00FF00)
            + deo(VM_SCREEN_PALETTE, (2 << 24) | 0x0000FF)
            + deo(VM_SCREEN_COLOR, 0xFF0000)
            + deo(VM_SCREEN_FILL, rect(0, 0, 2, 1))
            + deo(VM_SCREEN_SRC, 0x300)
            + deo(VM_SCREEN_STRIDE, 2)
            + deo(VM_SCREEN_BLIT, rect(2, 0, 2, 2))
            + deo(VM_SCREEN_DRAW, 0)
            + bytes((OP_HALT,))
        )
        with Vm(width=8, height=8) as vm:
            vm.load_image(payload)
            vm.write_memory(
                0x300,
                bytes((1, 2, VM_SCREEN_TRANSPARENT, 1)),
            )
            self.assertEqual(vm.run(), VmStatus.VM_HALTED)
            screen = vm.host.screen
            assert screen is not None
            fb = screen.framebuffer
            self.assertEqual(fb.get_pixel(0, 0), (255, 0, 0, 255))
            self.assertEqual(fb.get_pixel(1, 0), (255, 0, 0, 255))
            self.assertEqual(fb.get_pixel(2, 0), (0, 255, 0, 255))
            self.assertEqual(fb.get_pixel(3, 0), (0, 0, 255, 255))
            self.assertEqual(fb.get_pixel(2, 1), (0, 0, 0, 0))
            self.assertEqual(fb.get_pixel(3, 1), (0, 255, 0, 255))
            self.assertEqual(fb.presented, 1)

    def test_memory_helpers(self) -> None:
        with Vm(screen=False) as vm:
            vm.write_memory(0x100, b"\x01\x02\x03")
            self.assertEqual(vm.read_memory(0x100, 3), b"\x01\x02\x03")
            with self.assertRaises(ValueError):
                vm.read_memory(0xFFFF, 2)

    def test_boot_rom_if_present(self) -> None:
        boot = ROOT / "build" / "boot.rom"
        if not boot.exists():
            self.skipTest("build/boot.rom not built")
        with Vm() as vm:
            vm.load_rom(boot)
            vm.run(2_000_000)
            self.assertGreater(vm.ticks, 0)
            self.assertIn(vm.status_name, {"VM_OK", "VM_HALTED"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
