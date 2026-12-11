// SPDX-License-Identifier: MIT
//! Rust embedding API for the 0xvm stack VM.
//!
//! ```
//! use zeroxvm::{Host, Status, Vm};
//!
//! let mut vm = Vm::with_host(Host::console_only());
//! vm.host_mut().feed_input(b"42\n");
//! // vm.load_rom(&std::fs::read("build/program.rom")?)?;
//! // let status = vm.run(0);
//! ```
//!
//! The crate compiles the VM core from the repository (`src/vm.c`) in its build
//! script. Set `LIB0XVM_DIR` to link a prebuilt `lib0xvm` instead. The raw FFI
//! surface is available as [`sys`].

use std::collections::VecDeque;
use std::fmt;
use std::os::raw::{c_int, c_void};
use std::path::Path;
use std::time::Instant;

pub mod sys;

use sys::*;

/// VM execution status, mirroring `VmStatus` from `include/vm.h`.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[repr(i32)]
pub enum Status {
    Ok = sys::VM_OK,
    Halted = sys::VM_HALTED,
    BadIp = sys::VM_ERR_BAD_IP,
    BadOp = sys::VM_ERR_BAD_OP,
    StackOverflow = sys::VM_ERR_STACK_OVERFLOW,
    StackUnderflow = sys::VM_ERR_STACK_UNDERFLOW,
    HeapOverflow = sys::VM_ERR_HEAP_OVERFLOW,
    BadAddr = sys::VM_ERR_BAD_ADDR,
    DivZero = sys::VM_ERR_DIV_ZERO,
    Io = sys::VM_ERR_IO,
    BadFrame = sys::VM_ERR_BAD_FRAME,
    BadLocal = sys::VM_ERR_BAD_LOCAL,
}

impl Status {
    pub fn from_raw(raw: i32) -> Self {
        match raw {
            sys::VM_OK => Status::Ok,
            sys::VM_HALTED => Status::Halted,
            sys::VM_ERR_BAD_IP => Status::BadIp,
            sys::VM_ERR_BAD_OP => Status::BadOp,
            sys::VM_ERR_STACK_OVERFLOW => Status::StackOverflow,
            sys::VM_ERR_STACK_UNDERFLOW => Status::StackUnderflow,
            sys::VM_ERR_HEAP_OVERFLOW => Status::HeapOverflow,
            sys::VM_ERR_BAD_ADDR => Status::BadAddr,
            sys::VM_ERR_DIV_ZERO => Status::DivZero,
            sys::VM_ERR_IO => Status::Io,
            sys::VM_ERR_BAD_FRAME => Status::BadFrame,
            sys::VM_ERR_BAD_LOCAL => Status::BadLocal,
            _ => Status::Io,
        }
    }

    pub fn is_error(self) -> bool {
        !matches!(self, Status::Ok | Status::Halted)
    }
}

impl fmt::Display for Status {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let name = match self {
            Status::Ok => "VM_OK",
            Status::Halted => "VM_HALTED",
            Status::BadIp => "VM_ERR_BAD_IP",
            Status::BadOp => "VM_ERR_BAD_OP",
            Status::StackOverflow => "VM_ERR_STACK_OVERFLOW",
            Status::StackUnderflow => "VM_ERR_STACK_UNDERFLOW",
            Status::HeapOverflow => "VM_ERR_HEAP_OVERFLOW",
            Status::BadAddr => "VM_ERR_BAD_ADDR",
            Status::DivZero => "VM_ERR_DIV_ZERO",
            Status::Io => "VM_ERR_IO",
            Status::BadFrame => "VM_ERR_BAD_FRAME",
            Status::BadLocal => "VM_ERR_BAD_LOCAL",
        };
        f.write_str(name)
    }
}

impl std::error::Error for Status {}

/// Host device configuration.
#[derive(Debug, Clone, Copy)]
pub struct HostOptions {
    pub width: usize,
    pub height: usize,
    pub screen: bool,
    pub controller: bool,
    pub timer: bool,
}

impl Default for HostOptions {
    fn default() -> Self {
        Self {
            width: 320,
            height: 240,
            screen: true,
            controller: true,
            timer: true,
        }
    }
}

