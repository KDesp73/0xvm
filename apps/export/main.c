// SPDX-License-Identifier: MIT
#include <ctype.h>
#include <errno.h>
#include <limits.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "io/logging.h"
#include "tools.h"
#include "vm.h"
#define CLI_IMPLEMENTATION
#include "io/cli.h"

typedef enum {
    TARGET_HEADER = 0,
    TARGET_HTML,
    TARGET_LAUNCHER
} ExportTarget;

typedef struct {
    int width;
    int height;
} ExportOptions;

static const char *target_name(ExportTarget target)
{
    switch (target) {
        case TARGET_HEADER: return "header";
        case TARGET_HTML: return "html";
        case TARGET_LAUNCHER: return "launcher";
        default: return "unknown";
    }
}

static bool parse_target(const char *text, ExportTarget *out)
{
    if (!text) return false;
    if (strcmp(text, "header") == 0) { *out = TARGET_HEADER; return true; }
    if (strcmp(text, "html") == 0) { *out = TARGET_HTML; return true; }
    if (strcmp(text, "launcher") == 0) { *out = TARGET_LAUNCHER; return true; }
    return false;
}

static bool extension_is(const char *ext, const char *expected)
{
    while (*ext && *expected) {
        if (tolower((unsigned char)*ext) != tolower((unsigned char)*expected)) return false;
        ext++;
        expected++;
    }
    return *ext == '\0' && *expected == '\0';
}

static bool infer_target(const char *path, ExportTarget *out)
{
    if (!path) return false;
    const char *dot = strrchr(path, '.');
    const char *slash = path;
    for (const char *p = path; *p; p++) {
        if (*p == '/' || *p == '\\') slash = p + 1u;
    }
    if (!dot || dot <= slash || dot[1] == '\0') return false;

    const char *ext = dot + 1u;
    if (extension_is(ext, "html") || extension_is(ext, "htm")) {
        *out = TARGET_HTML;
        return true;
    }
    if (extension_is(ext, "h") || extension_is(ext, "hh") ||
        extension_is(ext, "hpp") || extension_is(ext, "hxx")) {
        *out = TARGET_HEADER;
        return true;
    }
    if (extension_is(ext, "c")) {
        *out = TARGET_LAUNCHER;
        return true;
    }
    return false;
}

static bool parse_dimension(const char *text, int *out)
{
    if (!text || !*text) return false;
    errno = 0;
    char *end = NULL;
    long value = strtol(text, &end, 10);
    if (errno != 0 || end == text || *end != '\0') return false;
    if (value < 16 || value > 4096) return false;
    *out = (int)value;
    return true;
}

static char *path_stem(const char *path)
{
    if (!path || !*path) return NULL;

    const char *base = path;
    for (const char *p = path; *p; p++) {
        if (*p == '/' || *p == '\\') base = p + 1u;
    }
    size_t len = strlen(base);
    const char *dot = strrchr(base, '.');
    if (dot && dot != base) len = (size_t)(dot - base);

    char *out = malloc(len + 1u);
    if (!out) return NULL;
    memcpy(out, base, len);
    out[len] = '\0';
    return out;
}

static char *sanitize_ident(const char *text)
{
    if (!text || !*text) text = "rom";

    size_t len = strlen(text);
    bool leading_digit = isdigit((unsigned char)text[0]) != 0;
    char *out = malloc(len + (leading_digit ? 2u : 1u));
    if (!out) return NULL;

    size_t n = 0u;
    if (leading_digit) out[n++] = '_';
    for (size_t i = 0u; i < len; i++) {
        unsigned char ch = (unsigned char)text[i];
        out[n++] = (isalnum(ch) || ch == '_') ? (char)ch : '_';
    }
    out[n] = '\0';
    return out;
}

static char *upper_ident(const char *text)
{
    size_t len = strlen(text);
    char *out = malloc(len + 1u);
    if (!out) return NULL;
    for (size_t i = 0u; i < len; i++)
        out[i] = (char)toupper((unsigned char)text[i]);
    out[len] = '\0';
    return out;
}

static char *base64_encode(const uint8_t *data, size_t len)
{
    static const char table[] =
        "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

    size_t out_len = ((len + 2u) / 3u) * 4u;
    char *out = malloc(out_len + 1u);
    if (!out) return NULL;

    size_t i = 0u, j = 0u;
    while (i + 3u <= len) {
        uint32_t v = ((uint32_t)data[i] << 16) |
                     ((uint32_t)data[i + 1u] << 8) |
                     (uint32_t)data[i + 2u];
        out[j++] = table[(v >> 18) & 0x3Fu];
        out[j++] = table[(v >> 12) & 0x3Fu];
        out[j++] = table[(v >> 6) & 0x3Fu];
        out[j++] = table[v & 0x3Fu];
        i += 3u;
    }
    if (i < len) {
        uint32_t v = (uint32_t)data[i] << 16;
        if (i + 1u < len) v |= (uint32_t)data[i + 1u] << 8;
        out[j++] = table[(v >> 18) & 0x3Fu];
        out[j++] = table[(v >> 12) & 0x3Fu];
        out[j++] = i + 1u < len ? table[(v >> 6) & 0x3Fu] : '=';
        out[j++] = '=';
    }
    out[j] = '\0';
    return out;
}

