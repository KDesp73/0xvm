#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Run a 0xvm ROM from a Python application.

Usage:
    python3 bindings/python/examples/run_rom.py build/conformance-v2.rom
    python3 bindings/python/examples/run_rom.py build/snake.rom --steps 2000000
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Allow running this file directly from a source checkout.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from zeroxvm import Vm, VmStatus  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rom", type=Path, help="path to a .rom file")
    parser.add_argument(
        "--steps",
        type=int,
        default=0,
        help="maximum instructions (0 = run until halt)",
    )
    parser.add_argument(
        "--input",
        default="",
        help="text to queue for Console input",
    )
    args = parser.parse_args()

    with Vm() as vm:
        try:
            vm.load_rom(args.rom)
        except OSError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        vm.host.console.feed_input(args.input)

        status = vm.run(args.steps)
        text = vm.host.console.text
        if text:
            sys.stdout.write(text)
        print(
            f"[{Vm.status_str(status)}] ticks={vm.ticks} ip=0x{vm.ip:04X} sp={vm.sp}",
            file=sys.stderr,
        )
        if vm.host.screen is not None and vm.host.screen.framebuffer.presented:
            fb = vm.host.screen.framebuffer
            print(
                f"[screen] {fb.width}x{fb.height} frames={fb.presented}",
                file=sys.stderr,
            )
        return 0 if status in (VmStatus.VM_OK, VmStatus.VM_HALTED) else 1


if __name__ == "__main__":
    raise SystemExit(main())
