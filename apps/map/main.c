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
    int64_t value;
    uint16_t size;
    uint8_t kind; /* 0=label 1=const */
} MapRow;

static int cmp_map_row(const void *a, const void *b)
{
    const MapRow *ma = (const MapRow *)a;
    const MapRow *mb = (const MapRow *)b;
    if (ma->kind != mb->kind) return (int)ma->kind - (int)mb->kind; /* labels first */
    if (ma->addr != mb->addr) return (ma->addr > mb->addr) - (ma->addr < mb->addr);
    if (ma->size != mb->size) return (ma->size < mb->size) - (ma->size > mb->size);
    return strcmp(ma->name, mb->name);
}

static uint16_t payload_code_start(const uint8_t *payload, size_t payload_len)
{
    if (payload_len >= 3u && payload[0] == OP_JMP) {
        return (uint16_t)(((uint16_t)payload[1] << 8) | (uint16_t)payload[2]);
    }
    return (uint16_t)VM_IMAGE_START;
}

static const char *section_name(uint16_t addr, uint16_t code_start, uint16_t image_end)
{
    (void)image_end;
    if (addr >= code_start) return "code";
    if (addr >= (uint16_t)(VM_IMAGE_START + 3u)) return "data";
    return "entry";
}

static int emit_map(const char *input, const AsmProgram *prog, size_t payload_len,
                    FILE *out)
{
    uint16_t code_start = payload_code_start(prog->bytes, prog->len);
    uint16_t image_end = (uint16_t)(VM_IMAGE_START + (uint16_t)payload_len);

    size_t label_count = 0u;
    for (size_t i = 0u; i < prog->symbol_count; i++)
        if (prog->symbols[i].kind == ASM_SYM_LABEL) label_count++;

    MapRow *rows = calloc(prog->symbol_count, sizeof *rows);
    if (!rows) {
        ERRO("Out of memory");
        return EXIT_FAILURE;
    }

    size_t n = 0u;
    for (size_t i = 0u; i < prog->symbol_count; i++) {
        const AsmSymbol *sym = &prog->symbols[i];
        rows[n].name = sym->name;
        rows[n].path = sym->path ? sym->path : "";
        rows[n].line = sym->line;
        rows[n].addr = (uint16_t)sym->value;
        rows[n].value = sym->value;
        rows[n].kind = (sym->kind == ASM_SYM_LABEL) ? 0u : 1u;
        rows[n].size = 0u;
        n++;
    }

    /* Compute label sizes from address-sorted labels. */
    MapRow **labels = calloc(label_count ? label_count : 1u, sizeof *labels);
    if (!labels) {
        free(rows);
        ERRO("Out of memory");
        return EXIT_FAILURE;
    }
    size_t ln = 0u;
    for (size_t i = 0u; i < n; i++) if (rows[i].kind == 0u) labels[ln++] = &rows[i];
    /* sort label pointers by addr then size desc */
    /* simple insertion sort (small N) */
    for (size_t i = 1u; i < ln; i++) {
        MapRow *key = labels[i];
        size_t j = i;
        while (j > 0u) {
            MapRow *prev = labels[j - 1u];
            bool swap = false;
            if (prev->addr > key->addr) swap = true;
            else if (prev->addr == key->addr && prev->size < key->size) swap = true; /* shouldn't happen yet */
            if (!swap) break;
            labels[j] = prev;
            j--;
        }
        labels[j] = key;
    }
    for (size_t i = 0u; i < ln; i++) {
        uint16_t next = image_end;
        for (size_t j = i + 1u; j < ln; j++) {
            if (labels[j]->addr > labels[i]->addr) { next = labels[j]->addr; break; }
        }
        if (next < labels[i]->addr) next = labels[i]->addr;
        if (next > image_end) next = image_end;
        labels[i]->size = (uint16_t)(next - labels[i]->addr);
    }
    free(labels);

    /* Sort rows for output: labels by addr, then consts by name. */
    qsort(rows, n, sizeof *rows, cmp_map_row);

    fprintf(out, "# 0xmap v1\n");
    fprintf(out, "# input: %s\n", input);
    fprintf(out, "# payload: %zu bytes\n", payload_len);
    fprintf(out, "# rom: %zu bytes\n", VM_ROM_HEADER_SIZE + payload_len);
    fprintf(out, "# image: 0x%04X..0x%04X\n", (unsigned)VM_IMAGE_START, (unsigned)image_end);
    fprintf(out, "# code_start: 0x%04X\n", (unsigned)code_start);
    fprintf(out, "# kind\tname\taddr\tsize\tsection\tfile\tline\n");
    for (size_t i = 0u; i < n; i++) {
        const MapRow *r = &rows[i];
        if (r->kind == 0u) {
            fprintf(out, "label\t%s\t0x%04X\t%u\t%s\t%s\t%zu\n",
                    r->name, (unsigned)r->addr, (unsigned)r->size,
                    section_name(r->addr, code_start, image_end),
                    r->path, r->line);
        } else {
            fprintf(out, "const\t%s\t%" PRId64 "\t0\tconst\t%s\t%zu\n",
                    r->name, r->value, r->path, r->line);
        }
    }

    free(rows);
    return EXIT_SUCCESS;
}

