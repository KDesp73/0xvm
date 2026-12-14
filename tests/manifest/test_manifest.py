# SPDX-License-Identifier: MIT
"""Tests for the 0xvm.toml parser, validator, and 0xbuild CLI."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "0xbuild"

LOADER = importlib.machinery.SourceFileLoader("oxbuild_manifest", str(SCRIPT))
SPEC = importlib.util.spec_from_loader(LOADER.name, LOADER)
oxbuild = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = oxbuild
LOADER.exec_module(oxbuild)

BASE_MANIFEST = """\
[manifest]
version = 1

[project]
name = "fixture"
version = "0.1.0"
abi = 2
license = "MIT"
description = "Fixture project"
repository = "https://example.invalid/fixture"

[build]
build_dir = "build"
assembler = "build/0xasm"
assembler_target = "build/0xasm"
lua_compiler = ["python3", "-m", "luac"]

[watch]
poll_ms = 10
debounce_ms = 10
ignore = ["build/**"]

[[roms]]
name = "demo"
type = "asm"
source = "main.asm"
output = "build/demo.rom"

[tasks.test]
description = "Fixture task"
command = ["make", "test"]
watch = ["src"]
"""


class ManifestTest(unittest.TestCase):
    def write_manifest(self, root: Path, text: str = BASE_MANIFEST) -> Path:
        (root / "main.asm").write_text("HALT\n", encoding="utf-8")
        (root / "src").mkdir(exist_ok=True)
        (root / "src" / "main.c").write_text("int main(void) { return 0; }\n", encoding="utf-8")
        path = root / "0xvm.toml"
        path.write_text(text, encoding="utf-8")
        return path

    def test_root_manifest_is_valid(self) -> None:
        manifest = oxbuild.load_manifest(ROOT / "0xvm.toml")
        self.assertEqual(manifest.data["project"]["name"], "0xvm")
        self.assertEqual(manifest.data["build"]["lua_pythonpath"], "luac/src")
        self.assertIn("boot", [rom["name"] for rom in manifest.data["roms"]])
        self.assertIn("test", manifest.data["tasks"])

    def test_check_cli(self) -> None:
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--manifest", str(ROOT / "0xvm.toml"), "check"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("0xvm.toml: ok", result.stdout)

    def test_list_cli(self) -> None:
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--manifest", str(ROOT / "0xvm.toml"), "list"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("test", result.stdout)
        self.assertIn("boot (asm)", result.stdout)

    def test_rejects_unknown_schema_version(self) -> None:
        text = BASE_MANIFEST.replace("[manifest]\nversion = 1", "[manifest]\nversion = 2", 1)
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write_manifest(Path(tmp), text)
            with self.assertRaisesRegex(oxbuild.ManifestError, "manifest.version"):
                oxbuild.load_manifest(path)

    def test_rejects_duplicate_rom_names(self) -> None:
        extra = """\
[[roms]]
name = "demo"
type = "asm"
source = "main.asm"
output = "build/demo2.rom"

"""
        text = BASE_MANIFEST.replace("[tasks.test]", extra + "[tasks.test]")
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write_manifest(Path(tmp), text)
            with self.assertRaisesRegex(oxbuild.ManifestError, "duplicate ROM target"):
                oxbuild.load_manifest(path)

    def test_rejects_string_task_command(self) -> None:
        text = BASE_MANIFEST.replace('command = ["make", "test"]', 'command = "make test"')
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write_manifest(Path(tmp), text)
            with self.assertRaisesRegex(oxbuild.ManifestError, "tasks.test.command"):
                oxbuild.load_manifest(path)

    def test_rejects_reserved_task_name(self) -> None:
        text = BASE_MANIFEST.replace("[tasks.test]", "[tasks.build]")
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write_manifest(Path(tmp), text)
            with self.assertRaisesRegex(oxbuild.ManifestError, "reserved"):
                oxbuild.load_manifest(path)

    def test_rejects_missing_lua_pythonpath(self) -> None:
        text = BASE_MANIFEST.replace(
            'lua_compiler = ["python3", "-m", "luac"]',
            'lua_compiler = ["python3", "-m", "luac"]\nlua_pythonpath = "missing"',
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write_manifest(Path(tmp), text)
            with self.assertRaisesRegex(oxbuild.ManifestError, "build.lua_pythonpath"):
                oxbuild.load_manifest(path)

    def test_rejects_path_outside_manifest(self) -> None:
        text = BASE_MANIFEST.replace('source = "main.asm"', 'source = "../main.asm"')
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write_manifest(Path(tmp), text)
            with self.assertRaisesRegex(oxbuild.ManifestError, "roms\\[0\\].source"):
                oxbuild.load_manifest(path)

    def test_rejects_output_outside_build_dir(self) -> None:
        text = BASE_MANIFEST.replace('output = "build/demo.rom"', 'output = "demo.rom"')
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write_manifest(Path(tmp), text)
            with self.assertRaisesRegex(oxbuild.ManifestError, "must be inside build"):
                oxbuild.load_manifest(path)

    def test_watch_snapshot_detects_changes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "src").mkdir()
            source = root / "src" / "main.c"
            source.write_text("a\n", encoding="utf-8")

            before = oxbuild.watch_snapshot(root, ["src"], ["build/**"])
            source.write_text("changed contents\n", encoding="utf-8")
            after = oxbuild.watch_snapshot(root, ["src"], ["build/**"])

            self.assertIn("src/main.c", oxbuild._changed_paths(before, after))

    def test_watch_snapshot_honours_ignore_patterns(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "build").mkdir()
            (root / "build" / "out.o").write_text("x", encoding="utf-8")
            (root / "src").mkdir()
            (root / "src" / "main.c").write_text("x", encoding="utf-8")

            snapshot = oxbuild.watch_snapshot(root, ["build", "src"], ["build/**"])
            self.assertNotIn("build/out.o", snapshot)
            self.assertIn("src/main.c", snapshot)


if __name__ == "__main__":
    unittest.main()