/// RGBA8 framebuffer owned by [`Screen`].
#[derive(Debug, Clone)]
pub struct Framebuffer {
    pub width: usize,
    pub height: usize,
    data: Vec<u8>,
    pub presented: u64,
    dirty: Option<(usize, usize, usize, usize)>, // x0, y0, x1, y1 (exclusive)
}

impl Framebuffer {
    pub fn new(width: usize, height: usize) -> Self {
        Self {
            width,
            height,
            data: vec![0; width * height * 4],
            presented: 0,
            dirty: Some((0, 0, width, height)),
        }
    }

    pub fn rgba(&self) -> &[u8] {
        &self.data
    }

    pub fn rgb(&self) -> Vec<u8> {
        let mut out = Vec::with_capacity(self.width * self.height * 3);
        for pixel in self.data.chunks_exact(4) {
            out.extend_from_slice(&pixel[..3]);
        }
        out
    }

    /// Region changed since the last present, as `(x, y, w, h)`.
    pub fn dirty_rect(&self) -> Option<(usize, usize, usize, usize)> {
        self.dirty
            .map(|(x0, y0, x1, y1)| (x0, y0, x1 - x0, y1 - y0))
    }

    fn mark_rect(&mut self, x: i64, y: i64, w: i64, h: i64) {
        if w <= 0 || h <= 0 {
            return;
        }
        let x0 = x.max(0) as usize;
        let y0 = y.max(0) as usize;
        let x1 = (x + w).min(self.width as i64).max(0) as usize;
        let y1 = (y + h).min(self.height as i64).max(0) as usize;
        if x0 >= x1 || y0 >= y1 {
            return;
        }
        self.dirty = Some(match self.dirty {
            None => (x0, y0, x1, y1),
            Some((ax0, ay0, ax1, ay1)) => {
                (ax0.min(x0), ay0.min(y0), ax1.max(x1), ay1.max(y1))
            }
        });
    }

    pub fn get_pixel(&self, x: usize, y: usize) -> Option<[u8; 4]> {
        if x >= self.width || y >= self.height {
            return None;
        }
        let i = (y * self.width + x) * 4;
        Some([
            self.data[i],
            self.data[i + 1],
            self.data[i + 2],
            self.data[i + 3],
        ])
    }

    pub fn clear(&mut self, color: [u8; 3]) {
        for pixel in self.data.chunks_exact_mut(4) {
            pixel.copy_from_slice(&[color[0], color[1], color[2], 255]);
        }
        self.mark_rect(0, 0, self.width as i64, self.height as i64);
    }

    pub fn fill_rect(&mut self, x: i64, y: i64, w: i64, h: i64, color: [u8; 3]) {
        if w <= 0 || h <= 0 {
            return;
        }
        let x0 = x.max(0) as usize;
        let y0 = y.max(0) as usize;
        let x1 = (x + w).min(self.width as i64).max(0) as usize;
        let y1 = (y + h).min(self.height as i64).max(0) as usize;
        if x0 >= x1 || y0 >= y1 {
            return;
        }
        for row in y0..y1 {
            let start = (row * self.width + x0) * 4;
            let end = (row * self.width + x1) * 4;
            for pixel in self.data[start..end].chunks_exact_mut(4) {
                pixel.copy_from_slice(&[color[0], color[1], color[2], 255]);
            }
        }
        self.mark_rect(x0 as i64, y0 as i64, (x1 - x0) as i64, (y1 - y0) as i64);
    }

    pub fn set_pixel(&mut self, x: usize, y: usize, color: [u8; 3]) {
        if x >= self.width || y >= self.height {
            return;
        }
        let i = (y * self.width + x) * 4;
        self.data[i..i + 4].copy_from_slice(&[color[0], color[1], color[2], 255]);
        self.mark_rect(x as i64, y as i64, 1, 1);
    }

    pub fn present(&mut self) {
        self.presented += 1;
        self.dirty = None;
    }

    /// Write a binary PPM (P6) image using only the standard library.
    pub fn to_ppm(&self, path: impl AsRef<Path>) -> std::io::Result<()> {
        let mut out = format!("P6\n{} {}\n255\n", self.width, self.height).into_bytes();
        out.extend_from_slice(&self.rgb());
        std::fs::write(path, out)
    }
}

