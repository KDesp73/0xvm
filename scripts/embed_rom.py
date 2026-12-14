#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Generate a C header that embeds a VMIM ROM as a byte array."""

import sys
from pathlib import Path


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(f"usage: {argv[0]} ROM OUTPUT", file=sys.stderr)
        return 2

    rom_path = Path(argv[1])
    out_path = Path(argv[2])
    data = rom_path.read_bytes()

    lines = [
        "// SPDX-License-Identifier: MIT",
        f"/* Generated from {rom_path} by scripts/embed_rom.py; do not edit. */",
        "#ifndef BAKED_BOOT_ROM_H",
        "#define BAKED_BOOT_ROM_H",
        "",
        "#include <stddef.h>",
        "",
        f"#define BOOT_ROM_LEN {len(data)}u",
        "static const unsigned char BOOT_ROM[BOOT_ROM_LEN] = {",
    ]
    for offset in range(0, len(data), 16):
        row = ", ".join(f"0x{byte:02X}" for byte in data[offset:offset + 16])
        lines.append(f"    {row},")
    lines.extend([
        "};",
        "",
        "#endif /* BAKED_BOOT_ROM_H */",
        "",
    ])

    out_path.write_text("\n".join(lines), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
