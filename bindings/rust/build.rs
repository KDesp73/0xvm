// SPDX-License-Identifier: MIT
//! Build lib0xvm's VM core for the Rust binding.
//!
//! By default this compiles `src/vm.c` into `OUT_DIR` so the crate is
//! self-contained. Set `LIB0XVM_DIR` to link a prebuilt `lib0xvm` instead.

use std::env;
use std::path::{Path, PathBuf};
use std::process::Command;

fn target_is_windows() -> bool {
    env::var("CARGO_CFG_TARGET_FAMILY")
        .map(|family| family.split(',').any(|part| part == "windows"))
        .unwrap_or_else(|_| cfg!(windows))
}

fn main() {
    let windows = target_is_windows();
    println!("cargo:rerun-if-changed=../../../src/vm.c");
    println!("cargo:rerun-if-changed=../../../include/vm.h");
    println!("cargo:rerun-if-env-changed=LIB0XVM_DIR");
    println!("cargo:rerun-if-env-changed=CC");
    println!("cargo:rerun-if-env-changed=AR");

    if let Ok(dir) = env::var("LIB0XVM_DIR") {
        println!("cargo:rustc-link-search=native={dir}");
        println!("cargo:rustc-link-lib=static=0xvm");
        if !windows {
            println!("cargo:rustc-link-lib=m");
        }
        return;
    }

    let manifest = PathBuf::from(env::var("CARGO_MANIFEST_DIR").unwrap());
    let root = manifest
        .parent()
        .and_then(Path::parent)
        .expect("bindings/rust must live under the repository root");
    let out = PathBuf::from(env::var("OUT_DIR").unwrap());
    let include = root.join("include");
    let source = root.join("src").join("vm.c");

    let cc = env::var("CC").unwrap_or_else(|_| "cc".to_string());
    let ar = env::var("AR").unwrap_or_else(|_| "ar".to_string());
    let object = out.join("vm.o");

    let mut command = Command::new(&cc);
    command
        .arg("-O2")
        .arg("-std=c11")
        .arg("-I")
        .arg(&include)
        .arg("-c")
        .arg(&source)
        .arg("-o")
        .arg(&object);
    if !windows {
        command.arg("-fPIC");
    }
    let status = command
        .status()
        .unwrap_or_else(|err| panic!("failed to run C compiler {cc:?}: {err}"));
    assert!(
        status.success(),
        "C compiler failed for {}",
        source.display()
    );

    let archive = out.join("lib0xvm_binding.a");
    let status = Command::new(&ar)
        .arg("rcs")
        .arg(&archive)
        .arg(&object)
        .status()
        .unwrap_or_else(|err| panic!("failed to run archiver {ar:?}: {err}"));
    assert!(
        status.success(),
        "archiver failed for {}",
        archive.display()
    );

    println!("cargo:rustc-link-search=native={}", out.display());
    println!("cargo:rustc-link-lib=static=0xvm_binding");
    if !windows {
        println!("cargo:rustc-link-lib=m");
    }
}
