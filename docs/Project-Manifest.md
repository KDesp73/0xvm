# Project manifest

`0xvm.toml` is the project-level manifest for 0xvm. It records project identity,
lists buildable ROM targets, names common tasks, and describes which files each
task or target watches. Make remains the build engine; the manifest does not
replace `make all` or `make test`.

The companion tool is `scripts/0xbuild`. It needs Python 3.11+ for `tomllib`
and has no third-party dependencies.

## Commands

```sh
./scripts/0xbuild check                 # validate 0xvm.toml
./scripts/0xbuild list                  # list tasks and ROM targets
./scripts/0xbuild build                 # build every ROM target
./scripts/0xbuild build boot snake      # build selected ROM targets
./scripts/0xbuild run test              # run a task
./scripts/0xbuild watch test            # run a task and rerun it on changes
./scripts/0xbuild watch rom:snake       # watch a single ROM target
```

Make helpers:

```sh
make manifest-check                     # validate manifest and tool tests
make manifest-list                      # list manifest contents
make watch                              # watch the default `test` task
make watch WATCH_TARGET=rom:snake
make watch WATCH_TARGET=test
```

Extra arguments after a task are forwarded:

```sh
./scripts/0xbuild run test -- type=RELEASE
./scripts/0xbuild watch test -- type=RELEASE
```

## Schema

### `[manifest]`

| Field | Type | Meaning |
| --- | --- | --- |
| `version` | integer | Schema version. Currently `1`. |

### `[project]`

| Field | Type | Meaning |
| --- | --- | --- |
| `name` | string | Project name. |
| `version` | string | Project version. |
| `abi` | integer | VM ABI version targeted by the project. |
| `license` | string | SPDX license identifier. |
| `description` | string | Short description. |
| `repository` | string | Source repository URL. |

### `[build]`

| Field | Type | Meaning |
| --- | --- | --- |
| `build_dir` | string | Directory for generated files. ROM outputs must live here. |
| `assembler` | string | Path to `0xasm`, relative to the manifest. |
| `assembler_target` | string | Make target used to build `0xasm` when missing. |
| `lua_compiler` | array of strings | Command that compiles Lua source to 0xasm. |
| `lua_pythonpath` | string | Optional source directory prepended to `PYTHONPATH` for the Lua compiler. |

### `[[roms]]`

Each entry describes one ROM target. Names must be unique and use letters,
digits, `-`, or `_`.

| Field | Type | Meaning |
| --- | --- | --- |
| `name` | string | Build target name. |
| `type` | string | `asm` or `lua`. |
| `source` | string | Existing source file, relative to the manifest. |
| `output` | string | ROM output path inside `build_dir`. |
| `include_dirs` | array of strings | Existing directories passed to `0xasm` with `-I`. |
| `watch` | array of strings | Extra paths or globs to watch. |
| `intermediate` | string | For `lua` targets, generated 0xasm path inside `build_dir`. |
| `map` | string | Optional Lua source-map path inside `build_dir`. |

For `asm` targets, `0xbuild` runs `0xasm` directly. For `lua` targets, it first
runs the configured Lua compiler with `-o` and optional `-m`, then assembles the
generated 0xasm.

### `[tasks]`

Each task has a command and optional watch paths:

```toml
[tasks.test]
description = "Build and run the test app and conformance checks"
command = ["make", "test"]
watch = ["src", "tests", "stdlib", "Makefile", "0xvm.toml"]
```

`command` must be a non-empty array of strings. It is executed directly with
`subprocess`, not through a shell. Task names cannot be `check`, `list`,
`build`, `run`, or `watch`, because those are `0xbuild` commands.

### `[watch]`

| Field | Type | Meaning |
| --- | --- | --- |
| `poll_ms` | integer | Polling interval. |
| `debounce_ms` | integer | Quiet period before rerunning. |
| `ignore` | array of strings | Relative paths or globs to skip. |

Watch mode snapshots file size and mtime, waits for a quiet period after a
change, then reruns the selected task or ROM build. If a command fails, watch
mode keeps running so fixes can be applied without restarting it. Generated
files under `build/` are ignored by default, so builds do not trigger rebuilds.

## Path rules

All manifest paths are relative to the directory containing `0xvm.toml`.

- Absolute paths are rejected.
- `..` components are rejected.
- ROM `source` files and `include_dirs` must exist when the manifest is loaded.
- ROM `output`, `intermediate`, and `map` paths must be inside `build_dir`.
- Watch paths may be files, directories, or globs; they do not need to exist.
- Ignore patterns are matched against manifest-relative POSIX-style paths.

## Scope

This manifest covers project identity, ROM targets, tasks, and watching.
Dependency resolution, lockfiles, and a stdlib/ROM registry are intentionally
left to the separate **Packages** milestone.