static bool write_b64_js(FILE *out, const char *name, const char *b64)
{
    const size_t chunk = 112u;
    size_t len = strlen(b64);
    if (fprintf(out, "  const %s =\n", name) < 0) return false;

    if (len == 0u) {
        return fputs("    \"\";\n", out) >= 0;
    }
    for (size_t offset = 0u; offset < len; offset += chunk) {
        size_t n = len - offset < chunk ? len - offset : chunk;
        const char *join = offset + chunk >= len ? ";\n" : " +\n";
        if (fprintf(out, "    \"%.*s\"%s", (int)n, b64 + offset, join) < 0)
            return false;
    }
    return true;
}

static void emit_lines(FILE *out, const char *const *lines)
{
    for (size_t i = 0u; lines[i]; i++) fputs(lines[i], out);
}

static bool write_bytes(FILE *out, const uint8_t *data, size_t len)
{
    for (size_t offset = 0u; offset < len; offset += 16u) {
        size_t count = len - offset < 16u ? len - offset : 16u;
        if (fputs("    ", out) < 0) return false;
        for (size_t i = 0u; i < count; i++) {
            if (fprintf(out, "%s0x%02X", i ? ", " : "", data[offset + i]) < 0)
                return false;
        }
        if (fputs(",\n", out) < 0) return false;
    }
    return true;
}

static bool write_header(const char *output, const char *rom_path,
                         const uint8_t *rom, size_t rom_len,
                         const char *symbol)
{
    char *guard = upper_ident(symbol);
    if (!guard) return false;

    char *guard_full = malloc(strlen(guard) + 3u);
    if (!guard_full) { free(guard); return false; }
    sprintf(guard_full, "%s_H", guard);

    FILE *out = fopen(output, "wb");
    if (!out) {
        ERRO("Cannot open %s for writing", output);
        free(guard);
        free(guard_full);
        return false;
    }

    bool ok = fprintf(out,
        "// SPDX-License-Identifier: MIT\n"
        "/* Generated by 0xexport from %s; do not edit. */\n"
        "#ifndef %s\n"
        "#define %s\n\n"
        "#include <stddef.h>\n\n"
        "#define %s_LEN %zuu\n"
        "static const unsigned char %s[%s_LEN] = {\n",
        rom_path, guard_full, guard_full, symbol, rom_len, symbol, symbol) >= 0;
    if (ok) ok = write_bytes(out, rom, rom_len);
    if (ok) ok = fprintf(out, "};\n\n#endif /* %s */\n", guard_full) >= 0;

    if (fclose(out) != 0) ok = false;
    if (!ok) ERRO("Cannot write %s", output);
    free(guard);
    free(guard_full);
    return ok;
}

static const char *const LAUNCHER_HEAD[] = {
    "// SPDX-License-Identifier: MIT\n",
    "/* Generated by 0xexport; do not edit. */\n",
    "/*\n",
    " * Build from the repository root:\n",
    " *   cc launcher.c build/bindings/lib0xvm.a -Iinclude -lm -o launcher\n",
    " */\n",
    "\n",
    "#include <errno.h>\n",
    "#include <inttypes.h>\n",
    "#include <stdbool.h>\n",
    "#include <stddef.h>\n",
    "#include <stdint.h>\n",
    "#include <stdio.h>\n",
    "#include <stdlib.h>\n",
    "#include <string.h>\n",
    "\n",
    "#include \"vm.h\"\n",
    "\n",
    NULL
};