const DEFAULT_PALETTE: [[u8; 3]; 4] = [
    [0x06, 0x09, 0x07], // canvas
    [0xF2, 0xF6, 0xF0], // ink
    [0x2A, 0x35, 0x2C], // structure
    [0xB9, 0xE5, 0xAD], // accent
];

fn unpack_rect(value: i64) -> (i64, i64, i64, i64) {
    let packed = value as u64;
    (
        ((packed >> 48) & 0xFFFF) as i64,
        ((packed >> 32) & 0xFFFF) as i64,
        ((packed >> 16) & 0xFFFF) as i64,
        (packed & 0xFFFF) as i64,
    )
}

/// Screen device backed by a host framebuffer.
#[derive(Debug, Clone)]
pub struct Screen {
    pub framebuffer: Framebuffer,
    color: [u8; 3],
    palette: [[u8; 3]; VM_SCREEN_PALETTE_ENTRIES],
    src: usize,
    stride: usize,
}

impl Screen {
    pub fn new(width: usize, height: usize) -> Self {
        let mut palette = [[0u8; 3]; VM_SCREEN_PALETTE_ENTRIES];
        palette[..DEFAULT_PALETTE.len()].copy_from_slice(&DEFAULT_PALETTE);
        Self {
            framebuffer: Framebuffer::new(width, height),
            color: [0, 0, 0],
            palette,
            src: 0,
            stride: 0,
        }
    }

    pub fn width(&self) -> usize {
        self.framebuffer.width
    }

    pub fn height(&self) -> usize {
        self.framebuffer.height
    }

    fn read_port(&self, port: u8) -> Result<i64, Status> {
        match port {
            VM_SCREEN_WIDTH => Ok(self.width() as i64),
            VM_SCREEN_HEIGHT => Ok(self.height() as i64),
            _ => Err(Status::Io),
        }
    }

    fn write_port(&mut self, ram: &[u8], port: u8, value: i64) -> Result<(), Status> {
        match port {
            VM_SCREEN_COLOR => {
                let rgb = (value as u64) & 0xFFFFFF;
                self.color = [
                    ((rgb >> 16) & 0xFF) as u8,
                    ((rgb >> 8) & 0xFF) as u8,
                    (rgb & 0xFF) as u8,
                ];
            }
            VM_SCREEN_PIXEL => {
                let packed = value as u64;
                let x = ((packed >> 16) & 0xFFFF) as usize;
                let y = (packed & 0xFFFF) as usize;
                if x >= self.width() || y >= self.height() {
                    return Err(Status::Io);
                }
                self.framebuffer.set_pixel(x, y, self.color);
            }
            VM_SCREEN_CLEAR => self.framebuffer.clear(self.color),
            VM_SCREEN_DRAW => self.framebuffer.present(),
            VM_SCREEN_FILL => {
                let (x, y, w, h) = unpack_rect(value);
                self.framebuffer.fill_rect(x, y, w, h, self.color);
            }
            VM_SCREEN_SRC => self.src = (value as u64 & 0xFFFF) as usize,
            VM_SCREEN_STRIDE => self.stride = (value as u64 & 0xFFFF) as usize,
            VM_SCREEN_PALETTE => {
                let index = ((value as u64 >> 24) & 0xFF) as usize;
                let rgb = (value as u64) & 0xFFFFFF;
                self.palette[index] = [
                    ((rgb >> 16) & 0xFF) as u8,
                    ((rgb >> 8) & 0xFF) as u8,
                    (rgb & 0xFF) as u8,
                ];
            }
            VM_SCREEN_BLIT => {
                let (x, y, w, h) = unpack_rect(value);
                self.blit(ram, x, y, w, h)?;
            }
            VM_SCREEN_TILE => {
                let packed = value as u64;
                let x = ((packed >> 16) & 0xFFFF) as i64;
                let y = (packed & 0xFFFF) as i64;
                self.tile(ram, x, y)?;
            }
            VM_SCREEN_SPRITE => {
                let packed = value as u64;
                let x = ((packed >> 16) & 0xFFFF) as i64;
                let y = (packed & 0xFFFF) as i64;
                self.sprite(ram, x, y)?;
            }
            _ => return Err(Status::Io),
        }
        Ok(())
    }

