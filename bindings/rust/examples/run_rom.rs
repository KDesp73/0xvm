// SPDX-License-Identifier: MIT
//! Run a ROM and print its Console output.
//!
//! ```sh
//! cargo run --example run_rom -- ../../build/conformance-v2.rom
//! cargo run --example run_rom -- ../../build/conformance-v2.rom \
//!   --steps 2000000 --input $'B-7\nhey\n'
//! ```

use std::env;
use std::fs;
use std::process::ExitCode;

use zeroxvm::{Host, Vm};

fn main() -> ExitCode {
    let mut rom_path = None;
    let mut max_steps = 0u64;
    let mut input: Option<String> = None;

    let mut args = env::args().skip(1);
    while let Some(arg) = args.next() {
        match arg.as_str() {
            "--steps" => {
                let Some(value) = args.next() else {
                    eprintln!("error: --steps needs a value");
                    return ExitCode::from(2);
                };
                match value.parse::<u64>() {
                    Ok(parsed) => max_steps = parsed,
                    Err(_) => {
                        eprintln!("error: invalid step count: {value}");
                        return ExitCode::from(2);
                    }
                }
            }
            "--input" => {
                let Some(value) = args.next() else {
                    eprintln!("error: --input needs a value");
                    return ExitCode::from(2);
                };
                input = Some(value);
            }
            "--help" | "-h" => {
                eprintln!("usage: run_rom <rom> [--steps N] [--input TEXT]");
                return ExitCode::SUCCESS;
            }
            _ if rom_path.is_none() => rom_path = Some(arg),
            _ => {
                eprintln!("error: unknown argument: {arg}");
                return ExitCode::from(2);
            }
        }
    }

    let Some(path) = rom_path else {
        eprintln!("usage: run_rom <rom> [--steps N] [--input TEXT]");
        return ExitCode::from(2);
    };

    let rom = match fs::read(&path) {
        Ok(bytes) => bytes,
        Err(err) => {
            eprintln!("error: {path}: {err}");
            return ExitCode::from(2);
        }
    };

    let mut vm = Vm::with_host(Host::default());
    if let Err(status) = vm.load_rom(&rom) {
        eprintln!("error: could not load {path}: {status}");
        return ExitCode::FAILURE;
    }
    if let Some(text) = input {
        vm.host_mut().feed_input(text.as_bytes());
    }

    let status = vm.run(max_steps);
    print!("{}", vm.host().console_text());
    eprintln!(
        "[{status}] ticks={} ip=0x{:04X} sp={}",
        vm.ticks(),
        vm.ip(),
        vm.sp()
    );
    if let Some(screen) = vm.host().screen() {
        if screen.framebuffer.presented > 0 {
            eprintln!(
                "[screen] {}x{} frames={}",
                screen.width(),
                screen.height(),
                screen.framebuffer.presented
            );
        }
    }
    if status.is_error() {
        ExitCode::FAILURE
    } else {
        ExitCode::SUCCESS
    }
}