static const char *const LAUNCHER_TAIL[] = {
    "\n",
    "typedef struct {\n",
    "    uint16_t puts_addr, puts_len;\n",
    "    uint16_t gets_addr, gets_max, gets_len;\n",
    "    bool debug;\n",
    "} LauncherConsole;\n",
    "\n",
    "static VmStatus launcher_read(void *ctx, VmState *vm, uint8_t port, int64_t *out)\n",
    "{\n",
    "    LauncherConsole *c = ctx;\n",
    "    (void)vm;\n",
    "\n",
    "    switch (port) {\n",
    "        case VM_SYS_VERSION:\n",
    "            *out = (int64_t)VM_ROM_VERSION;\n",
    "            return VM_OK;\n",
    "        case VM_SYS_DEBUG:\n",
    "            *out = c->debug ? 1 : 0;\n",
    "            return VM_OK;\n",
    "        case VM_SYS_CAPS:\n",
    "            *out = VM_CAPS_CONSOLE;\n",
    "            return VM_OK;\n",
    "        case VM_CONSOLE_GETC: {\n",
    "            int ch = fgetc(stdin);\n",
    "            if (ch == EOF && ferror(stdin)) return VM_ERR_IO;\n",
    "            *out = ch == EOF ? 0 : (int64_t)(unsigned char)ch;\n",
    "            return VM_OK;\n",
    "        }\n",
    "        case VM_CONSOLE_GETI: {\n",
    "            char line[128];\n",
    "            if (!fgets(line, sizeof line, stdin)) {\n",
    "                if (ferror(stdin)) return VM_ERR_IO;\n",
    "                line[0] = '\\0';\n",
    "            }\n",
    "            char *end = NULL;\n",
    "            errno = 0;\n",
    "            long long value = strtoll(line, &end, 10);\n",
    "            if (end == line || errno == ERANGE) value = 0;\n",
    "            *out = (int64_t)value;\n",
    "            return VM_OK;\n",
    "        }\n",
    "        case VM_CONSOLE_GETS_LEN:\n",
    "            *out = (int64_t)c->gets_len;\n",
    "            return VM_OK;\n",
    "        default:\n",
    "            return VM_ERR_IO;\n",
    "    }\n",
    "}\n",
    "\n",
    "static void launcher_prefix(const LauncherConsole *c, const VmState *vm)\n",
    "{\n",
    "    if (c->debug) fprintf(stderr, \"[vm tick=%\" PRIu64 \"] \", vm->ticks);\n",
    "}\n",
    "\n",
    "static VmStatus launcher_write(void *ctx, VmState *vm, uint8_t port, int64_t value)\n",
    "{\n",
    "    LauncherConsole *c = ctx;\n",
    "\n",
    "    switch (port) {\n",
    "        case VM_SYS_DEBUG:\n",
    "            c->debug = value != 0;\n",
    "            return VM_OK;\n",
    "        case VM_SYS_HALT:\n",
    "            return VM_HALTED;\n",
    "        case VM_CONSOLE_PUTC:\n",
    "            fputc((unsigned char)(uint64_t)value, stdout);\n",
    "            return fflush(stdout) == 0 ? VM_OK : VM_ERR_IO;\n",
    "        case VM_CONSOLE_PUTI:\n",
    "            launcher_prefix(c, vm);\n",
    "            fprintf(stdout, \"%\" PRId64 \"\\n\", value);\n",
    "            return fflush(stdout) == 0 ? VM_OK : VM_ERR_IO;\n",
    "        case VM_CONSOLE_PUTF:\n",
    "            launcher_prefix(c, vm);\n",
    "            fprintf(stdout, \"%.17g\\n\", vm_bits_to_f64(value));\n",
    "            return fflush(stdout) == 0 ? VM_OK : VM_ERR_IO;\n",
    "        case VM_CONSOLE_PUTS_ADDR:\n",
    "            c->puts_addr = (uint16_t)(uint64_t)value;\n",
    "            return VM_OK;\n",
    "        case VM_CONSOLE_PUTS_LEN:\n",
    "            c->puts_len = (uint16_t)(uint64_t)value;\n",
    "            return VM_OK;\n",
    "        case VM_CONSOLE_PUTS:\n",
    "            if ((uint32_t)c->puts_addr + (uint32_t)c->puts_len > VM_RAM_SIZE)\n",
    "                return VM_ERR_IO;\n",
    "            launcher_prefix(c, vm);\n",
    "            if (c->puts_len > 0u)\n",
    "                fwrite(vm->mem + c->puts_addr, 1u, c->puts_len, stdout);\n",
    "            fputc('\\n', stdout);\n",
    "            return fflush(stdout) == 0 ? VM_OK : VM_ERR_IO;\n",
    "        case VM_CONSOLE_GETS_ADDR:\n",
    "            c->gets_addr = (uint16_t)(uint64_t)value;\n",
    "            return VM_OK;\n",
    "        case VM_CONSOLE_GETS_MAX:\n",
    "            c->gets_max = (uint16_t)(uint64_t)value;\n",
    "            return VM_OK;\n",
    "        case VM_CONSOLE_GETS: {\n",
    "            if (c->gets_max == 0u ||\n",
    "                (uint32_t)c->gets_addr + (uint32_t)c->gets_max > VM_RAM_SIZE)\n",
    "                return VM_ERR_IO;\n",
    "            char *buf = malloc((size_t)c->gets_max + 1u);\n",
    "            if (!buf) return VM_ERR_IO;\n",
    "            if (!fgets(buf, (int)c->gets_max + 1, stdin)) {\n",
    "                if (ferror(stdin)) { free(buf); return VM_ERR_IO; }\n",
    "                buf[0] = '\\0';\n",
    "            }\n",
    "            size_t len = strlen(buf);\n",
    "            while (len > 0u && (buf[len - 1u] == '\\n' || buf[len - 1u] == '\\r'))\n",
    "                buf[--len] = '\\0';\n",
    "            memcpy(vm->mem + c->gets_addr, buf, len);\n",
    "            free(buf);\n",
    "            c->gets_len = (uint16_t)len;\n",
    "            return VM_OK;\n",
    "        }\n",
    "        default:\n",
    "            return VM_ERR_IO;\n",
    "    }\n",
    "}\n",
    "\n",
    "int main(void)\n",
    "{\n",
    "    VmState vm;\n",
    "    LauncherConsole console = {0};\n",
    "    VmDevice device = {&console, launcher_read, launcher_write};\n",
    "    VmStatus status;\n",
    "\n",
    "    vm_init(&vm);\n",
    "    vm_set_device(&vm, &device);\n",
    "    status = vm_load_rom(&vm, ROM, ROM_LEN);\n",
    "    if (status != VM_OK) {\n",
    "        fprintf(stderr, \"[ERRO] Embedded ROM failed: %s\\n\", vm_status_str(status));\n",
    "        return EXIT_FAILURE;\n",
    "    }\n",
    "    status = vm_run(&vm, 0);\n",
    "    fprintf(stderr, \"[%s] ticks=%\" PRIu64 \" ip=0x%04X\\n\",\n",
    "            vm_status_str(status), vm.ticks, (unsigned)vm.ip);\n",
    "    vm_free(&vm);\n",
    "    return status == VM_HALTED || status == VM_OK ? EXIT_SUCCESS : EXIT_FAILURE;\n",
    "}\n",
    NULL
};