    fn blit(&mut self, ram: &[u8], x: i64, y: i64, w: i64, h: i64) -> Result<(), Status> {
        if w <= 0 || h <= 0 {
            return Ok(());
        }
        let stride = if self.stride == 0 { w as usize } else { self.stride };
        let end = self.src + (h as usize - 1) * stride + w as usize;
        if end > ram.len() {
            return Err(Status::Io);
        }
        for row in 0..h {
            for col in 0..w {
                let index = ram[self.src + row as usize * stride + col as usize];
                if index != VM_SCREEN_TRANSPARENT {
                    self.framebuffer.set_pixel(
                        (x + col) as usize,
                        (y + row) as usize,
                        self.palette[index as usize],
                    );
                }
            }
        }
        Ok(())
    }

    fn tile(&mut self, ram: &[u8], x: i64, y: i64) -> Result<(), Status> {
        if self.src + 8 > ram.len() {
            return Err(Status::Io);
        }
        let tile = &ram[self.src..self.src + 8];
        for (row, bits) in tile.iter().enumerate() {
            for col in 0..8 {
                if bits & (0x80 >> col) != 0 {
                    self.framebuffer.set_pixel(
                        (x + col) as usize,
                        (y + row as i64) as usize,
                        self.color,
                    );
                }
            }
        }
        Ok(())
    }

    fn sprite(&mut self, ram: &[u8], x: i64, y: i64) -> Result<(), Status> {
        if self.src + 16 > ram.len() {
            return Err(Status::Io);
        }
        let data = &ram[self.src..self.src + 16];
        let (plane0, plane1) = data.split_at(8);
        for row in 0..8 {
            for col in 0..8 {
                let bit = 7 - col;
                let index = ((plane0[row] >> bit) & 1) | (((plane1[row] >> bit) & 1) << 1);
                if index != 0 {
                    self.framebuffer.set_pixel(
                        (x + col as i64) as usize,
                        (y + row as i64) as usize,
                        self.palette[index as usize],
                    );
                }
            }
        }
        Ok(())
    }
}

/// Default host with System, Console, Screen, Controller, and Timer devices.
pub struct Host {
    console_out: Vec<u8>,
    input: VecDeque<u8>,
    debug: bool,
    eof: u8,
    puts_addr: u16,
    puts_len: u16,
    gets_addr: u16,
    gets_max: u16,
    gets_len: u16,
    screen: Option<Screen>,
    controller: bool,
    timer: bool,
    keys: VecDeque<i64>,
    quit: bool,
    mouse_x: i32,
    mouse_y: i32,
    mouse_buttons: i64,
    start: Instant,
    yielded: bool,
}

impl fmt::Debug for Host {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("Host")
            .field("debug", &self.debug)
            .field("screen", &self.screen.as_ref().map(|s| s.framebuffer.width))
            .field("controller", &self.controller)
            .field("timer", &self.timer)
            .finish_non_exhaustive()
    }
}

impl Default for Host {
    fn default() -> Self {
        Self::with_options(HostOptions::default())
    }
}

impl Host {
    pub fn new(width: usize, height: usize) -> Self {
        Self::with_options(HostOptions {
            width,
            height,
            ..HostOptions::default()
        })
    }

    pub fn console_only() -> Self {
        Self::with_options(HostOptions {
            screen: false,
            controller: false,
            timer: false,
            ..HostOptions::default()
        })
    }

    pub fn with_options(options: HostOptions) -> Self {
        Self {
            console_out: Vec::new(),
            input: VecDeque::new(),
            debug: false,
            eof: 0,
            puts_addr: 0,
            puts_len: 0,
            gets_addr: 0,
            gets_max: 0,
            gets_len: 0,
            screen: options
                .screen
                .then(|| Screen::new(options.width, options.height)),
            controller: options.controller,
            timer: options.timer,
            keys: VecDeque::new(),
            quit: false,
            mouse_x: 0,
            mouse_y: 0,
            mouse_buttons: 0,
            start: Instant::now(),
            yielded: false,
        }
    }

