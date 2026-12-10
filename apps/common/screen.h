// SPDX-License-Identifier: MIT
#ifndef APPS_COMMON_SCREEN_H
#define APPS_COMMON_SCREEN_H

#include <stdbool.h>
#include <stdint.h>

#include "vm.h"

/*
 * Shared Screen device state used by native hosts and tests.
 *
 * The host owns the RGBA8 framebuffer; this module implements the port
 * protocol, palette, rectangle blits, and dirty-rectangle tracking. A host
 * presents only the dirty rectangle reported by vm_screen_dirty() and then
 * calls vm_screen_presented().
 */
typedef struct {
    int width, height;
    uint8_t *rgba;                              /* w*h*4 bytes: R,G,B,A */

    uint32_t color;                             /* 0x00RRGGBB */
    uint32_t palette[VM_SCREEN_PALETTE_ENTRIES]; /* 0x00RRGGBB */

    uint16_t src;
    uint16_t stride;

    int dirty_x0, dirty_y0, dirty_x1, dirty_y1; /* exclusive */

    uint64_t pixel_count;
    uint64_t fill_count;
    uint64_t blit_count;
    uint64_t tile_count;
    uint64_t sprite_count;
    uint64_t clear_count;
} VmScreen;

bool vm_screen_init(VmScreen *screen, int width, int height);
void vm_screen_free(VmScreen *screen);
/* Keep the framebuffer but mark every pixel dirty, e.g. after a resize. */
void vm_screen_reset(VmScreen *screen);

VmStatus vm_screen_read(VmScreen *screen, uint8_t port, int64_t *out);
VmStatus vm_screen_write(VmScreen *screen, const uint8_t *ram, uint8_t port,
                         int64_t value);

/* Returns false when nothing changed since the last present. */
bool vm_screen_dirty(const VmScreen *screen, int *x, int *y, int *w, int *h);
void vm_screen_presented(VmScreen *screen);

#endif
