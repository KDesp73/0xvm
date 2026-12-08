#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Capture the last presented 0xvm Screen frame as a PNG or PPM image.

Usage:
    python3 bindings/python/examples/capture_frame.py build/boot.rom out.png
    python3 bindings/python/examples/capture_frame.py build/snake.rom out.ppm \
        --steps 4000000 --width 320 --height 240
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from zeroxvm import Vm  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rom", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--steps", type=int, default=1_000_000)
    parser.add_argument("--width", type=int, default=320)
    parser.add_argument("--height", type=int, default=240)
    parser.add_argument("--input", default="")
    args = parser.parse_args()

    with Vm(width=args.width, height=args.height) as vm:
        vm.load_rom(args.rom)
        vm.host.console.feed_input(args.input)
        status = vm.run(args.steps)
        screen = vm.host.screen
        assert screen is not None
        fb = screen.framebuffer
        if fb.presented == 0:
            print(
                f"warning: ROM presented no frames ({Vm.status_str(status)})",
                file=sys.stderr,
            )
        if args.output.suffix.lower() == ".ppm":
            fb.to_ppm(args.output)
        else:
            fb.to_png(args.output)
        print(
            f"wrote {args.output} ({fb.width}x{fb.height}, "
            f"frames={fb.presented}, {Vm.status_str(status)})",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