    pub fn caps(&self) -> i64 {
        let mut caps = VM_CAPS_CONSOLE;
        if self.screen.is_some() {
            caps |= VM_CAPS_SCREEN;
        }
        if self.controller {
            caps |= VM_CAPS_CONTROLLER;
        }
        if self.timer {
            caps |= VM_CAPS_TIMER;
        }
        caps
    }

    pub fn console_output(&self) -> &[u8] {
        &self.console_out
    }

    pub fn console_text(&self) -> String {
        String::from_utf8_lossy(&self.console_out).into_owned()
    }

    pub fn take_console_output(&mut self) -> Vec<u8> {
        std::mem::take(&mut self.console_out)
    }

    pub fn feed_input(&mut self, data: impl AsRef<[u8]>) {
        self.input.extend(data.as_ref());
    }

    pub fn feed_input_str(&mut self, text: &str) {
        self.input.extend(text.as_bytes());
    }

    pub fn push_key(&mut self, code: i64) {
        if code != 0 {
            self.keys.push_back(code);
        }
    }

    pub fn set_mouse(&mut self, x: i32, y: i32, buttons: i64) {
        self.mouse_x = x;
        self.mouse_y = y;
        self.mouse_buttons = buttons & 0x7;
    }

    pub fn request_quit(&mut self) {
        self.quit = true;
    }

    pub fn screen(&self) -> Option<&Screen> {
        self.screen.as_ref()
    }

    pub fn screen_mut(&mut self) -> Option<&mut Screen> {
        self.screen.as_mut()
    }

    pub fn yielded(&self) -> bool {
        self.yielded
    }

    pub fn debug(&self) -> bool {
        self.debug
    }

    pub fn set_debug(&mut self, enabled: bool) {
        self.debug = enabled;
    }

    /// Clear transient I/O state without dropping captured console output.
    pub fn reset_runtime(&mut self) {
        self.input.clear();
        self.puts_addr = 0;
        self.puts_len = 0;
        self.gets_addr = 0;
        self.gets_max = 0;
        self.gets_len = 0;
        self.keys.clear();
        self.quit = false;
        self.mouse_x = 0;
        self.mouse_y = 0;
        self.mouse_buttons = 0;
        self.start = Instant::now();
        self.yielded = false;
    }

    fn read_line(&mut self) -> Vec<u8> {
        if let Some(pos) = self.input.iter().position(|&byte| byte == b'\n') {
            let mut line: Vec<u8> = self.input.drain(..=pos).collect();
            line.pop();
            if line.last() == Some(&b'\r') {
                line.pop();
            }
            line
        } else {
            self.input.drain(..).collect()
        }
    }

    fn read_port(&mut self, vm: &mut VmState, port: u8) -> Result<i64, Status> {
        match port {
            VM_SYS_VERSION => Ok(VM_ROM_VERSION as i64),
            VM_SYS_DEBUG => Ok(self.debug as i64),
            VM_SYS_CAPS => Ok(self.caps()),
            VM_CONSOLE_GETC => Ok(self.input.pop_front().unwrap_or(self.eof) as i64),
            VM_CONSOLE_GETI => {
                let line = self.read_line();
                let text = String::from_utf8_lossy(&line);
                Ok(text.trim().parse::<i64>().unwrap_or(0))
            }
            VM_CONSOLE_GETS_LEN => Ok(self.gets_len as i64),
            VM_SCREEN_WIDTH | VM_SCREEN_HEIGHT => {
                self.screen.as_ref().ok_or(Status::Io)?.read_port(port)
            }
            VM_CONTROLLER_KEY if self.controller => Ok(self.keys.pop_front().unwrap_or(0)),
            VM_CONTROLLER_QUIT if self.controller => Ok(self.quit as i64),
            VM_CONTROLLER_MOUSE_X if self.controller => Ok(self.mouse_x as i64),
            VM_CONTROLLER_MOUSE_Y if self.controller => Ok(self.mouse_y as i64),
            VM_CONTROLLER_MOUSE_BUTTONS if self.controller => Ok(self.mouse_buttons),
            VM_TIMER_MS if self.timer => Ok(self.start.elapsed().as_millis() as i64),
            VM_HOST_YIELD => Ok(0),
            _ => {
                let _ = vm;
                Err(Status::Io)
            }
        }
    }

