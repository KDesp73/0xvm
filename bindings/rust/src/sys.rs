// SPDX-License-Identifier: MIT
//! Raw FFI declarations for lib0xvm.
//!
//! Prefer the safe [`crate::Vm`] wrapper. This module is public for hosts that
//! need to install custom device callbacks or use assembler/disassembler
//! functions from a linked lib0xvm.

#![allow(non_camel_case_types)]

use std::os::raw::{c_char, c_int, c_void};

pub const VM_RAM_SIZE: usize = 0x10000;
pub const VM_IMAGE_START: u16 = 0x0100;
pub const VM_IMAGE_MAX: usize = 0x3F00;
pub const VM_HEAP_START: u16 = 0x4000;
pub const VM_STACK_SIZE: usize = 256;
pub const VM_FRAME_COUNT: usize = 64;
pub const VM_BLOCK_COUNT: usize = 64;
pub const VM_ROM_HEADER_SIZE: usize = 16;
pub const VM_ROM_VERSION: u8 = 2;

pub const VM_CAPS_CONSOLE: i64 = 0x01;
pub const VM_CAPS_SCREEN: i64 = 0x02;
pub const VM_CAPS_CONTROLLER: i64 = 0x04;
pub const VM_CAPS_TIMER: i64 = 0x08;

pub const VM_SYS_VERSION: u8 = 0x00;
pub const VM_SYS_DEBUG: u8 = 0x01;
pub const VM_SYS_HALT: u8 = 0x02;
pub const VM_SYS_CAPS: u8 = 0x03;

pub const VM_CONSOLE_PUTC: u8 = 0x10;
pub const VM_CONSOLE_GETC: u8 = 0x11;
pub const VM_CONSOLE_PUTI: u8 = 0x12;
pub const VM_CONSOLE_PUTF: u8 = 0x13;
pub const VM_CONSOLE_PUTS_ADDR: u8 = 0x14;
pub const VM_CONSOLE_PUTS_LEN: u8 = 0x15;
pub const VM_CONSOLE_PUTS: u8 = 0x16;
pub const VM_CONSOLE_GETS_ADDR: u8 = 0x17;
pub const VM_CONSOLE_GETS_MAX: u8 = 0x18;
pub const VM_CONSOLE_GETS: u8 = 0x19;
pub const VM_CONSOLE_GETS_LEN: u8 = 0x1A;
pub const VM_CONSOLE_GETI: u8 = 0x1B;

pub const VM_SCREEN_WIDTH: u8 = 0x20;
pub const VM_SCREEN_HEIGHT: u8 = 0x21;
pub const VM_SCREEN_COLOR: u8 = 0x22;
pub const VM_SCREEN_PIXEL: u8 = 0x23;
pub const VM_SCREEN_DRAW: u8 = 0x24;
pub const VM_SCREEN_CLEAR: u8 = 0x25;
pub const VM_SCREEN_FILL: u8 = 0x26;
pub const VM_SCREEN_SRC: u8 = 0x27;
pub const VM_SCREEN_STRIDE: u8 = 0x28;
pub const VM_SCREEN_BLIT: u8 = 0x29;
pub const VM_SCREEN_TILE: u8 = 0x2A;
pub const VM_SCREEN_SPRITE: u8 = 0x2B;
pub const VM_SCREEN_PALETTE: u8 = 0x2C;
pub const VM_SCREEN_PALETTE_ENTRIES: usize = 256;
pub const VM_SCREEN_TRANSPARENT: u8 = 0xFF;

pub const VM_CONTROLLER_KEY: u8 = 0x30;
pub const VM_CONTROLLER_QUIT: u8 = 0x31;
pub const VM_CONTROLLER_MOUSE_X: u8 = 0x32;
pub const VM_CONTROLLER_MOUSE_Y: u8 = 0x33;
pub const VM_CONTROLLER_MOUSE_BUTTONS: u8 = 0x34;
pub const VM_MOUSE_LEFT: i64 = 0x01;
pub const VM_MOUSE_RIGHT: i64 = 0x02;
pub const VM_MOUSE_MIDDLE: i64 = 0x04;

pub const VM_TIMER_MS: u8 = 0x40;
pub const VM_HOST_YIELD: u8 = 0x41;

pub const VM_OK: i32 = 0;
pub const VM_HALTED: i32 = 1;
pub const VM_ERR_BAD_IP: i32 = 2;
pub const VM_ERR_BAD_OP: i32 = 3;
pub const VM_ERR_STACK_OVERFLOW: i32 = 4;
pub const VM_ERR_STACK_UNDERFLOW: i32 = 5;
pub const VM_ERR_HEAP_OVERFLOW: i32 = 6;
pub const VM_ERR_BAD_ADDR: i32 = 7;
pub const VM_ERR_DIV_ZERO: i32 = 8;
pub const VM_ERR_IO: i32 = 9;
pub const VM_ERR_BAD_FRAME: i32 = 10;
pub const VM_ERR_BAD_LOCAL: i32 = 11;

#[repr(C)]
#[derive(Debug, Clone, Copy, Default)]
pub struct VmFrame {
    pub ret_ip: u16,
    pub prev_fp: u16,
}

#[repr(C)]
#[derive(Debug, Clone, Copy, Default)]
pub struct VmBlock {
    pub addr: u16,
    pub size: u16,
    pub live: u8,
}

pub type VmDeviceRead = Option<
    unsafe extern "C" fn(ctx: *mut c_void, vm: *mut VmState, port: u8, out: *mut i64) -> c_int,
>;
pub type VmDeviceWrite =
    Option<unsafe extern "C" fn(ctx: *mut c_void, vm: *mut VmState, port: u8, value: i64) -> c_int>;

#[repr(C)]
pub struct VmDevice {
    pub ctx: *mut c_void,
    pub read: VmDeviceRead,
    pub write: VmDeviceWrite,
}

impl Default for VmDevice {
    fn default() -> Self {
        Self {
            ctx: std::ptr::null_mut(),
            read: None,
            write: None,
        }
    }
}

#[repr(C)]
pub struct VmState {
    pub ip: u16,
    pub sp: u16,
    pub fp: u16,
    pub fsp: u16,
    pub hp: u16,
    pub ticks: u64,
    pub stack: [i64; VM_STACK_SIZE],
    pub mem: [u8; VM_RAM_SIZE],
    pub frames: [VmFrame; VM_FRAME_COUNT],
    pub blocks: [VmBlock; VM_BLOCK_COUNT],
    pub block_count: u16,
    pub dev: VmDevice,
}

extern "C" {
    pub fn vm_init(vm: *mut VmState);
    pub fn vm_free(vm: *mut VmState);
    pub fn vm_set_device(vm: *mut VmState, dev: *const VmDevice);
    pub fn vm_load_image(
        vm: *mut VmState,
        payload: *const u8,
        payload_len: usize,
        entry: u16,
    ) -> c_int;
    pub fn vm_load_rom(vm: *mut VmState, rom: *const u8, rom_len: usize) -> c_int;
    pub fn vm_step(vm: *mut VmState) -> c_int;
    pub fn vm_run(vm: *mut VmState, max_steps: u64) -> c_int;
    pub fn vm_inst_size(op: u8) -> u32;
    pub fn vm_status_str(status: c_int) -> *const c_char;
    pub fn vm_opcode_name(op: u8) -> *const c_char;
    pub fn vm_bits_to_f64(bits: i64) -> f64;
    pub fn vm_f64_to_bits(value: f64) -> i64;
}
