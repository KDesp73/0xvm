// SPDX-License-Identifier: MIT
/* libFuzzer entry point for the assembler, ROM loader, and VM.
 *
 * Each input is tried as assembly source, as a VMIM ROM, and as a raw image
 * payload. Device callbacks are inert so fuzzed programs never touch real IO.
 * Build and run with `make fuzz`. */
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#include "asm.h"
#include "vm.h"

#define FUZZ_MAX_STEPS 1000u

static VmStatus fuzz_read(void *ctx, struct VmState *vm, uint8_t port,
                          int64_t *out)
{
    (void)ctx;
    (void)vm;
    (void)port;
    *out = 0;
    return VM_OK;
}

static VmStatus fuzz_write(void *ctx, struct VmState *vm, uint8_t port,
                           int64_t value)
{
    (void)ctx;
    (void)vm;
    (void)port;
    (void)value;
    return VM_OK;
}

static void run_rom(const uint8_t *rom, size_t len)
{
    VmState vm;
    VmDevice dev = {NULL, fuzz_read, fuzz_write};

    vm_init(&vm);
    vm_set_device(&vm, &dev);
    if (vm_load_rom(&vm, rom, len) == VM_OK)
        vm_run(&vm, FUZZ_MAX_STEPS);
}

static void run_image(const uint8_t *payload, size_t len, uint16_t offset)
{
    VmState vm;
    VmDevice dev = {NULL, fuzz_read, fuzz_write};
    uint16_t entry;

    if (len == 0u) return;
    entry = (uint16_t)(VM_IMAGE_START + offset % len);
    vm_init(&vm);
    vm_set_device(&vm, &dev);
    if (vm_load_image(&vm, payload, len, entry) == VM_OK)
        vm_run(&vm, FUZZ_MAX_STEPS);
}

int LLVMFuzzerTestOneInput(const uint8_t *data, size_t size)
{
    char *source;
    AsmProgram prog;

    if (size == 0u) return 0;

    /* Path 1: arbitrary text through the assembler, then execute the ROM. */
    source = malloc(size + 1u);
    if (source == NULL) return 0;
    memcpy(source, data, size);
    source[size] = '\0';

    asm_program_init(&prog);
    if (asm_parse_string(&prog, source) == 0) {
        uint8_t rom[VM_ROM_HEADER_SIZE + VM_IMAGE_MAX];
        size_t rom_len = 0u;
        if (asm_make_rom(&prog, rom, sizeof rom, &rom_len) == 0)
            run_rom(rom, rom_len);
    }
    asm_program_free(&prog);
    free(source);

    /* Path 2: arbitrary bytes through the ROM loader. */
    run_rom(data, size);

    /* Path 3: arbitrary bytes as a raw image, with a bounded entry point. */
    if (size > 2u) {
        uint16_t offset = (uint16_t)((data[0] << 8) | data[1]);
        run_image(data + 2u, size - 2u, offset);
    }
    return 0;
}

/* Fallback driver for toolchains without a libFuzzer runtime. */
#ifdef FUZZ_STANDALONE
#include <stdio.h>

#ifndef FUZZ_STANDALONE_ITERS
#define FUZZ_STANDALONE_ITERS 20000u
#endif

int main(int argc, char **argv)
{
    static uint8_t buf[4096];
    uint64_t state = 0x9E3779B97F4A7C15ull;

    for (int i = 1; i < argc; i++) {
        FILE *file = fopen(argv[i], "rb");
        if (file == NULL) continue;
        size_t len = fread(buf, 1u, sizeof buf, file);
        fclose(file);
        LLVMFuzzerTestOneInput(buf, len);
    }

    for (unsigned i = 0u; i < FUZZ_STANDALONE_ITERS; i++) {
        size_t len;
        state = state * 6364136223846793005ull + 1442695040888963407ull;
        len = (size_t)((state >> 33u) % (sizeof buf + 1u));
        for (size_t j = 0u; j < len; j++) {
            state = state * 6364136223846793005ull + 1442695040888963407ull;
            buf[j] = (uint8_t)(state >> 33u);
        }
        LLVMFuzzerTestOneInput(buf, len);
    }
    return 0;
}
#endif /* FUZZ_STANDALONE */
