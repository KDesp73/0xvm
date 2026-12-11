// SPDX-License-Identifier: MIT
/**
 * JavaScript embedding API for 0xvm.
 *
 * The binding drives the Emscripten host in `build/0xvm-wasm.js`. It works in
 * browsers and Node and exposes the generated framebuffer as RGBA bytes. Use it
 * to run a ROM inside an app, a canvas player, or a headless test.
 *
 * @example
 * import { createVm } from './0xvm.mjs';
 * const vm = await createVm();
 * vm.load(await (await fetch('build/snake.rom')).arrayBuffer());
 * vm.screen.onFrame = (screen) => render(screen);
 * vm.run(250000);
 */

const STATUS = Object.freeze({
  VM_OK: 0,
  VM_HALTED: 1,
  VM_ERR_BAD_IP: 2,
  VM_ERR_BAD_OP: 3,
  VM_ERR_STACK_OVERFLOW: 4,
  VM_ERR_STACK_UNDERFLOW: 5,
  VM_ERR_HEAP_OVERFLOW: 6,
  VM_ERR_BAD_ADDR: 7,
  VM_ERR_DIV_ZERO: 8,
  VM_ERR_IO: 9,
  VM_ERR_BAD_FRAME: 10,
  VM_ERR_BAD_LOCAL: 11
});

const STATUS_NAMES = Object.freeze([
  'VM_OK',
  'VM_HALTED',
  'VM_ERR_BAD_IP',
  'VM_ERR_BAD_OP',
  'VM_ERR_STACK_OVERFLOW',
  'VM_ERR_STACK_UNDERFLOW',
  'VM_ERR_HEAP_OVERFLOW',
  'VM_ERR_BAD_ADDR',
  'VM_ERR_DIV_ZERO',
  'VM_ERR_IO',
  'VM_ERR_BAD_FRAME',
  'VM_ERR_BAD_LOCAL'
]);

function statusName(status) {
  return STATUS_NAMES[status] || `UNKNOWN(${status})`;
}

function toBytes(value) {
  if (value instanceof Uint8Array) return value;
  if (value instanceof ArrayBuffer) return new Uint8Array(value);
  if (ArrayBuffer.isView(value)) {
    return new Uint8Array(value.buffer, value.byteOffset, value.byteLength);
  }
  return Uint8Array.from(value);
}

function asUrl(value, base) {
  if (value instanceof URL) return value;
  return new URL(value, base);
}

/**
 * Load and instantiate the Emscripten host module.
 *
 * @param {object} [options]
 * @param {string|URL} [options.modulePath] Path/URL to `0xvm-wasm.js`.
 * @param {string|URL} [options.wasmPath] Path/URL to `0xvm-wasm.wasm`.
 * @returns {Promise<object>} The Emscripten module instance.
 */
export async function loadWasmModule(options = {}) {
  const moduleUrl = options.modulePath
    ? asUrl(options.modulePath, import.meta.url)
    : new URL('../../build/0xvm-wasm.js', import.meta.url);
  const wasmUrl = options.wasmPath
    ? asUrl(options.wasmPath, import.meta.url)
    : new URL(moduleUrl.href.replace(/[^/]*$/, '0xvm-wasm.wasm'));

  const namespace = await import(moduleUrl.href);
  const factory = namespace.default ?? namespace.create0xvm ?? globalThis.create0xvm;
  if (typeof factory !== 'function') {
    throw new TypeError(`${moduleUrl.href} does not export create0xvm`);
  }
  return factory({
    locateFile(path) {
      return path.endsWith('.wasm') ? wasmUrl.href : path;
    }
  });
}

/** RGBA framebuffer and Screen device state. */
export class Screen {
  constructor(width = 320, height = 240) {
    this.width = width;
    this.height = height;
    this.data = new Uint8ClampedArray(width * height * 4);
    this.presented = 0;
    this.current = [0, 0, 0];
    this.startMs = Date.now();
    this.onFrame = null;
    this.module = null;
    this.init(width, height);
  }

  init(width, height) {
    this.width = width;
    this.height = height;
    this.data = new Uint8ClampedArray(width * height * 4);
    this.current = [0, 0, 0];
    this.reset();
    this.clear();
  }

