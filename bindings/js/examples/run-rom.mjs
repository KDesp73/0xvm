#!/usr/bin/env node
// SPDX-License-Identifier: MIT
// Run a ROM and print its Console output.
//
//   node bindings/js/examples/run-rom.mjs build/conformance-v2.rom
//   node bindings/js/examples/run-rom.mjs build/conformance-v2.rom \
//     --steps 2000000 --input $'B-7\nhey\n'

import { readFile } from 'node:fs/promises';
import process from 'node:process';

import { STATUS, createVm, statusName } from '../0xvm.mjs';

let romPath = null;
let maxSteps = 250000;
let input = null;

const args = process.argv.slice(2);
for (let i = 0; i < args.length; i++) {
  const arg = args[i];
  if (arg === '--steps') {
    maxSteps = Number.parseInt(args[++i], 10);
  } else if (arg === '--input') {
    input = args[++i] ?? '';
  } else if (arg === '--help' || arg === '-h') {
    console.error('usage: run-rom.mjs <rom> [--steps N] [--input TEXT]');
    process.exit(0);
  } else if (romPath === null) {
    romPath = arg;
  } else {
    console.error(`unknown argument: ${arg}`);
    process.exit(2);
  }
}

if (romPath === null || !Number.isFinite(maxSteps) || maxSteps < 0) {
  console.error('usage: run-rom.mjs <rom> [--steps N] [--input TEXT]');
  process.exit(2);
}

const rom = await readFile(romPath);
const vm = await createVm({ width: 320, height: 240 });
const loaded = vm.load(rom);
if (loaded !== STATUS.VM_OK) {
  console.error(`error: could not load ${romPath}: ${statusName(loaded)}`);
  process.exit(1);
}
if (input !== null) vm.feedInput(input);

const status = vm.run(maxSteps);
process.stdout.write(vm.console.text);
console.error(
  `[${statusName(status)}] ticks=${vm.ticks} ip=0x${vm.ip.toString(16).padStart(4, '0')} sp=${vm.sp}`
);
if (vm.screen.presented > 0) {
  console.error(`[screen] ${vm.screen.width}x${vm.screen.height} frames=${vm.screen.presented}`);
}
process.exit(status === STATUS.VM_OK || status === STATUS.VM_HALTED ? 0 : 1);
