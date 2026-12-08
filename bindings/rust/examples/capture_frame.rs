// SPDX-License-Identifier: MIT
//! Run a graphical ROM for a bounded slice and save the last frame as a PPM.
//!
//! ```sh
//! cargo run --example capture_frame -- ../../build/snake.rom frame.ppm 4000000
//! ```

use std::env;
use std::fs;
use std::process::ExitCode;

use zeroxvm::{Host, Vm};

fn main() -> ExitCode {
    let mut args = env::args().skip(1);
    let (Some(path), Some(output)) = (args.next(), args.next()) else {
        eprintln!("usage: capture_frame <rom> <out.ppm> [max-steps]");
        return ExitCode::from(2);
    };
    let max_steps = args
        .next()
        .and_then(|value| value.parse::<u64>().ok())
        .unwrap_or(1_000_000);

    let rom = match fs::read(&path) {
        Ok(bytes) => bytes,
        Err(err) => {
            eprintln!("error: {path}: {err}");
            return ExitCode::from(2);
        }
    };

    let mut vm = Vm::with_host(Host::new(320, 240));
    if let Err(status) = vm.load_rom(&rom) {
        eprintln!("error: could not load {path}: {status}");
        return ExitCode::FAILURE;
    }
    let status = vm.run(max_steps);
    let Some(screen) = vm.host().screen() else {
        eprintln!("error: screen device disabled");
        return ExitCode::FAILURE;
    };
    if screen.framebuffer.presented == 0 {
        eprintln!("warning: ROM presented no frames ({status})");
    }
    if let Err(err) = screen.framebuffer.to_ppm(&output) {
        eprintln!("error: could not write {output}: {err}");
        return ExitCode::FAILURE;
    }
    eprintln!(
        "wrote {output} ({}x{}, frames={}, {status})",
        screen.width(),
        screen.height(),
        screen.framebuffer.presented
    );
    ExitCode::SUCCESS
}