static bool write_launcher(const char *output, const uint8_t *rom, size_t rom_len,
                           const char *symbol)
{
    FILE *out = fopen(output, "wb");
    if (!out) {
        ERRO("Cannot open %s for writing", output);
        return false;
    }

    bool ok = true;
    emit_lines(out, LAUNCHER_HEAD);
    if (ok) ok = fprintf(out,
        "#define ROM_LEN %zuu\n"
        "static const unsigned char ROM[ROM_LEN] = {\n",
        rom_len) >= 0;
    if (ok) ok = write_bytes(out, rom, rom_len);
    if (ok) ok = fputs("};\n", out) >= 0;
    if (ok) emit_lines(out, LAUNCHER_TAIL);
    if (ferror(out)) ok = false;
    if (fclose(out) != 0) ok = false;
    if (!ok) ERRO("Cannot write %s", output);
    (void)symbol;
    return ok;
}

static bool read_wasm_asset(const char *wasm_dir, const char *file,
                            uint8_t **out, size_t *out_len)
{
    size_t cap = strlen(wasm_dir) + strlen(file) + 2u;
    char *path = malloc(cap);
    if (!path) return false;
    snprintf(path, cap, "%s/%s", wasm_dir, file);

    FILE *f = fopen(path, "rb");
    if (!f) {
        ERRO("Cannot open %s; build the browser host with 'make wasm'", path);
        free(path);
        return false;
    }
    fclose(f);

    bool ok = tools_read_file(path, out, out_len);
    free(path);
    return ok;
}

static const char *const HTML_HEAD[] = {
    "<!doctype html>\n",
    "<!-- SPDX-License-Identifier: MIT -->\n",
    "<html lang=\"en\">\n",
    "<head>\n",
    "  <meta charset=\"utf-8\">\n",
    "  <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n",
    "  <title>0xvm // ",
    NULL
};

static const char *const HTML_STYLE[] = {
    "\n",
    "  <style>\n",
    "    :root {\n",
    "      color-scheme: dark;\n",
    "      --p0: #060907;\n",
    "      --p1: #F2F6F0;\n",
    "      --p2: #2A352C;\n",
    "      --p3: #B9E5AD;\n",
    "      --mono: ui-monospace, SFMono-Regular, \"SF Mono\", Menlo, Consolas, \"Liberation Mono\", monospace;\n",
    "    }\n",
    "    * { box-sizing: border-box; }\n",
    "    body { margin: 0; background: var(--p0); color: var(--p1); font: 12px/16px var(--mono); }\n",
    "    .shell { max-width: 960px; margin: 0 auto; padding: 16px; }\n",
    "    .header-strip { display: flex; justify-content: space-between; align-items: center;\n",
    "      height: 16px; padding: 0 8px; margin-bottom: 16px; background: var(--p1); color: var(--p0); }\n",
    "    .layout { display: grid; grid-template-columns: minmax(0, 1fr) 256px; gap: 24px; align-items: start; }\n",
    "    canvas { display: block; width: 640px; max-width: 100%; height: auto; background: var(--p0);\n",
    "      image-rendering: pixelated; border: 1px solid var(--p2); outline: none; }\n",
    "    canvas:focus-visible { outline: 1px solid var(--p3); outline-offset: 1px; }\n",
    "    .caption { max-width: 640px; margin: 8px 0 0; font-size: 11px; opacity: .7; }\n",
    "    .caption b { color: var(--p3); font-weight: 400; }\n",
    "    .side { min-width: 0; }\n",
    "    .row { display: flex; gap: 8px; margin-bottom: 16px; }\n",
    "    .row button { flex: 1; }\n",
    "    .block { margin-bottom: 24px; }\n",
    "    button { padding: 4px 8px; color: var(--p1); background: var(--p2); border: 1px solid var(--p2);\n",
    "      border-radius: 0; cursor: pointer; font: inherit; }\n",
    "    button.primary { color: var(--p0); background: var(--p3); border-color: var(--p3); }\n",
    "    button:hover { border-color: var(--p3); }\n",
    "    button:focus-visible { outline: 1px solid var(--p3); outline-offset: 1px; }\n",
    "    button:disabled { opacity: .5; cursor: default; }\n",
    "    .block-title { display: block; margin-bottom: 4px; font-size: 11px; color: var(--p3); }\n",
    "    .tty { height: 176px; overflow: auto; margin: 0 0 8px; padding: 8px; background: var(--p0);\n",
    "      border: 1px solid var(--p2); white-space: pre-wrap; }\n",
    "    form { display: flex; gap: 8px; }\n",
    "    form input[type=\"text\"] { flex: 1; min-width: 0; padding: 4px 8px; color: var(--p1);\n",
    "      background: var(--p0); border: 1px solid var(--p2); }\n",
    "    #status { margin-top: 16px; font-size: 11px; }\n",
    "    #status::before { content: \"■ \"; color: var(--p3); }\n",
    "    #status[data-state=\"error\"] { color: var(--p3); }\n",
    "    @media (max-width: 800px) {\n",
    "      .layout { grid-template-columns: 1fr; }\n",
    "      .side { padding-top: 16px; border-top: 1px solid var(--p2); }\n",
    "      .tty { height: 144px; }\n",
    "    }\n",
    "  </style>\n",
    "</head>\n",
    "<body>\n",
    "  <div class=\"shell\">\n",
    "    <header class=\"header-strip\"><span>0xvm</span><span>single-file export</span></header>\n",
    "    <main class=\"layout\">\n",
    "      <section>\n",
    "        <canvas id=\"screen\" width=\"320\" height=\"240\" tabindex=\"0\"></canvas>\n",
    "        <p class=\"caption\">screen <span id=\"screen-size\">320 × 240</span> · <b>esc</b> exit · pixel buffer</p>\n",
    "      </section>\n",
    "      <aside class=\"side\">\n",
    "        <div class=\"row\">\n",
    "          <button id=\"run\" class=\"primary\" disabled>Pause</button>\n",
    "          <button id=\"reset\" disabled>Restart</button>\n",
    "        </div>\n",
    "        <div class=\"block\">\n",
    "          <span class=\"block-title\">console</span>\n",
    "          <pre id=\"console\" class=\"tty\" aria-label=\"Console output\"></pre>\n",
    "          <form id=\"input-form\">\n",
    "            <input id=\"console-input\" type=\"text\" placeholder=\"input\" autocomplete=\"off\" spellcheck=\"false\">\n",
    "            <button type=\"submit\">Send</button>\n",
    "          </form>\n",
    "        </div>\n",
    "        <div id=\"status\" data-state=\"loading\" aria-live=\"polite\">loading…</div>\n",
    "      </aside>\n",
    "    </main>\n",
    "  </div>\n",
    "\n",
    NULL
};

