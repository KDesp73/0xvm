// SPDX-License-Identifier: MIT
#include <inttypes.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "asm.h"
#include "io/logging.h"
#include "tools.h"
#include "vm.h"
#define CLI_IMPLEMENTATION
#include "io/cli.h"

typedef struct {
    const char *name;
    const char *path;
    size_t line;
    uint16_t addr;
    uint16_t size;
    const char *section;
} SymRow;

static int cmp_sym_row(const void *a, const void *b)
{
    const SymRow *sa = (const SymRow *)a;
    const SymRow *sb = (const SymRow *)b;
    if (sa->addr != sb->addr) return (sa->addr > sb->addr) - (sa->addr < sb->addr);
    /* Larger symbol first so a zero-size alias sorts after its owner. */
    if (sa->size != sb->size) return (sa->size < sb->size) - (sa->size > sb->size);
    return strcmp(sa->name, sb->name);
}

static uint16_t payload_code_start(const uint8_t *payload, size_t payload_len)
{
    if (payload_len >= 3u && payload[0] == OP_JMP) {
        return (uint16_t)(((uint16_t)payload[1] << 8) | (uint16_t)payload[2]);
    }
    return (uint16_t)VM_IMAGE_START;
}

static void print_headroom(size_t payload_len)
{
    size_t rom_len = VM_ROM_HEADER_SIZE + payload_len;
    size_t payload_free = (size_t)VM_IMAGE_MAX - payload_len;
    size_t rom_free = (size_t)VM_ROM_HEADER_SIZE + (size_t)VM_IMAGE_MAX - rom_len;
    printf("ROM size:  %zu bytes\n", rom_len);
    printf("Payload:   %zu / %u bytes (%zu free)\n",
           payload_len, (unsigned)VM_IMAGE_MAX, payload_free);
    printf("ROM max:   %zu / %u bytes (%zu free)\n",
           rom_len, (unsigned)(VM_ROM_HEADER_SIZE + VM_IMAGE_MAX), rom_free);
}

static void print_sections(uint16_t code_start, uint16_t image_end)
{
    uint16_t data_start = (uint16_t)(VM_IMAGE_START + 3u);
    uint16_t data_bytes = code_start > data_start ? (uint16_t)(code_start - data_start) : 0u;
    uint16_t code_bytes = image_end > code_start ? (uint16_t)(image_end - code_start) : 0u;
    printf("Entry:     0x%04X\n", (unsigned)VM_IMAGE_START);
    printf("Code:      0x%04X..0x%04X (%u bytes)\n",
           (unsigned)code_start, (unsigned)image_end, (unsigned)code_bytes);
    printf("Data:      0x%04X..0x%04X (%u bytes)\n",
           (unsigned)data_start, (unsigned)code_start, (unsigned)data_bytes);
}

static int report_symbols(const AsmProgram *prog, uint16_t image_end, bool show_all)
{
    size_t count = 0u;
    for (size_t i = 0u; i < prog->symbol_count; i++) {
        if (prog->symbols[i].kind == ASM_SYM_LABEL) count++;
    }
    if (count == 0u) {
        printf("\nNo label symbols.\n");
        return EXIT_SUCCESS;
    }

    SymRow *rows = calloc(count, sizeof *rows);
    if (!rows) {
        ERRO("Out of memory");
        return EXIT_FAILURE;
    }
    size_t n = 0u;
    for (size_t i = 0u; i < prog->symbol_count; i++) {
        const AsmSymbol *sym = &prog->symbols[i];
        if (sym->kind != ASM_SYM_LABEL) continue;
        rows[n].name = sym->name;
        rows[n].path = sym->path ? sym->path : "";
        rows[n].line = sym->line;
        rows[n].addr = (uint16_t)sym->value;
        rows[n].size = 0u;
        rows[n].section = "";
        n++;
    }
    qsort(rows, n, sizeof *rows, cmp_sym_row);

    uint16_t code_start = payload_code_start(prog->bytes, prog->len);
    for (size_t i = 0u; i < n; i++) {
        uint16_t next = image_end;
        for (size_t j = i + 1u; j < n; j++) {
            if (rows[j].addr > rows[i].addr) {
                next = rows[j].addr;
                break;
            }
        }
        if (next < rows[i].addr) next = rows[i].addr;
        if (next > image_end) next = image_end;
        rows[i].size = (uint16_t)(next - rows[i].addr);
        if (rows[i].addr >= code_start) rows[i].section = "code";
        else if (rows[i].addr >= (uint16_t)(VM_IMAGE_START + 3u)) rows[i].section = "data";
        else rows[i].section = "entry";
    }

    printf("\nSymbols (by address):\n");
    printf("%-24s %7s %7s %-5s %s\n", "NAME", "ADDR", "SIZE", "KIND", "SOURCE");
    for (size_t i = 0u; i < n; i++) {
        if (!show_all && rows[i].size == 0u) continue;
        printf("%-24s 0x%04X %7u %-5s",
               rows[i].name, (unsigned)rows[i].addr, (unsigned)rows[i].size, rows[i].section);
        if (rows[i].path && *rows[i].path) {
            printf(" %s", rows[i].path);
            if (rows[i].line) printf(":%zu", rows[i].line);
        }
        printf("\n");
    }
    if (!show_all) {
        size_t hidden = 0u;
        for (size_t i = 0u; i < n; i++) if (rows[i].size == 0u) hidden++;
        if (hidden) printf("(%zu zero-size alias symbols hidden; use -a to show)\n", hidden);
    }

    free(rows);
    return EXIT_SUCCESS;
}

