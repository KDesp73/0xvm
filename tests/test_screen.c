// SPDX-License-Identifier: MIT
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "screen.h"
#include "tests.h"
#include "vm.h"

static int failures;

#define CHECK(cond) do {                                                        \
        if (!(cond)) {                                                          \
            fprintf(stderr, "FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond);     \
            failures++;                                                         \
        }                                                                       \
    } while (0)

static uint32_t pixel(const VmScreen *s, int x, int y)
{
    size_t offset = ((size_t)y * (size_t)s->width + (size_t)x) * 4u;
    return ((uint32_t)s->rgba[offset] << 16) |
           ((uint32_t)s->rgba[offset + 1u] << 8) |
           (uint32_t)s->rgba[offset + 2u];
}

static int rect_is(const VmScreen *s, int x, int y, int w, int h)
{
    int dx, dy, dw, dh;
    return vm_screen_dirty(s, &dx, &dy, &dw, &dh) &&
           dx == x && dy == y && dw == w && dh == h;
}

static void test_fill_and_dirty(void)
{
    VmScreen s;
    CHECK(vm_screen_init(&s, 8, 8));
    CHECK(rect_is(&s, 0, 0, 8, 8)); /* a fresh screen presents fully */

    vm_screen_presented(&s);
    CHECK(!vm_screen_dirty(&s, NULL, NULL, NULL, NULL));

    CHECK(vm_screen_write(&s, NULL, VM_SCREEN_COLOR, 0x112233) == VM_OK);
    CHECK(vm_screen_write(&s, NULL, VM_SCREEN_FILL,
                          ((int64_t)2 << 48) | ((int64_t)3 << 32) |
                          ((int64_t)4 << 16) | 2) == VM_OK);
    CHECK(rect_is(&s, 2, 3, 4, 2));
    CHECK(pixel(&s, 2, 3) == 0x112233u);
    CHECK(pixel(&s, 5, 4) == 0x112233u);
    CHECK(pixel(&s, 1, 3) == 0u);

    /* Rectangles are clipped to the framebuffer. */
    vm_screen_presented(&s);
    CHECK(vm_screen_write(&s, NULL, VM_SCREEN_FILL,
                          ((int64_t)6 << 48) | ((int64_t)7 << 32) |
                          ((int64_t)4 << 16) | 4) == VM_OK);
    CHECK(rect_is(&s, 6, 7, 2, 1));
    CHECK(pixel(&s, 6, 7) == 0x112233u);
    vm_screen_free(&s);
}

static void test_pixel_bounds(void)
{
    VmScreen s;
    CHECK(vm_screen_init(&s, 8, 8));
    vm_screen_presented(&s);

    CHECK(vm_screen_write(&s, NULL, VM_SCREEN_PIXEL,
                          ((int64_t)7 << 16) | 8) == VM_ERR_IO);
    CHECK(!vm_screen_dirty(&s, NULL, NULL, NULL, NULL));

    CHECK(vm_screen_write(&s, NULL, VM_SCREEN_PIXEL,
                          ((int64_t)1 << 16) | 2) == VM_OK);
    CHECK(rect_is(&s, 1, 2, 1, 1));
    vm_screen_free(&s);
}

static void test_blit(void)
{
    VmScreen s;
    uint8_t ram[VM_RAM_SIZE];
    memset(ram, 0, sizeof ram);
    CHECK(vm_screen_init(&s, 8, 8));
    vm_screen_presented(&s);

    CHECK(vm_screen_write(&s, ram, VM_SCREEN_PALETTE,
                          ((int64_t)1 << 24) | 0xFF0000) == VM_OK);
    CHECK(vm_screen_write(&s, ram, VM_SCREEN_PALETTE,
                          ((int64_t)2 << 24) | 0x00FF00) == VM_OK);

    ram[0x100] = 1;
    ram[0x101] = 2;
    ram[0x102] = VM_SCREEN_TRANSPARENT;
    ram[0x103] = 1;

    CHECK(vm_screen_write(&s, ram, VM_SCREEN_SRC, 0x100) == VM_OK);
    CHECK(vm_screen_write(&s, ram, VM_SCREEN_STRIDE, 2) == VM_OK);
    CHECK(vm_screen_write(&s, ram, VM_SCREEN_BLIT,
                          ((int64_t)3 << 48) | ((int64_t)4 << 32) |
                          ((int64_t)2 << 16) | 2) == VM_OK);

    CHECK(rect_is(&s, 3, 4, 2, 2));
    CHECK(pixel(&s, 3, 4) == 0xFF0000u);
    CHECK(pixel(&s, 4, 4) == 0x00FF00u);
    CHECK(pixel(&s, 3, 5) == 0u);      /* transparent key leaves the pixel */
    CHECK(pixel(&s, 4, 5) == 0xFF0000u);

    /* Default stride is the blit width. */
    vm_screen_presented(&s);
    ram[0x200] = 2;
    ram[0x201] = 1;
    CHECK(vm_screen_write(&s, ram, VM_SCREEN_SRC, 0x200) == VM_OK);
    CHECK(vm_screen_write(&s, ram, VM_SCREEN_STRIDE, 0) == VM_OK);
    CHECK(vm_screen_write(&s, ram, VM_SCREEN_BLIT,
                          (int64_t)2 << 16 | 1) == VM_OK);
    CHECK(pixel(&s, 0, 0) == 0x00FF00u);
    CHECK(pixel(&s, 1, 0) == 0xFF0000u);

    /* A source range past RAM is rejected before drawing. */
    vm_screen_presented(&s);
    CHECK(vm_screen_write(&s, ram, VM_SCREEN_SRC, 0xFFFF) == VM_OK);
    CHECK(vm_screen_write(&s, ram, VM_SCREEN_BLIT,
                          (int64_t)2 << 16 | 1) == VM_ERR_IO);
    CHECK(!vm_screen_dirty(&s, NULL, NULL, NULL, NULL));
    vm_screen_free(&s);
}

static void test_tile_and_sprite(void)
{
    VmScreen s;
    uint8_t ram[VM_RAM_SIZE];
    memset(ram, 0, sizeof ram);
    CHECK(vm_screen_init(&s, 8, 8));
    vm_screen_presented(&s);

    /* 1bpp tile: top row leftmost and rightmost pixels set. */
    ram[0x100] = 0x81;
    CHECK(vm_screen_write(&s, ram, VM_SCREEN_COLOR, 0xABCDEF) == VM_OK);
    CHECK(vm_screen_write(&s, ram, VM_SCREEN_SRC, 0x100) == VM_OK);
    CHECK(vm_screen_write(&s, ram, VM_SCREEN_TILE, 0) == VM_OK);
    CHECK(pixel(&s, 0, 0) == 0xABCDEFu);
    CHECK(pixel(&s, 7, 0) == 0xABCDEFu);
    CHECK(pixel(&s, 3, 0) == 0u);
    CHECK(rect_is(&s, 0, 0, 8, 8));

    /* 2bpp sprite: plane 0 / plane 1 combine into palette slots. */
    vm_screen_presented(&s);
    CHECK(vm_screen_write(&s, ram, VM_SCREEN_PALETTE,
                          ((int64_t)3 << 24) | 0x123456) == VM_OK);
    ram[0x200] = 0x80;      /* row 0: plane0 only -> index 1 */
    ram[0x208] = 0x00;
    ram[0x201] = 0x00;      /* row 1: plane1 only -> index 2 */
    ram[0x209] = 0x80;
    ram[0x202] = 0x80;      /* row 2: both planes -> index 3 */
    ram[0x20A] = 0x80;
    CHECK(vm_screen_write(&s, ram, VM_SCREEN_SRC, 0x200) == VM_OK);
    CHECK(vm_screen_write(&s, ram, VM_SCREEN_SPRITE, 0) == VM_OK);
    CHECK(pixel(&s, 0, 0) == 0xF2F6F0u); /* palette slot 1, default ink */
    CHECK(pixel(&s, 0, 1) == 0x2A352Cu); /* palette slot 2, default structure */
    CHECK(pixel(&s, 0, 2) == 0x123456u);
    CHECK(pixel(&s, 1, 2) == 0u);        /* index 0 is transparent */
    vm_screen_free(&s);
}

static void test_palette_defaults(void)
{
    VmScreen s;
    CHECK(vm_screen_init(&s, 1, 1));
    CHECK(s.palette[0] == 0x060907u);
    CHECK(s.palette[1] == 0xF2F6F0u);
    CHECK(s.palette[2] == 0x2A352Cu);
    CHECK(s.palette[3] == 0xB9E5ADu);
    CHECK(s.palette[4] == 0u);
    CHECK(vm_screen_write(&s, NULL, VM_SCREEN_PALETTE,
                          ((int64_t)200 << 24) | 0x010203) == VM_OK);
    CHECK(s.palette[200] == 0x010203u);
    vm_screen_free(&s);
}

int test_screen(void)
{
    failures = 0;
    test_fill_and_dirty();
    test_pixel_bounds();
    test_blit();
    test_tile_and_sprite();
    test_palette_defaults();
    return failures;
}