static const char *const HTML_SCRIPT_1[] = {
    "  <script>\n",
    "  (() => {\n",
    "    \"use strict\";\n",
    "\n",
    "    const STATUS_NAMES = [\n",
    "      \"VM_OK\", \"VM_HALTED\", \"VM_ERR_BAD_IP\", \"VM_ERR_BAD_OP\",\n",
    "      \"VM_ERR_STACK_OVERFLOW\", \"VM_ERR_STACK_UNDERFLOW\", \"VM_ERR_HEAP_OVERFLOW\",\n",
    "      \"VM_ERR_BAD_ADDR\", \"VM_ERR_DIV_ZERO\", \"VM_ERR_IO\", \"VM_ERR_BAD_FRAME\",\n",
    "      \"VM_ERR_BAD_LOCAL\"\n",
    "    ];\n",
    "\n",
    NULL
};

static const char *const HTML_SCRIPT_2[] = {
    "\n",
    "    function b64ToBytes(text) {\n",
    "      const raw = atob(text);\n",
    "      const out = new Uint8Array(raw.length);\n",
    "      for (let i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);\n",
    "      return out;\n",
    "    }\n",
    "\n",
    "    function b64ToText(text) {\n",
    "      const bytes = b64ToBytes(text);\n",
    "      if (typeof TextDecoder !== \"undefined\") {\n",
    "        return new TextDecoder(\"utf-8\").decode(bytes);\n",
    "      }\n",
    "      let result = \"\";\n",
    "      for (const byte of bytes) result += String.fromCharCode(byte);\n",
    "      return result;\n",
    "    }\n",
    "\n",
    NULL
};

