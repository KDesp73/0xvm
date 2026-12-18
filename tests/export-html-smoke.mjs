// SPDX-License-Identifier: MIT
// Smoke-run the inline script from a single-file 0xexport HTML page under Node.
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, resolve } from 'node:path';

const [htmlPath] = process.argv.slice(2);
if (!htmlPath) {
  console.error('usage: node tests/export-html-smoke.mjs HTML');
  process.exit(2);
}

const html = readFileSync(htmlPath, 'utf8');
const match = html.match(/<script>([\s\S]*?)<\/script>/);
if (!match) {
  console.error('FAIL exported HTML has no inline script');
  process.exit(1);
}

/* Emscripten's generated runtime takes its Node branch when process exists. */
globalThis.require = createRequire(import.meta.url);
globalThis.__filename = resolve(htmlPath);
globalThis.__dirname = dirname(resolve(htmlPath));

const elements = {};
const makeElement = (extra = {}) => ({
  textContent: '', dataset: {}, disabled: false, value: '',
  scrollTop: 0, scrollHeight: 0, addEventListener() {}, focus() {}, ...extra
});
const context = {
  imageSmoothingEnabled: false,
  clearRect() {},
  createImageData(width, height) {
    return { data: new Uint8ClampedArray(width * height * 4) };
  },
  putImageData() {}
};

elements.screen = makeElement({
  width: 320,
  height: 240,
  getContext: () => context,
  getBoundingClientRect: () => ({ left: 0, top: 0, width: 320, height: 240 })
});
for (const id of ['console', 'status', 'run', 'reset', 'input-form',
                  'console-input', 'screen-size']) {
  elements[id] = makeElement();
}
elements.status.textContent = 'loading…';

globalThis.document = {
  getElementById: (id) => elements[id],
  addEventListener() {}
};
globalThis.window = { addEventListener() {} };
globalThis.performance = { now: () => Date.now() };
globalThis.requestAnimationFrame = () => 0;

new Function(match[1])();

const deadline = Date.now() + 10000;
while (elements.status.textContent === 'loading…' && Date.now() < deadline) {
  await new Promise((done) => setTimeout(done, 20));
}
const status = elements.status.textContent;
if (status === 'loading…' || status.includes('Error') || status.includes('error')) {
  console.error(`FAIL exported HTML did not start: ${status}`);
  process.exit(1);
}
console.log(`html export smoke: ${status}`);