  reset() {
    this.startMs = Date.now();
  }

  now() {
    return Date.now() - this.startMs;
  }

  color(r, g, b) {
    this.current = [r & 0xff, g & 0xff, b & 0xff];
  }

  pixel(x, y) {
    if (x < 0 || y < 0 || x >= this.width || y >= this.height) return;
    const i = (y * this.width + x) * 4;
    this.data[i] = this.current[0];
    this.data[i + 1] = this.current[1];
    this.data[i + 2] = this.current[2];
    this.data[i + 3] = 255;
  }

  clear() {
    const [r, g, b] = this.current;
    for (let i = 0; i < this.data.length; i += 4) {
      this.data[i] = r;
      this.data[i + 1] = g;
      this.data[i + 2] = b;
      this.data[i + 3] = 255;
    }
  }

  draw() {
    this.presented += 1;
    if (this.onFrame) this.onFrame(this);
  }

  /* Called by the WASM screen device on DRAW. The C side owns the real
   * framebuffer; mirror only the dirty region into `data` so getPixel and
   * toImageData keep working. */
  presentDirty(pixels, x, y, width, height, stride) {
    const heap = this.module && this.module.HEAPU8;
    if (heap && width > 0 && height > 0) {
      const bytesPerRow = width * 4;
      for (let row = 0; row < height; row++) {
        const start = pixels + ((y + row) * stride + x) * 4;
        const dst = ((y + row) * this.width + x) * 4;
        this.data.set(heap.subarray(start, start + bytesPerRow), dst);
      }
    }
    this.draw();
  }

  getPixel(x, y) {
    if (x < 0 || y < 0 || x >= this.width || y >= this.height) return null;
    const i = (y * this.width + x) * 4;
    return Array.from(this.data.slice(i, i + 4));
  }

  /** Return browser `ImageData` when available. */
  toImageData() {
    if (typeof ImageData === 'undefined') {
      throw new Error('ImageData is only available in browsers');
    }
    return new ImageData(new Uint8ClampedArray(this.data), this.width, this.height);
  }

  /** Draw the current framebuffer into a 2D canvas context. */
  present(context) {
    if (!context) throw new Error('present() needs a 2D canvas context');
    context.putImageData(this.toImageData(), 0, 0);
  }
}

/** Console output sink. */
export class Console {
  constructor() {
    this.text = '';
    this.onWrite = null;
  }

  write(text) {
    this.text += text;
    if (this.onWrite) this.onWrite(text);
  }

  clear() {
    this.text = '';
  }
}

/**
 * One 0xvm instance.
 *
 * Prefer {@link createVm}. Constructing `Vm` directly is useful when the host
 * already owns an Emscripten module instance.
 */
export class Vm {
  constructor(module, options = {}) {
    if (!module) throw new TypeError('Vm needs an Emscripten module instance');
    this.module = module;
    this.width = options.width ?? 320;
    this.height = options.height ?? 240;
    this.status = STATUS.VM_OK;
    this.screen = new Screen(this.width, this.height);
    this.screen.module = module;
    if (options.onFrame) this.screen.onFrame = options.onFrame;
    this.console = new Console();
    if (options.onOutput) this.console.onWrite = options.onOutput;
    this.host = { screen: this.screen, console: this.console };

    const cwrap = module.cwrap.bind(module);
    this._api = {
      init: cwrap('vmw_init', 'number', ['number', 'number']),
      run: cwrap('vmw_run', 'number', ['number']),
      step: cwrap('vmw_step', 'number', []),
      status: cwrap('vmw_status', 'number', []),
      ticks: cwrap('vmw_ticks', 'number', []),
      ip: cwrap('vmw_ip', 'number', []),
      sp: cwrap('vmw_sp', 'number', []),
      peek8: cwrap('vmw_peek8', 'number', ['number']),
      mem: cwrap('vmw_mem', 'number', []),
      memLen: cwrap('vmw_mem_len', 'number', []),
      bootRom: cwrap('vmw_boot_rom', 'number', []),
      bootRomLen: cwrap('vmw_boot_rom_len', 'number', []),
      load: (bytes) => module.ccall('vmw_load', 'number', ['array', 'number'],
        [Array.from(bytes), bytes.length]),
      pushKey: (code) => module.ccall('vmw_push_key', null, ['number'], [code]),
      setMouse: (x, y, buttons) => module.ccall('vmw_set_mouse', null,
        ['number', 'number', 'number'], [x, y, buttons]),
      requestQuit: () => module.ccall('vmw_request_quit', null, [], []),
      input: (text) => module.ccall('vmw_console_input', null, ['string'], [text]),
      setDebug: (enabled) => module.ccall('vmw_set_debug', null, ['number'],
        [enabled ? 1 : 0])
    };
  }