static const char *const HTML_SCRIPT_3[] = {
    "\n",
    "    const canvas = document.getElementById(\"screen\");\n",
    "    const ctx = canvas.getContext(\"2d\");\n",
    "    const consoleEl = document.getElementById(\"console\");\n",
    "    const statusEl = document.getElementById(\"status\");\n",
    "    const runBtn = document.getElementById(\"run\");\n",
    "    const resetBtn = document.getElementById(\"reset\");\n",
    "    const inputForm = document.getElementById(\"input-form\");\n",
    "    const consoleInput = document.getElementById(\"console-input\");\n",
    "    const screenSizeEl = document.getElementById(\"screen-size\");\n",
    "\n",
    "    let startMs = performance.now();\n",
    "    let running = false;\n",
    "    let mouseButtons = 0;\n",
    "\n",
    "    function setStatus(text, state = \"idle\") {\n",
    "      statusEl.textContent = text;\n",
    "      statusEl.dataset.state = state;\n",
    "    }\n",
    "\n",
    "    function statusState(st) {\n",
    "      if (st === 0) return \"running\";\n",
    "      if (st === 1) return \"halted\";\n",
    "      return \"error\";\n",
    "    }\n",
    "\n",
    "    function mapKey(event) {\n",
    "      switch (event.key) {\n",
    "        case \"ArrowUp\": return 1;\n",
    "        case \"ArrowDown\": return 2;\n",
    "        case \"ArrowLeft\": return 3;\n",
    "        case \"ArrowRight\": return 4;\n",
    "        case \" \": return 5;\n",
    "        case \"Enter\": return 6;\n",
    "        case \"Escape\": return 7;\n",
    "        case \"Backspace\": return 8;\n",
    "        case \"Delete\": return 9;\n",
    "        default: break;\n",
    "      }\n",
    "      if (event.key.length === 1) {\n",
    "        const code = event.key.charCodeAt(0);\n",
    "        if (code >= 32 && code <= 126) return code;\n",
    "      }\n",
    "      return 0;\n",
    "    }\n",
    "\n",
    "    function presentDirty(pixels, x, y, width, height, stride) {\n",
    "      if (width <= 0 || height <= 0) return;\n",
    "      const heap = mod.HEAPU8;\n",
    "      const image = ctx.createImageData(width, height);\n",
    "      const bytesPerRow = width * 4;\n",
    "      for (let row = 0; row < height; row++) {\n",
    "        const start = pixels + ((y + row) * stride + x) * 4;\n",
    "        image.data.set(heap.subarray(start, start + bytesPerRow), row * bytesPerRow);\n",
    "      }\n",
    "      ctx.putImageData(image, x, y);\n",
    "    }\n",
    "\n",
    "    globalThis.__0xvmHost = {\n",
    "      screen: {\n",
    "        init(width, height) {\n",
    "          canvas.width = width;\n",
    "          canvas.height = height;\n",
    "          screenSizeEl.textContent = `${width} × ${height}`;\n",
    "          ctx.imageSmoothingEnabled = false;\n",
    "          this.reset();\n",
    "          ctx.clearRect(0, 0, width, height);\n",
    "        },\n",
    "        reset() { startMs = performance.now(); },\n",
    "        now() { return performance.now() - startMs; },\n",
    "        presentDirty\n",
    "      },\n",
    "      console: {\n",
    "        write(text) {\n",
    "          consoleEl.textContent += text;\n",
    "          consoleEl.scrollTop = consoleEl.scrollHeight;\n",
    "        }\n",
    "      }\n",
    "    };\n",
    "\n",
    "    async function start() {\n",
    "      const runtimeSource = b64ToText(RUNTIME_JS_B64);\n",
    "      const create0xvm = new Function(runtimeSource + \"\\nreturn create0xvm;\")();\n",
    "      if (typeof create0xvm !== \"function\") throw new Error(\"WASM loader unavailable\");\n",
    "\n",
    "      const wasmBinary = b64ToBytes(WASM_B64);\n",
    "      mod = await create0xvm({\n",
    "        instantiateWasm(imports, receiveInstance) {\n",
    "          try {\n",
    "            const module = new WebAssembly.Module(wasmBinary);\n",
    "            receiveInstance(new WebAssembly.Instance(module, imports));\n",
    "          } catch (err) {\n",
    "            setStatus(`WASM error: ${err}`, \"error\");\n",
    "            throw err;\n",
    "          }\n",
    "          return {};\n",
    "        }\n",
    "      });\n",
    "\n",
    "      api = {\n",
    "        init: mod.cwrap(\"vmw_init\", \"number\", [\"number\", \"number\"]),\n",
    "        load: mod.cwrap(\"vmw_load\", \"number\", [\"array\", \"number\"]),\n",
    "        run: mod.cwrap(\"vmw_run\", \"number\", [\"number\"]),\n",
    "        ticks: mod.cwrap(\"vmw_ticks\", \"number\", []),\n",
    "        pushKey(code) { mod.ccall(\"vmw_push_key\", null, [\"number\"], [code]); },\n",
    "        setMouse(x, y, buttons) {\n",
    "          mod.ccall(\"vmw_set_mouse\", null, [\"number\", \"number\", \"number\"], [x, y, buttons]);\n",
    "        },\n",
    "        quit() { mod.ccall(\"vmw_request_quit\", null, [], []); },\n",
    "        consoleInput(text) { mod.ccall(\"vmw_console_input\", null, [\"string\"], [text + \"\\n\"]); }\n",
    "      };\n",
    "\n",
    "      romBytes = b64ToBytes(ROM_B64);\n",
    "      loadRom();\n",
    "      requestAnimationFrame(pump);\n",
    "    }\n",
    "\n",
    "    function loadRom() {\n",
    "      running = false;\n",
    "      mouseButtons = 0;\n",
    "      api.init(VIEW_W, VIEW_H);\n",
    "      api.setMouse(0, 0, 0);\n",
    "      consoleEl.textContent = \"\";\n",
    "      const st = api.load(Array.from(romBytes), romBytes.length);\n",
    "      setStatus(`${ROM_NAME}: ${STATUS_NAMES[st] || st}`, statusState(st));\n",
    "      running = st === 0;\n",
    "      runBtn.disabled = false;\n",
    "      resetBtn.disabled = false;\n",
    "      runBtn.textContent = running ? \"Pause\" : \"Run\";\n",
    "      canvas.focus();\n",
    "    }\n",
    "\n",
    "    function pump() {\n",
    "      if (running) {\n",
    "        const st = api.run(250000);\n",
    "        if (st === 0) {\n",
    "          setStatus(`${ROM_NAME} · Running · ${api.ticks()} ticks`, \"running\");\n",
    "        } else {\n",
    "          running = false;\n",
    "          runBtn.textContent = \"Run\";\n",
    "          setStatus(`${ROM_NAME} · ${STATUS_NAMES[st] || st} · ${api.ticks()} ticks`,\n",
    "                    statusState(st));\n",
    "        }\n",
    "      }\n",
    "      requestAnimationFrame(pump);\n",
    "    }\n",
    "\n",
    "    runBtn.addEventListener(\"click\", () => {\n",
    "      if (!api) return;\n",
    "      running = !running;\n",
    "      runBtn.textContent = running ? \"Pause\" : \"Run\";\n",
    "    });\n",
    "\n",
    "    resetBtn.addEventListener(\"click\", () => { if (api) loadRom(); });\n",
    "\n",
    "    inputForm.addEventListener(\"submit\", (event) => {\n",
    "      event.preventDefault();\n",
    "      const text = consoleInput.value;\n",
    "      consoleInput.value = \"\";\n",
    "      if (!text || !api) return;\n",
    "      api.consoleInput(text);\n",
    "      if (!running) {\n",
    "        running = true;\n",
    "        runBtn.textContent = \"Pause\";\n",
    "      }\n",
    "    });\n",
    "\n",
    "    window.addEventListener(\"keydown\", (event) => {\n",
    "      if (!api || (event.target.closest && event.target.closest(\"form\"))) return;\n",
    "      const code = mapKey(event);\n",
    "      if (code !== 0) {\n",
    "        api.pushKey(code);\n",
    "        event.preventDefault();\n",
    "      }\n",
    "    });\n",
    "\n",
    "    function canvasPoint(event) {\n",
    "      const rect = canvas.getBoundingClientRect();\n",
    "      if (rect.width === 0 || rect.height === 0) return null;\n",
    "      return {\n",
    "        x: Math.floor((event.clientX - rect.left) * VIEW_W / rect.width),\n",
    "        y: Math.floor((event.clientY - rect.top) * VIEW_H / rect.height)\n",
    "      };\n",
    "    }\n",
    "\n",
    "    canvas.addEventListener(\"pointermove\", (event) => {\n",
    "      if (!api) return;\n",
    "      const p = canvasPoint(event);\n",
    "      if (!p) return;\n",
    "      mouseButtons = event.buttons & 7;\n",
    "      api.setMouse(p.x, p.y, mouseButtons);\n",
    "    });\n",
    "\n",
    "    canvas.addEventListener(\"pointerdown\", (event) => {\n",
    "      if (!api) return;\n",
    "      canvas.focus();\n",
    "      const p = canvasPoint(event);\n",
    "      if (!p) return;\n",
    "      mouseButtons = event.buttons & 7;\n",
    "      api.setMouse(p.x, p.y, mouseButtons);\n",
    "      event.preventDefault();\n",
    "    });\n",
    "\n",
    "    canvas.addEventListener(\"pointerup\", (event) => {\n",
    "      if (!api) return;\n",
    "      const p = canvasPoint(event);\n",
    "      if (!p) return;\n",
    "      mouseButtons = event.buttons & 7;\n",
    "      api.setMouse(p.x, p.y, mouseButtons);\n",
    "    });\n",
    "\n",
    "    canvas.addEventListener(\"pointerleave\", () => {\n",
    "      if (!api) return;\n",
    "      mouseButtons = 0;\n",
    "      api.setMouse(0, 0, 0);\n",
    "    });\n",
    "\n",
    "    window.addEventListener(\"beforeunload\", () => { if (api) api.quit(); });\n",
    "\n",
    "    start().catch((err) => setStatus(String(err), \"error\"));\n",
    "  })();\n",
    "  </script>\n",
    "</body>\n",
    "</html>\n",
    NULL
};

