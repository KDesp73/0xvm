# SPDX-License-Identifier: MIT
"""Small RGBA framebuffer used by the Python host and examples."""

from __future__ import annotations

import struct
import zlib
from pathlib import Path
from typing import Callable, Optional

__all__ = ["Framebuffer"]

FrameCallback = Callable[["Framebuffer"], None]


class Framebuffer:
    """An RGBA8 framebuffer with dirty-rectangle tracking.

    ``present`` reports the union of changed pixels through :meth:`dirty_rect`
    so a window or canvas can update only the region that changed.
    """

    def __init__(self, width: int, height: int) -> None:
        if width <= 0 or height <= 0:
            raise ValueError("framebuffer dimensions must be positive")
        self.width = int(width)
        self.height = int(height)
        self.data = bytearray(self.width * self.height * 4)
        self.presented = 0
        self.on_frame: Optional[FrameCallback] = None
        self._dirty: Optional[tuple[int, int, int, int]] = (
            0,
            0,
            self.width,
            self.height,
        )

    @property
    def size(self) -> tuple[int, int]:
        return self.width, self.height

    def _mark_rect(self, x: int, y: int, w: int, h: int) -> None:
        if w <= 0 or h <= 0:
            return
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(self.width, x + w), min(self.height, y + h)
        if x0 >= x1 or y0 >= y1:
            return
        current = self._dirty
        if current is None:
            self._dirty = (x0, y0, x1, y1)
        else:
            self._dirty = (
                min(current[0], x0),
                min(current[1], y0),
                max(current[2], x1),
                max(current[3], y1),
            )

    def dirty_rect(self) -> Optional[tuple[int, int, int, int]]:
        """Return ``(x, y, w, h)`` changed since the last present, or ``None``."""
        if self._dirty is None:
            return None
        x0, y0, x1, y1 = self._dirty
        return (x0, y0, x1 - x0, y1 - y0)

    def clear(self, rgb: tuple[int, int, int] = (0, 0, 0)) -> None:
        r, g, b = (max(0, min(255, int(c))) for c in rgb)
        self.data[:] = bytes((r, g, b, 255)) * (self.width * self.height)
        self._mark_rect(0, 0, self.width, self.height)

    def fill_rect(
        self, x: int, y: int, w: int, h: int, rgb: tuple[int, int, int]
    ) -> None:
        if w <= 0 or h <= 0:
            return
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(self.width, x + w), min(self.height, y + h)
        if x0 >= x1 or y0 >= y1:
            return
        r, g, b = (max(0, min(255, int(c))) for c in rgb)
        row = bytes((r, g, b, 255)) * (x1 - x0)
        for py in range(y0, y1):
            offset = (py * self.width + x0) * 4
            self.data[offset : offset + len(row)] = row
        self._mark_rect(x0, y0, x1 - x0, y1 - y0)

    def set_pixel(self, x: int, y: int, rgb: tuple[int, int, int]) -> None:
        if x < 0 or y < 0 or x >= self.width or y >= self.height:
            return
        r, g, b = (max(0, min(255, int(c))) for c in rgb)
        offset = (y * self.width + x) * 4
        self.data[offset : offset + 4] = bytes((r, g, b, 255))
        self._mark_rect(x, y, 1, 1)

    def get_pixel(self, x: int, y: int) -> tuple[int, int, int, int]:
        if x < 0 or y < 0 or x >= self.width or y >= self.height:
            raise IndexError("pixel outside framebuffer")
        offset = (y * self.width + x) * 4
        return tuple(self.data[offset : offset + 4])  # type: ignore[return-value]

    def present(self) -> None:
        self.presented += 1
        if self.on_frame is not None:
            self.on_frame(self)
        self._dirty = None

    def as_rgba(self) -> bytes:
        return bytes(self.data)

    def as_rgb(self) -> bytes:
        out = bytearray(self.width * self.height * 3)
        for i in range(0, len(self.data), 4):
            j = (i // 4) * 3
            out[j : j + 3] = self.data[i : i + 3]
        return bytes(out)

    def to_ppm(self, path: str | Path) -> None:
        """Write a binary PPM (P6) image. No third-party packages needed."""
        header = f"P6\n{self.width} {self.height}\n255\n".encode("ascii")
        Path(path).write_bytes(header + self.as_rgb())

    def to_png(self, path: str | Path) -> None:
        """Write a PNG image using only the standard library."""

        def chunk(kind: bytes, payload: bytes) -> bytes:
            return (
                struct.pack(">I", len(payload))
                + kind
                + payload
                + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)
            )

        raw = bytearray()
        stride = self.width * 4
        for y in range(self.height):
            raw.append(0)  # filter type: none
            start = y * stride
            raw.extend(self.data[start : start + stride])

        png = b"\x89PNG\r\n\x1a\n"
        png += chunk(b"IHDR", struct.pack(">IIBBBBB", self.width, self.height, 8, 6, 0, 0, 0))
        png += chunk(b"IDAT", zlib.compress(bytes(raw), 9))
        png += chunk(b"IEND", b"")
        Path(path).write_bytes(png)
