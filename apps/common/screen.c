// SPDX-License-Identifier: MIT
#include "screen.h"

#include <stdlib.h>
#include <string.h>

/*
 * The four default palette roles are the house Deep Ink values. Entries above
 * role 3 start black so a ROM can use indexed blits without defining a full
 * palette.
 */
static const uint32_t kDefaultPalette[4] = {
    0x060907u, /* canvas */
    0xF2F6F0u, /* ink */
    0x2A352Cu, /* structure */
    0xB9E5ADu, /* accent */
};

static void mark_empty(VmScreen *screen)
{
    screen->dirty_x0 = screen->width;
    screen->dirty_y0 = screen->height;
    screen->dirty_x1 = 0;
    screen->dirty_y1 = 0;
}

static void mark_full(VmScreen *screen)
{
    screen->dirty_x0 = 0;
    screen->dirty_y0 = 0;
    screen->dirty_x1 = screen->width;
    screen->dirty_y1 = screen->height;
}

static void mark_rect(VmScreen *screen, int x, int y, int w, int h)
{
    if (w <= 0 || h <= 0) return;
    if (x < 0) {
        w += x;
        x = 0;
    }
    if (y < 0) {
        h += y;
        y = 0;
    }
    if (x + w > screen->width) w = screen->width - x;
    if (y + h > screen->height) h = screen->height - y;
    if (w <= 0 || h <= 0) return;

    if (x < screen->dirty_x0) screen->dirty_x0 = x;
    if (y < screen->dirty_y0) screen->dirty_y0 = y;
    if (x + w > screen->dirty_x1) screen->dirty_x1 = x + w;
    if (y + h > screen->dirty_y1) screen->dirty_y1 = y + h;
}

static void write_pixel(VmScreen *screen, int x, int y, uint32_t rgb)
{
    size_t offset = ((size_t)y * (size_t)screen->width + (size_t)x) * 4u;
    screen->rgba[offset + 0u] = (uint8_t)((rgb >> 16) & 0xFFu);
    screen->rgba[offset + 1u] = (uint8_t)((rgb >> 8) & 0xFFu);
    screen->rgba[offset + 2u] = (uint8_t)(rgb & 0xFFu);
    screen->rgba[offset + 3u] = 0xFFu;
}

static void fill_rect(VmScreen *screen, int x, int y, int w, int h,
                      uint32_t rgb)
{
    if (w <= 0 || h <= 0) return;

    int x0 = x, y0 = y, x1 = x + w, y1 = y + h;
    if (x0 < 0) x0 = 0;
    if (y0 < 0) y0 = 0;
    if (x1 > screen->width) x1 = screen->width;
    if (y1 > screen->height) y1 = screen->height;
    if (x0 >= x1 || y0 >= y1) return;

    for (int row = y0; row < y1; row++) {
        uint8_t *pixel = screen->rgba +
            ((size_t)row * (size_t)screen->width + (size_t)x0) * 4u;
        for (int col = x0; col < x1; col++) {
            pixel[0] = (uint8_t)((rgb >> 16) & 0xFFu);
            pixel[1] = (uint8_t)((rgb >> 8) & 0xFFu);
            pixel[2] = (uint8_t)(rgb & 0xFFu);
            pixel[3] = 0xFFu;
            pixel += 4;
        }
    }
    mark_rect(screen, x0, y0, x1 - x0, y1 - y0);
}