static int report_source(const char *path, bool show_all,
                         const char *const *include_dirs, size_t include_dir_count)
{
    AsmProgram program;
    if (!tools_assemble_file_ex(path, &program, include_dirs, include_dir_count))
        return EXIT_FAILURE;

    uint8_t rom[VM_ROM_HEADER_SIZE + VM_IMAGE_MAX];
    size_t rom_len = 0u;
    if (asm_make_rom(&program, rom, sizeof rom, &rom_len) != 0) {
        ERRO("Cannot encode ROM for %s: %s", path, program.error);
        asm_program_free(&program);
        return EXIT_FAILURE;
    }

    printf("Input:     %s\n", path);
    print_headroom(program.len);
    uint16_t code_start = payload_code_start(program.bytes, program.len);
    uint16_t image_end = (uint16_t)(VM_IMAGE_START + (uint16_t)program.len);
    print_sections(code_start, image_end);

    int rc = report_symbols(&program, image_end, show_all);
    asm_program_free(&program);
    return rc;
}

static int report_rom(const char *path, const char *symbols_path, bool show_all,
                      const char *const *include_dirs, size_t include_dir_count)
{
    uint8_t *buf = NULL;
    size_t len = 0u;
    if (!tools_read_file(path, &buf, &len)) return EXIT_FAILURE;
    if (!tools_is_rom(buf, len)) {
        ERRO("%s is not a VMIM ROM", path);
        free(buf);
        return EXIT_FAILURE;
    }

    VmState vm;
    vm_init(&vm);
    VmStatus st = vm_load_rom(&vm, buf, len);
    if (st != VM_OK) {
        ERRO("Invalid ROM %s: %s", path, vm_status_str(st));
        free(buf);
        vm_free(&vm);
        return EXIT_FAILURE;
    }

    size_t payload_len = tools_rom_payload_len(buf, len);
    const uint8_t *payload = buf + VM_ROM_HEADER_SIZE;
    uint16_t code_start = payload_code_start(payload, payload_len);
    uint16_t image_end = (uint16_t)(VM_IMAGE_START + (uint16_t)payload_len);

    printf("Input:     %s\n", path);
    print_headroom(payload_len);
    print_sections(code_start, image_end);

    int rc = EXIT_SUCCESS;
    if (symbols_path) {
        AsmProgram program;
        if (!tools_assemble_file_ex(symbols_path, &program, include_dirs, include_dir_count)) {
            free(buf);
            vm_free(&vm);
            return EXIT_FAILURE;
        }
        if (program.len != payload_len) {
            WARN("Symbol source payload length (%zu) differs from ROM payload (%zu); sizes may be misleading",
                 program.len, payload_len);
        }
        rc = report_symbols(&program, image_end, show_all);
        asm_program_free(&program);
    } else {
        printf("\nNo symbol source provided. Pass -s SOURCE.asm for per-symbol sizes.\n");
    }

    free(buf);
    vm_free(&vm);
    return rc;
}

int main(int argc, char **argv)
{
    cli_args_t args = cli_args_make(
        cli_arg_new('h', "help", "Print this help message", no_argument),
        cli_arg_new('v', "version", "Print the program version", no_argument),
        cli_arg_new('f', "file", "Assembly source or VMIM ROM file", required_argument),
        cli_arg_new('s', "symbols", "Assembly source to use as symbols for a ROM", required_argument),
        cli_arg_new('I', "include-dir", "Add a directory to the INCLUDE search path", required_argument),
        cli_arg_new('a', "all", "Show zero-size alias symbols", no_argument),
        NULL
    );

    const char *path = NULL;
    const char *symbols_path = NULL;
    const char **include_dirs = NULL;
    size_t include_dir_count = 0u;
    bool show_all = false;
    int opt;
    LOOP_ARGS(opt, args) {
        switch (opt) {
            case 'h':
                cli_help(args, NULL, "0xsize -f FILE [-s SOURCE] [-I DIR]... [-a]",
                         "Report ROM payload size, headroom, section split, and per-symbol sizes.");
                cli_args_free(&args);
                free(include_dirs);
                return EXIT_SUCCESS;
            case 'v':
                tools_print_version("0xsize");
                cli_args_free(&args);
                free(include_dirs);
                return EXIT_SUCCESS;
            case 'f': path = optarg; break;
            case 's': symbols_path = optarg; break;
            case 'a': show_all = true; break;
            case 'I': {
                const char **tmp = realloc(include_dirs,
                    (include_dir_count + 1u) * sizeof *tmp);
                if (!tmp) {
                    ERRO("Out of memory");
                    free(include_dirs);
                    cli_args_free(&args);
                    return EXIT_FAILURE;
                }
                include_dirs = tmp;
                include_dirs[include_dir_count++] = optarg;
                break;
            }
            default: break;
        }
    }
    cli_args_free(&args);

    if (!path) {
        ERRO("Provide a file with -f/--file");
        free(include_dirs);
        return EXIT_FAILURE;
    }

    uint8_t *buf = NULL;
    size_t len = 0u;
    if (!tools_read_file(path, &buf, &len)) {
        free(include_dirs);
        return EXIT_FAILURE;
    }
    bool is_rom = tools_is_rom(buf, len);
    free(buf);

    int rc;
    if (is_rom) rc = report_rom(path, symbols_path, show_all, include_dirs, include_dir_count);
    else rc = report_source(path, show_all, include_dirs, include_dir_count);
    free(include_dirs);
    return rc;
}