static int map_source(const char *path, const char *output,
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

    FILE *out = stdout;
    if (output) {
        out = fopen(output, "wb");
        if (!out) {
            ERRO("Cannot open %s for writing", output);
            asm_program_free(&program);
            return EXIT_FAILURE;
        }
    }

    int rc = emit_map(path, &program, program.len, out);
    if (output) {
        if (fclose(out) != 0) {
            ERRO("Cannot write %s", output);
            rc = EXIT_FAILURE;
        } else if (rc == EXIT_SUCCESS) {
            INFO("Wrote map %s", output);
        }
    }
    asm_program_free(&program);
    return rc;
}

static int map_rom(const char *path, const char *symbols_path, const char *output,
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
    free(buf);
    vm_free(&vm);

    if (!symbols_path) {
        ERRO("ROM input requires -s SOURCE.asm to provide symbols");
        return EXIT_FAILURE;
    }

    AsmProgram program;
    if (!tools_assemble_file_ex(symbols_path, &program, include_dirs, include_dir_count))
        return EXIT_FAILURE;
    if (program.len != payload_len) {
        WARN("Symbol source payload length (%zu) differs from ROM payload (%zu); map may be misleading",
             program.len, payload_len);
    }

    FILE *out = stdout;
    if (output) {
        out = fopen(output, "wb");
        if (!out) {
            ERRO("Cannot open %s for writing", output);
            asm_program_free(&program);
            return EXIT_FAILURE;
        }
    }
    int rc = emit_map(path, &program, payload_len, out);
    if (output) {
        if (fclose(out) != 0) {
            ERRO("Cannot write %s", output);
            rc = EXIT_FAILURE;
        } else if (rc == EXIT_SUCCESS) {
            INFO("Wrote map %s", output);
        }
    }
    asm_program_free(&program);
    return rc;
}

int main(int argc, char **argv)
{
    cli_args_t args = cli_args_make(
        cli_arg_new('h', "help", "Print this help message", no_argument),
        cli_arg_new('v', "version", "Print the program version", no_argument),
        cli_arg_new('f', "file", "Assembly source or VMIM ROM file", required_argument),
        cli_arg_new('s', "symbols", "Assembly source to use as symbols for a ROM", required_argument),
        cli_arg_new('o', "output", "Write map to file instead of stdout", required_argument),
        cli_arg_new('I', "include-dir", "Add a directory to the INCLUDE search path", required_argument),
        NULL
    );

    const char *path = NULL;
    const char *symbols_path = NULL;
    const char *output = NULL;
    const char **include_dirs = NULL;
    size_t include_dir_count = 0u;
    int opt;
    LOOP_ARGS(opt, args) {
        switch (opt) {
            case 'h':
                cli_help(args, NULL, "0xmap -f FILE [-s SOURCE] [-o MAP] [-I DIR]...",
                         "Emit a tab-separated symbol map with per-label sizes for a ROM.");
                cli_args_free(&args);
                free(include_dirs);
                return EXIT_SUCCESS;
            case 'v':
                tools_print_version("0xmap");
                cli_args_free(&args);
                free(include_dirs);
                return EXIT_SUCCESS;
            case 'f': path = optarg; break;
            case 's': symbols_path = optarg; break;
            case 'o': output = optarg; break;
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
    if (!tools_read_file(path, &buf, &len)) { free(include_dirs); return EXIT_FAILURE; }
    bool is_rom = tools_is_rom(buf, len);
    free(buf);

    int rc;
    if (is_rom) rc = map_rom(path, symbols_path, output, include_dirs, include_dir_count);
    else rc = map_source(path, output, include_dirs, include_dir_count);
    free(include_dirs);
    return rc;
}