static VmStatus blit_rect(VmScreen *screen, const uint8_t *ram, int x, int y,
                          int w, int h)
{
    if (w <= 0 || h <= 0) return VM_OK;

    uint32_t stride = screen->stride != 0u ? screen->stride : (uint32_t)w;
    uint64_t end = (uint64_t)screen->src +
                   (uint64_t)(h - 1) * (uint64_t)stride + (uint64_t)w;
    if (end > VM_RAM_SIZE) return VM_ERR_IO;

    int x0 = x, y0 = y, x1 = x + w, y1 = y + h;
    if (x0 < 0) x0 = 0;
    if (y0 < 0) y0 = 0;
    if (x1 > screen->width) x1 = screen->width;
    if (y1 > screen->height) y1 = screen->height;
    if (x0 >= x1 || y0 >= y1) return VM_OK;

    for (int row = y0; row < y1; row++) {
        int source_row = row - y;
        const uint8_t *src = ram + screen->src +
            (size_t)source_row * (size_t)stride + (size_t)(x0 - x);
        uint8_t *dst = screen->rgba +
            ((size_t)row * (size_t)screen->width + (size_t)x0) * 4u;
        for (int col = x0; col < x1; col++) {
            uint8_t index = *src++;
            if (index != VM_SCREEN_TRANSPARENT) {
                uint32_t rgb = screen->palette[index];
                dst[0] = (uint8_t)((rgb >> 16) & 0xFFu);
                dst[1] = (uint8_t)((rgb >> 8) & 0xFFu);
                dst[2] = (uint8_t)(rgb & 0xFFu);
                dst[3] = 0xFFu;
            }
            dst += 4;
        }
    }
    mark_rect(screen, x0, y0, x1 - x0, y1 - y0);
    screen->blit_count++;
    return VM_OK;
}

static VmStatus draw_tile(VmScreen *screen, const uint8_t *ram, int x, int y)
{
    if ((uint64_t)screen->src + 8u > VM_RAM_SIZE) return VM_ERR_IO;
    const uint8_t *tile = ram + screen->src;

    for (int row = 0; row < 8; row++) {
        int py = y + row;
        if (py < 0 || py >= screen->height) continue;
        uint8_t bits = tile[row];
        for (int col = 0; col < 8; col++) {
            if ((bits & (uint8_t)(0x80u >> col)) == 0u) continue;
            int px = x + col;
            if (px < 0 || px >= screen->width) continue;
            write_pixel(screen, px, py, screen->color);
        }
    }
    mark_rect(screen, x, y, 8, 8);
    screen->tile_count++;
    return VM_OK;
}

static VmStatus draw_sprite(VmScreen *screen, const uint8_t *ram, int x, int y)
{
    if ((uint64_t)screen->src + 16u > VM_RAM_SIZE) return VM_ERR_IO;
    const uint8_t *plane0 = ram + screen->src;
    const uint8_t *plane1 = plane0 + 8;

    for (int row = 0; row < 8; row++) {
        int py = y + row;
        if (py < 0 || py >= screen->height) continue;
        uint8_t bits0 = plane0[row];
        uint8_t bits1 = plane1[row];
        for (int col = 0; col < 8; col++) {
            unsigned bit = 7u - (unsigned)col;
            unsigned index = (unsigned)((bits0 >> bit) & 1u) |
                             ((unsigned)((bits1 >> bit) & 1u) << 1);
            if (index == 0u) continue; /* sprite role 0 is transparent */
            int px = x + col;
            if (px < 0 || px >= screen->width) continue;
            write_pixel(screen, px, py, screen->palette[index & 3u]);
        }
    }
    mark_rect(screen, x, y, 8, 8);
    screen->sprite_count++;
    return VM_OK;
}

static void unpack_rect(int64_t value, int *x, int *y, int *w, int *h)
{
    uint64_t packed = (uint64_t)value;
    *h = (int)(packed & 0xFFFFu);
    *w = (int)((packed >> 16) & 0xFFFFu);
    *y = (int)((packed >> 32) & 0xFFFFu);
    *x = (int)((packed >> 48) & 0xFFFFu);
}

bool vm_screen_init(VmScreen *screen, int width, int height)
{
    if (screen == NULL || width <= 0 || height <= 0) return false;

    memset(screen, 0, sizeof *screen);
    screen->width = width;
    screen->height = height;
    screen->rgba = calloc((size_t)width * (size_t)height, 4u);
    if (screen->rgba == NULL) {
        memset(screen, 0, sizeof *screen);
        return false;
    }

    for (unsigned i = 0u; i < VM_SCREEN_PALETTE_ENTRIES; i++) {
        screen->palette[i] = i < 4u ? kDefaultPalette[i] : 0u;
    }
    mark_full(screen);
    return true;
}

void vm_screen_free(VmScreen *screen)
{
    if (screen == NULL) return;
    free(screen->rgba);
    memset(screen, 0, sizeof *screen);
}

