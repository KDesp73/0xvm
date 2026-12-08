// SPDX-License-Identifier: MIT
import assert from 'node:assert/strict';
import test from 'node:test';

import { STATUS, createVm } from './0xvm.mjs';

const OP_HALT = 0x00;
const OP_PUSH = 0x02;
const OP_DEI = 0x80;
const OP_DEO = 0x81;

const VM_CONSOLE_PUTC = 0x10;
const VM_CONSOLE_GETC = 0x11;
const VM_SCREEN_CLEAR = 0x25;
const VM_SCREEN_COLOR = 0x22;
const VM_SCREEN_DRAW = 0x24;
const VM_SCREEN_PIXEL = 0x23;

function push(value) {
  const out = new Uint8Array(9);
  out[0] = OP_PUSH;
  let remaining = BigInt(value);
  for (let i = 8; i >= 1; i--) {
    out[i] = Number(remaining & 0xffn);
    remaining >>= 8n;
  }
  return out;
}

function deo(port, value) {
  const out = new Uint8Array(11);
  out.set(push(value), 0);
  out[9] = OP_DEO;
  out[10] = port;
  return out;
}

function concat(parts) {
  const length = parts.reduce((sum, part) => sum + part.length, 0);
  const out = new Uint8Array(length);
  let offset = 0;
  for (const part of parts) {
    out.set(part, offset);
    offset += part.length;
  }
  return out;
}

function makeRom(payload) {
  const out = new Uint8Array(16 + payload.length);
  const view = new DataView(out.buffer);
  out.set([0x56, 0x4d, 0x49, 0x4d], 0); // VMIM
  out[4] = 2;
  view.setUint16(8, payload.length, false);
  view.setUint16(10, 0x0100, false);
  out.set(payload, 16);
  return out;
}

test('runs a payload and captures Console output', async () => {
  const payload = concat([
    deo(VM_CONSOLE_PUTC, 'H'.charCodeAt(0)),
    deo(VM_CONSOLE_PUTC, 'i'.charCodeAt(0)),
    Uint8Array.of(OP_HALT)
  ]);
  const vm = await createVm({ width: 16, height: 16 });
  assert.equal(vm.load(makeRom(payload)), STATUS.VM_OK);
  assert.equal(vm.run(1000), STATUS.VM_HALTED);
  assert.equal(vm.console.text, 'Hi');
  assert.equal(vm.ticks, 5);
  assert.equal(vm.sp, 0);
});

test('reads Console input', async () => {
  const payload = Uint8Array.of(OP_DEI, VM_CONSOLE_GETC, OP_DEO, VM_CONSOLE_PUTC, OP_HALT);
  const vm = await createVm({ width: 16, height: 16 });
  vm.load(makeRom(payload));
  vm.feedInput('Z\n');
  assert.equal(vm.run(1000), STATUS.VM_HALTED);
  assert.equal(vm.console.text, 'Z');
});

test('screen framebuffer and RAM access', async () => {
  const packed = (1 << 16) | 2;
  const payload = concat([
    deo(VM_SCREEN_COLOR, 0xff0000),
    deo(VM_SCREEN_CLEAR, 0),
    deo(VM_SCREEN_PIXEL, packed),
    deo(VM_SCREEN_DRAW, 0),
    Uint8Array.of(OP_HALT)
  ]);
  const vm = await createVm({ width: 16, height: 16 });
  vm.load(makeRom(payload));
  assert.equal(vm.run(1000), STATUS.VM_HALTED);
  assert.deepEqual(vm.screen.getPixel(1, 2), [255, 0, 0, 255]);
  assert.equal(vm.screen.presented, 1);

  vm.writeMemory(0x100, Uint8Array.of(1, 2, 3));
  assert.deepEqual(Array.from(vm.readMemory(0x100, 3)), [1, 2, 3]);
});

test('rejects malformed ROMs', async () => {
  const vm = await createVm({ width: 16, height: 16 });
  assert.notEqual(vm.load(Uint8Array.of(1, 2, 3)), STATUS.VM_OK);
});