    fn write_port(&mut self, vm: &mut VmState, port: u8, value: i64) -> Result<(), Status> {
        match port {
            VM_SYS_DEBUG => self.debug = value != 0,
            VM_SYS_HALT => return Err(Status::Halted),
            VM_CONSOLE_PUTC => self.console_out.push((value & 0xFF) as u8),
            VM_CONSOLE_PUTI => self
                .console_out
                .extend_from_slice(format!("{value}\n").as_bytes()),
            VM_CONSOLE_PUTF => {
                let float = f64::from_bits(value as u64);
                self.console_out
                    .extend_from_slice(format!("{float}\n").as_bytes());
            }
            VM_CONSOLE_PUTS_ADDR => self.puts_addr = value as u16,
            VM_CONSOLE_PUTS_LEN => self.puts_len = value as u16,
            VM_CONSOLE_PUTS => {
                let start = self.puts_addr as usize;
                let end = start + self.puts_len as usize;
                if end > VM_RAM_SIZE {
                    return Err(Status::Io);
                }
                self.console_out.extend_from_slice(&vm.mem[start..end]);
                self.console_out.push(b'\n');
            }
            VM_CONSOLE_GETS_ADDR => self.gets_addr = value as u16,
            VM_CONSOLE_GETS_MAX => self.gets_max = value as u16,
            VM_CONSOLE_GETS => {
                let start = self.gets_addr as usize;
                let max = self.gets_max as usize;
                if max == 0 || start + max > VM_RAM_SIZE {
                    return Err(Status::Io);
                }
                let line = self.read_line();
                let len = line.len().min(max);
                vm.mem[start..start + len].copy_from_slice(&line[..len]);
                self.gets_len = len as u16;
            }
            VM_SCREEN_COLOR..=VM_SCREEN_PALETTE => self
                .screen
                .as_mut()
                .ok_or(Status::Io)?
                .write_port(&vm.mem, port, value)?,
            VM_HOST_YIELD => self.yielded = true,
            _ => return Err(Status::Io),
        }
        Ok(())
    }
}

unsafe extern "C" fn host_read(
    ctx: *mut c_void,
    vm: *mut VmState,
    port: u8,
    out: *mut i64,
) -> c_int {
    if ctx.is_null() || vm.is_null() || out.is_null() {
        return Status::Io as c_int;
    }
    let host = &mut *(ctx as *mut Host);
    let vm = &mut *vm;
    match host.read_port(vm, port) {
        Ok(value) => {
            *out = value;
            Status::Ok as c_int
        }
        Err(status) => status as c_int,
    }
}

unsafe extern "C" fn host_write(ctx: *mut c_void, vm: *mut VmState, port: u8, value: i64) -> c_int {
    if ctx.is_null() || vm.is_null() {
        return Status::Io as c_int;
    }
    let host = &mut *(ctx as *mut Host);
    let vm = &mut *vm;
    match host.write_port(vm, port, value) {
        Ok(()) => Status::Ok as c_int,
        Err(status) => status as c_int,
    }
}

/// An owned VM plus its default host devices.
///
/// `Vm` boxes both the machine state and the host so device callback pointers
/// stay valid when the `Vm` value is moved.
pub struct Vm {
    state: Box<VmState>,
    host: Box<Host>,
    status: Status,
}

impl Default for Vm {
    fn default() -> Self {
        Self::new()
    }
}

impl Vm {
    pub fn new() -> Self {
        Self::with_host(Host::default())
    }

    pub fn with_host(host: Host) -> Self {
        let mut state = Box::new(unsafe { std::mem::zeroed::<VmState>() });
        unsafe { sys::vm_init(&mut *state) };

        let mut host = Box::new(host);
        let device = VmDevice {
            ctx: (&mut *host) as *mut Host as *mut c_void,
            read: Some(host_read),
            write: Some(host_write),
        };
        unsafe { sys::vm_set_device(&mut *state, &device) };

        Self {
            state,
            host,
            status: Status::Ok,
        }
    }

    pub fn load_rom(&mut self, rom: &[u8]) -> Result<Status, Status> {
        let status = Status::from_raw(unsafe {
            sys::vm_load_rom(&mut *self.state, rom.as_ptr(), rom.len())
        });
        self.status = status;
        if status == Status::Ok {
            Ok(status)
        } else {
            Err(status)
        }
    }