static bool write_html(const char *output, const uint8_t *rom, size_t rom_len,
                       const char *rom_name, const char *wasm_dir,
                       const ExportOptions *opts)
{
    uint8_t *runtime_js = NULL, *wasm = NULL;
    size_t runtime_js_len = 0u, wasm_len = 0u;
    if (!read_wasm_asset(wasm_dir, "0xvm-wasm.js", &runtime_js, &runtime_js_len) ||
        !read_wasm_asset(wasm_dir, "0xvm-wasm.wasm", &wasm, &wasm_len)) {
        free(runtime_js);
        free(wasm);
        return false;
    }
    if (wasm_len < 4u || wasm[0] != 0u || wasm[1] != 0x61u ||
        wasm[2] != 0x73u || wasm[3] != 0x6Du) {
        ERRO("%s/0xvm-wasm.wasm is not a WebAssembly module", wasm_dir);
        free(runtime_js);
        free(wasm);
        return false;
    }

    char *runtime_b64 = base64_encode(runtime_js, runtime_js_len);
    char *wasm_b64 = base64_encode(wasm, wasm_len);
    char *rom_b64 = base64_encode(rom, rom_len);
    free(runtime_js);
    free(wasm);
    if (!runtime_b64 || !wasm_b64 || !rom_b64) {
        ERRO("Out of memory encoding export assets");
        free(runtime_b64);
        free(wasm_b64);
        free(rom_b64);
        return false;
    }

    FILE *out = fopen(output, "wb");
    if (!out) {
        ERRO("Cannot open %s for writing", output);
        free(runtime_b64);
        free(wasm_b64);
        free(rom_b64);
        return false;
    }

    bool ok = true;
    emit_lines(out, HTML_HEAD);
    if (ok) ok = fprintf(out, "%s</title>\n", rom_name) >= 0;
    if (ok) emit_lines(out, HTML_STYLE);
    if (ok) emit_lines(out, HTML_SCRIPT_1);
    if (ok) ok = fprintf(out,
        "    const VIEW_W = %d;\n"
        "    const VIEW_H = %d;\n"
        "    const ROM_NAME = \"%s\";\n"
        "\n", opts->width, opts->height, rom_name) >= 0;
    if (ok) ok = write_b64_js(out, "RUNTIME_JS_B64", runtime_b64);
    if (ok) ok = fputs("\n", out) >= 0;
    if (ok) ok = write_b64_js(out, "WASM_B64", wasm_b64);
    if (ok) ok = fputs("\n", out) >= 0;
    if (ok) ok = write_b64_js(out, "ROM_B64", rom_b64);
    if (ok) emit_lines(out, HTML_SCRIPT_2);
    if (ok) ok = fputs("    let mod = null;\n    let api = null;\n    let romBytes = null;\n", out) >= 0;
    if (ok) emit_lines(out, HTML_SCRIPT_3);
    if (ferror(out)) ok = false;
    if (fclose(out) != 0) ok = false;
    if (!ok) ERRO("Cannot write %s", output);

    free(runtime_b64);
    free(wasm_b64);
    free(rom_b64);
    return ok;
}