void vm_screen_reset(VmScreen *screen)
{
    if (screen == NULL) return;
    mark_full(screen);
}

VmStatus vm_screen_read(VmScreen *screen, uint8_t port, int64_t *out)
{
    if (screen == NULL || out == NULL) return VM_ERR_IO;
    switch (port) {
        case VM_SCREEN_WIDTH:
            *out = screen->width;
            return VM_OK;
        case VM_SCREEN_HEIGHT:
            *out = screen->height;
            return VM_OK;
        default:
            return VM_ERR_IO;
    }
}

VmStatus vm_screen_write(VmScreen *screen, const uint8_t *ram, uint8_t port,
                         int64_t value)
{
    if (screen == NULL) return VM_ERR_IO;

    switch (port) {
        case VM_SCREEN_COLOR:
            screen->color = (uint32_t)(uint64_t)value & 0xFFFFFFu;
            return VM_OK;
        case VM_SCREEN_PIXEL: {
            uint64_t packed = (uint64_t)value;
            int x = (int)((packed >> 16) & 0xFFFFu);
            int y = (int)(packed & 0xFFFFu);
            if (x >= screen->width || y >= screen->height) return VM_ERR_IO;
            write_pixel(screen, x, y, screen->color);
            mark_rect(screen, x, y, 1, 1);
            screen->pixel_count++;
            return VM_OK;
        }
        case VM_SCREEN_CLEAR:
            fill_rect(screen, 0, 0, screen->width, screen->height,
                      screen->color);
            screen->clear_count++;
            return VM_OK;
        case VM_SCREEN_FILL: {
            int x, y, w, h;
            unpack_rect(value, &x, &y, &w, &h);
            fill_rect(screen, x, y, w, h, screen->color);
            screen->fill_count++;
            return VM_OK;
        }
        case VM_SCREEN_SRC:
            screen->src = (uint16_t)(uint64_t)value;
            return VM_OK;
        case VM_SCREEN_STRIDE:
            screen->stride = (uint16_t)(uint64_t)value;
            return VM_OK;
        case VM_SCREEN_BLIT: {
            if (ram == NULL) return VM_ERR_IO;
            int x, y, w, h;
            unpack_rect(value, &x, &y, &w, &h);
            return blit_rect(screen, ram, x, y, w, h);
        }
        case VM_SCREEN_TILE: {
            if (ram == NULL) return VM_ERR_IO;
            uint64_t packed = (uint64_t)value;
            int x = (int)((packed >> 16) & 0xFFFFu);
            int y = (int)(packed & 0xFFFFu);
            return draw_tile(screen, ram, x, y);
        }
        case VM_SCREEN_SPRITE: {
            if (ram == NULL) return VM_ERR_IO;
            uint64_t packed = (uint64_t)value;
            int x = (int)((packed >> 16) & 0xFFFFu);
            int y = (int)(packed & 0xFFFFu);
            return draw_sprite(screen, ram, x, y);
        }
        case VM_SCREEN_PALETTE: {
            uint32_t index = (uint32_t)((uint64_t)value >> 24) & 0xFFu;
            screen->palette[index] = (uint32_t)(uint64_t)value & 0xFFFFFFu;
            return VM_OK;
        }
        case VM_SCREEN_DRAW:
            return VM_OK; /* the host presents the dirty rectangle */
        default:
            return VM_ERR_IO;
    }
}

bool vm_screen_dirty(const VmScreen *screen, int *x, int *y, int *w, int *h)
{
    if (screen == NULL) return false;
    if (screen->dirty_x0 >= screen->dirty_x1 ||
        screen->dirty_y0 >= screen->dirty_y1)
        return false;
    if (x != NULL) *x = screen->dirty_x0;
    if (y != NULL) *y = screen->dirty_y0;
    if (w != NULL) *w = screen->dirty_x1 - screen->dirty_x0;
    if (h != NULL) *h = screen->dirty_y1 - screen->dirty_y0;
    return true;
}

void vm_screen_presented(VmScreen *screen)
{
    if (screen != NULL) mark_empty(screen);
}