  /** Install the host hooks and initialize the VM. */
  init(width = this.width, height = this.height) {
    this.width = width;
    this.height = height;
    const status = this._withHost(() => this._api.init(width, height));
    this.status = status;
    return status;
  }

  _withHost(fn) {
    const previous = globalThis.__0xvmHost;
    globalThis.__0xvmHost = this.host;
    try {
      return fn();
    } finally {
      if (previous === undefined) delete globalThis.__0xvmHost;
      else globalThis.__0xvmHost = previous;
    }
  }

  /** Load a complete VMIM ROM. */
  load(bytes) {
    const data = toBytes(bytes);
    this.console.clear();
    const status = this._withHost(() => this._api.load(data));
    this.status = status;
    return status;
  }

  /** Run until halt/error, or for at most `maxSteps` instructions. */
  run(maxSteps = 250000) {
    const status = this._withHost(() => this._api.run(maxSteps));
    this.status = status;
    return status;
  }

  step() {
    const status = this._withHost(() => this._api.step());
    this.status = status;
    return status;
  }

  get statusName() {
    return statusName(this.status);
  }

  get ticks() {
    return this._api.ticks();
  }

  get ip() {
    return this._api.ip();
  }

  get sp() {
    return this._api.sp();
  }

  peek8(addr) {
    return this._api.peek8(addr);
  }

  /** Copy bytes out of VM RAM. */
  readMemory(addr, length) {
    const base = this._api.mem();
    const end = Math.min(this._api.memLen(), addr + length);
    return this.module.HEAPU8.slice(base + addr, base + end);
  }

  /** Patch VM RAM. */
  writeMemory(addr, bytes) {
    const data = toBytes(bytes);
    const base = this._api.mem();
    const end = Math.min(this._api.memLen(), addr + data.length);
    this.module.HEAPU8.set(data.subarray(0, end - addr), base + addr);
  }

  /** The baked-in boot ROM bytes. */
  bootRom() {
    const ptr = this._api.bootRom();
    const len = this._api.bootRomLen();
    return this.module.HEAPU8.slice(ptr, ptr + len);
  }

  loadBootRom() {
    return this.load(this.bootRom());
  }

  /** Queue raw Console input bytes. */
  feedInput(text) {
    this._api.input(String(text));
  }

  /** Queue one complete Console input line. */
  sendLine(text = '') {
    this._api.input(`${text}\n`);
  }

  pushKey(code) {
    this._api.pushKey(code);
  }

  setMouse(x, y, buttons = 0) {
    this._api.setMouse(x, y, buttons);
  }

  requestQuit() {
    this._api.requestQuit();
  }

  setDebug(enabled) {
    this._api.setDebug(enabled);
  }

  reset() {
    this.console.clear();
    return this.init(this.width, this.height);
  }
}

/**
 * Create and initialize a VM.
 *
 * Pass either `module` (an existing Emscripten instance), `createModule`
 * (a function returning one), or let the helper load `build/0xvm-wasm.js`.
 *
 * @param {object} [options]
 * @returns {Promise<Vm>}
 */
export async function createVm(options = {}) {
  let module = options.module;
  if (!module) {
    if (options.createModule) {
      module = await options.createModule();
    } else {
      module = await loadWasmModule(options);
    }
  }
  const vm = new Vm(module, options);
  const status = vm.init(options.width ?? 320, options.height ?? 240);
  if (status !== STATUS.VM_OK) {
    throw new Error(`0xvm init failed: ${statusName(status)}`);
  }
  return vm;
}

export { STATUS, STATUS_NAMES, statusName };
export default createVm;