    pub fn load_image(&mut self, payload: &[u8], entry: u16) -> Result<Status, Status> {
        let status = Status::from_raw(unsafe {
            sys::vm_load_image(&mut *self.state, payload.as_ptr(), payload.len(), entry)
        });
        self.status = status;
        if status == Status::Ok {
            Ok(status)
        } else {
            Err(status)
        }
    }

    pub fn step(&mut self) -> Status {
        self.status = Status::from_raw(unsafe { sys::vm_step(&mut *self.state) });
        self.status
    }

    /// Run until halt/error or for at most `max_steps` instructions.
    /// `max_steps == 0` means no limit.
    pub fn run(&mut self, max_steps: u64) -> Status {
        self.status = Status::from_raw(unsafe { sys::vm_run(&mut *self.state, max_steps) });
        self.status
    }

    pub fn reset(&mut self) {
        unsafe { sys::vm_free(&mut *self.state) };
        self.host.reset_runtime();
        self.status = Status::Ok;
    }

    pub fn state(&self) -> &VmState {
        &self.state
    }

    pub fn state_mut(&mut self) -> &mut VmState {
        &mut self.state
    }

    pub fn host(&self) -> &Host {
        &self.host
    }

    pub fn host_mut(&mut self) -> &mut Host {
        &mut self.host
    }

    pub fn status(&self) -> Status {
        self.status
    }

    pub fn halted(&self) -> bool {
        self.status == Status::Halted
    }

    pub fn status_name(&self) -> String {
        self.status.to_string()
    }

    pub fn ticks(&self) -> u64 {
        self.state.ticks
    }

    pub fn ip(&self) -> u16 {
        self.state.ip
    }

    pub fn sp(&self) -> u16 {
        self.state.sp
    }

    pub fn fp(&self) -> u16 {
        self.state.fp
    }

    pub fn fsp(&self) -> u16 {
        self.state.fsp
    }

    pub fn hp(&self) -> u16 {
        self.state.hp
    }

    pub fn stack(&self) -> &[i64] {
        &self.state.stack[..self.state.sp as usize]
    }

    pub fn mem(&self) -> &[u8] {
        &self.state.mem
    }

    pub fn mem_mut(&mut self) -> &mut [u8] {
        &mut self.state.mem
    }

    pub fn read_memory(&self, addr: usize, len: usize) -> Result<&[u8], Status> {
        let end = addr.checked_add(len).ok_or(Status::BadAddr)?;
        if end > VM_RAM_SIZE {
            return Err(Status::BadAddr);
        }
        Ok(&self.state.mem[addr..end])
    }

    pub fn write_memory(&mut self, addr: usize, data: &[u8]) -> Result<(), Status> {
        let end = addr.checked_add(data.len()).ok_or(Status::BadAddr)?;
        if end > VM_RAM_SIZE {
            return Err(Status::BadAddr);
        }
        self.state.mem[addr..end].copy_from_slice(data);
        Ok(())
    }
}