int main(int argc, char **argv)
{
    cli_args_t args = cli_args_make(
        cli_arg_new('h', "help", "Print this help message", no_argument),
        cli_arg_new('v', "version", "Print the program version", no_argument),
        cli_arg_new('o', "output", "Output file path (required)", required_argument),
        cli_arg_new('t', "target", "Export target: header, html, or launcher (default: inferred from OUT)", required_argument),
        cli_arg_new('n', "name", "ROM symbol/display name (default: output stem)", required_argument),
        cli_arg_new('w', "wasm-dir", "Directory with 0xvm-wasm.js/.wasm for html", required_argument),
        cli_arg_new('W', "width", "HTML framebuffer width (16..4096, default 320)", required_argument),
        cli_arg_new('H', "height", "HTML framebuffer height (16..4096, default 240)", required_argument),
        NULL
    );

    const char *output = NULL;
    const char *target_arg = NULL;
    const char *name = NULL;
    const char *wasm_dir = "build";
    ExportOptions view = {320, 240};
    int opt;
    LOOP_ARGS(opt, args) {
        switch (opt) {
            case 'h':
                cli_help(args, NULL, "0xexport ROM -o OUT [--target TARGET]",
                         "Targets:\n"
                         "  header   C array header for embedding the ROM\n"
                         "  html     single-file HTML host with the ROM and WASM runtime embedded\n"
                         "  launcher generated C launcher source using lib0xvm\n"
                         "\n"
                         "If --target is omitted, infer it from OUT: .html/.htm, .h/.hh/.hpp/.hxx,\n"
                         "or .c. HTML export needs build/0xvm-wasm.js and build/0xvm-wasm.wasm.");
                cli_args_free(&args);
                return EXIT_SUCCESS;
            case 'v':
                tools_print_version("0xexport");
                cli_args_free(&args);
                return EXIT_SUCCESS;
            case 'o': output = optarg; break;
            case 't': target_arg = optarg; break;
            case 'n': name = optarg; break;
            case 'w': wasm_dir = optarg; break;
            case 'W':
                if (!parse_dimension(optarg, &view.width)) {
                    ERRO("Invalid width '%s' (expected 16..4096)", optarg);
                    cli_args_free(&args);
                    return EXIT_FAILURE;
                }
                break;
            case 'H':
                if (!parse_dimension(optarg, &view.height)) {
                    ERRO("Invalid height '%s' (expected 16..4096)", optarg);
                    cli_args_free(&args);
                    return EXIT_FAILURE;
                }
                break;
            default: break;
        }
    }
    cli_args_free(&args);

    const char *rom_path = NULL;
    if (optind < argc) rom_path = argv[optind++];
    if (!rom_path || optind < argc || !output) {
        ERRO("Usage: 0xexport ROM -o OUT [--target header|html|launcher]");
        return EXIT_FAILURE;
    }

    ExportTarget target;
    if (target_arg) {
        if (!parse_target(target_arg, &target)) {
            ERRO("Unknown export target '%s'", target_arg);
            return EXIT_FAILURE;
        }
    } else if (!infer_target(output, &target)) {
        ERRO("Cannot infer export target from '%s'; use --target header|html|launcher",
             output);
        return EXIT_FAILURE;
    }

    uint8_t *rom = NULL;
    size_t rom_len = 0u;
    if (!tools_read_file(rom_path, &rom, &rom_len)) return EXIT_FAILURE;
    if (!tools_is_rom(rom, rom_len)) {
        ERRO("%s is not a VMIM ROM", rom_path);
        free(rom);
        return EXIT_FAILURE;
    }

    VmState vm;
    vm_init(&vm);
    VmStatus st = vm_load_rom(&vm, rom, rom_len);
    vm_free(&vm);
    if (st != VM_OK) {
        ERRO("Invalid ROM %s: %s", rom_path, vm_status_str(st));
        free(rom);
        return EXIT_FAILURE;
    }

    char *stem = path_stem(name ? name : output);
    if (!stem && name) stem = path_stem(rom_path);
    char *display = sanitize_ident(stem ? stem : "rom");
    char *symbol = upper_ident(display);
    free(stem);
    if (!display || !symbol) {
        ERRO("Out of memory");
        free(display);
        free(symbol);
        free(rom);
        return EXIT_FAILURE;
    }

    bool ok = false;
    switch (target) {
        case TARGET_HEADER:
            ok = write_header(output, rom_path, rom, rom_len, symbol);
            break;
        case TARGET_HTML:
            ok = write_html(output, rom, rom_len, display, wasm_dir, &view);
            break;
        case TARGET_LAUNCHER:
            ok = write_launcher(output, rom, rom_len, symbol);
            break;
    }
    if (ok) INFO("Wrote %s target %s (%zu bytes)", output, target_name(target), rom_len);

    free(symbol);
    free(display);
    free(rom);
    return ok ? EXIT_SUCCESS : EXIT_FAILURE;
}