impl Drop for Vm {
    fn drop(&mut self) {
        unsafe { sys::vm_free(&mut *self.state) };
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const OP_HALT: u8 = 0x00;
    const OP_PUSH: u8 = 0x02;
    const OP_DEI: u8 = 0x80;
    const OP_DEO: u8 = 0x81;

    fn push(value: i64) -> Vec<u8> {
        let mut out = vec![OP_PUSH];
        out.extend_from_slice(&(value as u64).to_be_bytes());
        out
    }

    fn deo(port: u8, value: i64) -> Vec<u8> {
        let mut out = push(value);
        out.extend_from_slice(&[OP_DEO, port]);
        out
    }

    fn rom(payload: &[u8]) -> Vec<u8> {
        let mut out = Vec::new();
        out.extend_from_slice(b"VMIM");
        out.extend_from_slice(&[2, 0, 0, 0]);
        out.extend_from_slice(&(payload.len() as u16).to_be_bytes());
        out.extend_from_slice(&VM_IMAGE_START.to_be_bytes());
        out.extend_from_slice(&[0, 0, 0, 0]);
        out.extend_from_slice(payload);
        out
    }

    #[test]
    fn run_image_and_capture_console() {
        let mut payload = deo(VM_CONSOLE_PUTC, 'H' as i64);
        payload.extend(deo(VM_CONSOLE_PUTC, 'i' as i64));
        payload.push(OP_HALT);

        let mut vm = Vm::with_host(Host::console_only());
        vm.load_image(&payload, VM_IMAGE_START).unwrap();
        assert_eq!(vm.run(0), Status::Halted);
        assert_eq!(vm.host().console_output(), b"Hi");
        assert_eq!(vm.ticks(), 5);
        assert_eq!(vm.sp(), 0);
    }

    #[test]
    fn load_rom_and_feed_input() {
        let payload = vec![OP_DEI, VM_CONSOLE_GETC, OP_DEO, VM_CONSOLE_PUTC, OP_HALT];
        let mut vm = Vm::with_host(Host::console_only());
        vm.host_mut().feed_input(b"Z");
        vm.load_rom(&rom(&payload)).unwrap();
        assert_eq!(vm.run(0), Status::Halted);
        assert_eq!(vm.host().console_output(), b"Z");
    }

    #[test]
    fn screen_pixels_are_presented() {
        let mut payload = deo(VM_SCREEN_COLOR, 0xFF0000);
        payload.extend(deo(VM_SCREEN_CLEAR, 0));
        payload.extend(deo(VM_SCREEN_PIXEL, (1 << 16) | 2));
        payload.extend(deo(VM_SCREEN_DRAW, 0));
        payload.push(OP_HALT);

        let mut vm = Vm::with_host(Host::new(8, 8));
        vm.load_image(&payload, VM_IMAGE_START).unwrap();
        assert_eq!(vm.run(0), Status::Halted);
        let screen = vm.host().screen().unwrap();
        assert_eq!(screen.framebuffer.get_pixel(1, 2), Some([255, 0, 0, 255]));
        assert_eq!(screen.framebuffer.presented, 1);
    }

    #[test]
    fn screen_fill_blit_and_palette() {
        let rect = |x: i64, y: i64, w: i64, h: i64| {
            (x << 48) | (y << 32) | (w << 16) | h
        };
        let mut payload = deo(VM_SCREEN_PALETTE, (1 << 24) | 0x00FF00);
        payload.extend(deo(VM_SCREEN_PALETTE, (2 << 24) | 0x0000FF));
        payload.extend(deo(VM_SCREEN_COLOR, 0xFF0000));
        payload.extend(deo(VM_SCREEN_FILL, rect(0, 0, 2, 1)));
        payload.extend(deo(VM_SCREEN_SRC, 0x300));
        payload.extend(deo(VM_SCREEN_STRIDE, 2));
        payload.extend(deo(VM_SCREEN_BLIT, rect(2, 0, 2, 2)));
        payload.extend(deo(VM_SCREEN_DRAW, 0));
        payload.push(OP_HALT);

        let mut vm = Vm::with_host(Host::new(8, 8));
        vm.load_image(&payload, VM_IMAGE_START).unwrap();
        vm.write_memory(0x300, &[1, 2, VM_SCREEN_TRANSPARENT, 1])
            .unwrap();
        assert_eq!(vm.run(0), Status::Halted);
        let screen = vm.host().screen().unwrap();
        assert_eq!(screen.framebuffer.get_pixel(0, 0), Some([255, 0, 0, 255]));
        assert_eq!(screen.framebuffer.get_pixel(1, 0), Some([255, 0, 0, 255]));
        assert_eq!(screen.framebuffer.get_pixel(2, 0), Some([0, 255, 0, 255]));
        assert_eq!(screen.framebuffer.get_pixel(3, 0), Some([0, 0, 255, 255]));
        assert_eq!(screen.framebuffer.get_pixel(2, 1), Some([0, 0, 0, 0]));
        assert_eq!(screen.framebuffer.get_pixel(3, 1), Some([0, 255, 0, 255]));
        assert_eq!(screen.framebuffer.dirty_rect(), None);
        assert_eq!(screen.framebuffer.presented, 1);
    }

    #[test]
    fn invalid_rom_is_rejected() {
        let mut vm = Vm::with_host(Host::console_only());
        assert_eq!(vm.load_rom(b"nope"), Err(Status::BadIp));
    }
}
