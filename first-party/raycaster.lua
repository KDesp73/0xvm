-- SPDX-License-Identifier: MIT
-- A first-person raycaster written for the 0xluac subset.  It is a small
-- maze explorer: arrows turn and walk, space and enter strafe, and escape
-- quits.  Walls are drawn with integer DDA raycasting; a framed minimap shows
-- the player's cell.
--
-- Drawing follows the house Deep Ink style from docs/Design-Language.md: a
-- dark canvas, an inverted header strip, 8x8 tile-friendly layout, a hairline
-- frame, a muted footer, and an accent cursor.  The four palette roles are the
-- only colours used, so the maze reads like the rest of the first-party ROMs.
--
-- As in the other first-party programs, `const` data tables are the subset's
-- writable global storage.  ENABLE defaults to 1 so a direct SDL3 run renders;
-- the CLI golden build flips it to 0.  REPORT exposes the state and map labels
-- for the scripted browser check.

-- ---------------------------------------------------------------- constants
const ENABLE = 1
const REPORT = 0
const POS_SHIFT = 8
const POS_SCALE = 256
const TRIG_SCALE = 256
const ANGLE_COUNT = 256
const MOVE_STEP = 40
const TURN_STEP = 3
const PLAYER_RADIUS = 40
const FRAME_MS = 33
const MAX_FRAMES = 0
const MAP_W = 16
const MAP_H = 16
const MAX_STEPS = 64
const CAMERA_SCALE = 256

const KEY_UP = 1
const KEY_DOWN = 2
const KEY_LEFT = 3
const KEY_RIGHT = 4
const KEY_SPACE = 5
const KEY_ENTER = 6
const KEY_ESC = 7

-- Deep Ink house palette: canvas, ink, structure, accent.
const C_CANVAS = 0x060907
const C_INK = 0xF2F6F0
const C_STRUCT = 0x2A352C
const C_ACCENT = 0xB9E5AD

-- Directional wall tints.  Both are close structure shades, so the two hit
-- sides read as the same material with a gentle lighting difference rather
-- than two unrelated colours.
const C_WALL_LIT = 0x39463B
const C_WALL_DIM = 0x2A352C

-- Shared UI geometry.  Everything lands on the 8x8 house lattice.
const TILE = 8
const HEADER_H = 8
const BOX_X = 8
const BOX_TOP = 16
const FOOTER_H = 16
const GLYPH_W = 5
const CELL_W = 8
const CELL_H = 8
const GLYPH_ADVANCE = 6
const FONT_FIRST = 32
const FONT_LAST = 126

-- Minimap widget: one map cell is three pixels, inside a padded frame.
const MINI_SCALE = 3
const MINI_PAD = 4
const MINI_MARGIN = 6

const SRC_TITLE = 0
const SRC_STATUS = 1
const SRC_HINT = 2
const TITLE_LEN = 17
const STATUS_LEN = 5
const HINT_LEN = 49

-- Indices into `state`.  The first nine slots are part of the browser smoke
-- contract: X, Y, and ANGLE stay at word indices 2, 3, and 4.
const S_W = 0
const S_H = 1
const S_X = 2
const S_Y = 3
const S_ANGLE = 4
const S_SIDE = 5
const S_FRAMES = 6
const S_LAST = 7
const S_QUIT = 8
const S_VX0 = 9
const S_VY0 = 10
const S_VX1 = 11
const S_VY1 = 12

-- -------------------------------------------------------------- global data
const state = words {
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0
}

const title = bytes { 48, 88, 86, 77, 32, 47, 47, 32, 82, 65, 89, 67, 65, 83, 84, 69, 82 } -- 0XVM // RAYCASTER
const status = bytes { 49, 54, 88, 49, 54 } -- 16X16
const hint = bytes { 65, 82, 82, 79, 87, 83, 32, 84, 85, 82, 78, 32, 32, 85, 80, 47, 68, 79, 87, 78, 32, 87, 65, 76, 75, 32, 32, 83, 80, 65, 67, 69, 32, 83, 84, 82, 65, 70, 69, 32, 32, 69, 83, 67, 32, 81, 85, 73, 84 } -- ARROWS TURN  UP/DOWN WALK  SPACE STRAFE  ESC QUIT

const glyphs = quads {
    0, -- space
    2305878331563712512, -- !
    1347440640, -- "
    5787398547818172416, -- #
    2373441467817926656, -- $
    1772236959835013120, -- %
    7534707172116029440, -- &
    1075863552, -- '
    1161999348559515648, -- (
    4620710878858199040, -- )
    9192401065213952, -- *
    9043449317687296, -- +
    4620798770798395392, -- ,
    1065151889408, -- -
    6944550625405304832, -- .
    36099303471054848, -- /
    8108951755519717376, -- 0
    8079493053856882688, -- 1
    -558411100559216640, -- 2
    8108739994431059968, -- 3
    1157698402938523648, -- 4
    8108739963568322560, -- 5
    8108881695610007552, -- 6
    36099303471118336, -- 7
    8108881145988935680, -- 8
    6922041941048193024, -- 9
    27127152497393664, -- :
    4620798772415299584, -- ;
    1161999623437422592, -- <
    272683044438016, -- =
    4620710844498460672, -- >
    2305878262448418816, -- ?
    8117923493108543488, -- @
    -8608357422428819456, -- A
    -1114490341109993472, -- B
    8108872418481172480, -- C
    -2265160492579233792, -- D
    -540290184848017408, -- E
    -9187201469399369728, -- F
    8685342207395786752, -- G
    -8608480086694787072, -- H
    8079493053852708864, -- I
    6958079085462435840, -- J
    -8606202138717026304, -- K
    -540290665884385280, -- L
    -8608480429750056960, -- M
    -8608462837032384512, -- N
    8108881249068150784, -- O
    -9187201469264629760, -- P
    7534707480950501376, -- Q
    -8606201932961746944, -- R
    -1150660425507899392, -- S
    2314885530818508800, -- T
    8108881249068156928, -- U
    2328511127338125312, -- V
    5812080760920246272, -- W
    -8608542587998402560, -- X
    2314885738728556544, -- Y
    -540361448832305152, -- Z
    8088535575457460224, -- [
    2269530520813568, -- \
    8074971793050333184, -- ]
    2286952448, -- ^
    -576460752303423488, -- _
    270548992, -- `
    8685323859018121216, -- a
    -1114490512238149632, -- b
    8108872418203795456, -- c
    8685342069545764864, -- d
    8106752594145181696, -- e
    4629771748832194560, -- f
    8072834859862065152, -- g
    -8608480292182654976, -- h
    8079493054924333056, -- i
    6958079085998247936, -- j
    -8025202740122583040, -- k
    8079493053852704768, -- l
    -8608445244721070080, -- m
    -8608480292191076352, -- n
    8108881248656556032, -- o
    -9187078768903061504, -- p
    578845148092301312, -- q
    -9187192844299763712, -- r
    -1150546007855988736, -- s
    3479101359528099840, -- t
    7536924096383156224, -- u
    2328511127329177600, -- v
    5812080623472345088, -- w
    -8624357756163325952, -- x
    8072834859854200832, -- y
    -558411096541626368, -- z
    1161964163650555904, -- {
    2314885530818453504, -- |
    4620728471312678912, -- }
    9025856863207424 -- ~
}

const map = bytes {
    1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, -- row 0
    1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, -- row 1
    1, 0, 1, 1, 1, 1, 0, 1, 1, 1, 1, 1, 1, 1, 0, 1, -- row 2
    1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 1, 0, 1, -- row 3
    1, 0, 1, 1, 0, 1, 0, 1, 1, 0, 1, 1, 0, 1, 0, 1, -- row 4
    1, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 0, 0, 1, 0, 1, -- row 5
    1, 0, 1, 1, 0, 1, 1, 1, 0, 1, 1, 1, 1, 1, 0, 1, -- row 6
    1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 1, -- row 7
    1, 0, 1, 1, 1, 1, 0, 1, 1, 1, 0, 1, 0, 1, 1, 1, -- row 8
    1, 0, 0, 0, 0, 1, 0, 1, 0, 0, 0, 0, 0, 0, 0, 1, -- row 9
    1, 0, 1, 1, 0, 1, 0, 1, 1, 1, 1, 1, 0, 1, 1, 1, -- row 10
    1, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, -- row 11
    1, 0, 1, 1, 0, 1, 1, 1, 1, 0, 1, 1, 1, 1, 0, 1, -- row 12
    1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, -- row 13
    1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, -- row 14
    1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1 -- row 15
}

-- 256-entry sine/cosine tables scaled by 256.
const cos_table = words {
    256, 256, 256, 255, 255, 254, 253, 252, 251, 250, 248, 247, 245, 243, 241, 239,
    237, 234, 231, 229, 226, 223, 220, 216, 213, 209, 206, 202, 198, 194, 190, 185,
    181, 177, 172, 167, 162, 157, 152, 147, 142, 137, 132, 126, 121, 115, 109, 104,
    98, 92, 86, 80, 74, 68, 62, 56, 50, 44, 38, 31, 25, 19, 13, 6,
    0, -6, -13, -19, -25, -31, -38, -44, -50, -56, -62, -68, -74, -80, -86, -92,
    -98, -104, -109, -115, -121, -126, -132, -137, -142, -147, -152, -157, -162, -167, -172, -177,
    -181, -185, -190, -194, -198, -202, -206, -209, -213, -216, -220, -223, -226, -229, -231, -234,
    -237, -239, -241, -243, -245, -247, -248, -250, -251, -252, -253, -254, -255, -255, -256, -256,
    -256, -256, -256, -255, -255, -254, -253, -252, -251, -250, -248, -247, -245, -243, -241, -239,
    -237, -234, -231, -229, -226, -223, -220, -216, -213, -209, -206, -202, -198, -194, -190, -185,
    -181, -177, -172, -167, -162, -157, -152, -147, -142, -137, -132, -126, -121, -115, -109, -104,
    -98, -92, -86, -80, -74, -68, -62, -56, -50, -44, -38, -31, -25, -19, -13, -6,
    0, 6, 13, 19, 25, 31, 38, 44, 50, 56, 62, 68, 74, 80, 86, 92,
    98, 104, 109, 115, 121, 126, 132, 137, 142, 147, 152, 157, 162, 167, 172, 177,
    181, 185, 190, 194, 198, 202, 206, 209, 213, 216, 220, 223, 226, 229, 231, 234,
    237, 239, 241, 243, 245, 247, 248, 250, 251, 252, 253, 254, 255, 255, 256, 256
}

const sin_table = words {
    0, 6, 13, 19, 25, 31, 38, 44, 50, 56, 62, 68, 74, 80, 86, 92,
    98, 104, 109, 115, 121, 126, 132, 137, 142, 147, 152, 157, 162, 167, 172, 177,
    181, 185, 190, 194, 198, 202, 206, 209, 213, 216, 220, 223, 226, 229, 231, 234,
    237, 239, 241, 243, 245, 247, 248, 250, 251, 252, 253, 254, 255, 255, 256, 256,
    256, 256, 256, 255, 255, 254, 253, 252, 251, 250, 248, 247, 245, 243, 241, 239,
    237, 234, 231, 229, 226, 223, 220, 216, 213, 209, 206, 202, 198, 194, 190, 185,
    181, 177, 172, 167, 162, 157, 152, 147, 142, 137, 132, 126, 121, 115, 109, 104,
    98, 92, 86, 80, 74, 68, 62, 56, 50, 44, 38, 31, 25, 19, 13, 6,
    0, -6, -13, -19, -25, -31, -38, -44, -50, -56, -62, -68, -74, -80, -86, -92,
    -98, -104, -109, -115, -121, -126, -132, -137, -142, -147, -152, -157, -162, -167, -172, -177,
    -181, -185, -190, -194, -198, -202, -206, -209, -213, -216, -220, -223, -226, -229, -231, -234,
    -237, -239, -241, -243, -245, -247, -248, -250, -251, -252, -253, -254, -255, -255, -256, -256,
    -256, -256, -256, -255, -255, -254, -253, -252, -251, -250, -248, -247, -245, -243, -241, -239,
    -237, -234, -231, -229, -226, -223, -220, -216, -213, -209, -206, -202, -198, -194, -190, -185,
    -181, -177, -172, -167, -162, -157, -152, -147, -142, -137, -132, -126, -121, -115, -109, -104,
    -98, -92, -86, -80, -74, -68, -62, -56, -50, -44, -38, -31, -25, -19, -13, -6
}

-- ------------------------------------------------------------------- helpers
local function abs(n)
    if n < 0 then
        return -n
    end
    return n
end

local function hline(x, y, count, color)
    set_color(color)
    for i = 0, count - 1 do
        plot(x + i, y)
    end
end

local function vline(x, y, count, color)
    set_color(color)
    for i = 0, count - 1 do
        plot(x, y + i)
    end
end

local function fill_rect(x, y, w, h, color)
    for row = 0, h - 1 do
        hline(x, y + row, w, color)
    end
end

local function draw_glyph(x, y, code, color)
    if code < FONT_FIRST then
        code = 63
    elseif code > FONT_LAST then
        code = 63
    end
    set_color(color)
    local glyph = glyphs[code - FONT_FIRST]
    for row = 0, CELL_H - 1 do
        local bits = (glyph >> (row * 8)) & 0xFF
        for col = 0, GLYPH_W - 1 do
            if ((bits >> (7 - col)) & 1) == 1 then
                local px = x + col
                local py = y + row
                if px >= 0 and py >= 0 and
                   px < state[S_W] and py < state[S_H] then
                    plot(px, py)
                end
            end
        end
    end
end

local function draw_text(source, count, x, y, color)
    for i = 0, count - 1 do
        local code
        if source == SRC_TITLE then
            code = title[i]
        elseif source == SRC_STATUS then
            code = status[i]
        else
            code = hint[i]
        end
        draw_glyph(x + i * GLYPH_ADVANCE, y, code, color)
    end
end

local function cell_at(mx, my)
    if mx < 0 or mx >= MAP_W or my < 0 or my >= MAP_H then
        return 1
    end
    return map[my * MAP_W + mx]
end

-- ------------------------------------------------------------------- movement
local function can_occupy(x, y)
    local x0 = (x - PLAYER_RADIUS) >> POS_SHIFT
    local x1 = (x + PLAYER_RADIUS) >> POS_SHIFT
    local y0 = (y - PLAYER_RADIUS) >> POS_SHIFT
    local y1 = (y + PLAYER_RADIUS) >> POS_SHIFT
    if cell_at(x0, y0) ~= 0 or cell_at(x1, y0) ~= 0 or
       cell_at(x0, y1) ~= 0 or cell_at(x1, y1) ~= 0 then
        return 0
    end
    return 1
end

local function try_move(dx, dy)
    local nx = state[S_X] + dx
    local ny = state[S_Y] + dy
    if can_occupy(nx, ny) == 0 then
        return 0
    end
    state[S_X], state[S_Y] = nx, ny
    return 1
end

local function move_forward(direction)
    local dx = cos_table[state[S_ANGLE]] * MOVE_STEP * direction / TRIG_SCALE
    local dy = sin_table[state[S_ANGLE]] * MOVE_STEP * direction / TRIG_SCALE
    try_move(dx, dy)
end

local function strafe(direction)
    local dx = -sin_table[state[S_ANGLE]] * MOVE_STEP * direction / TRIG_SCALE
    local dy = cos_table[state[S_ANGLE]] * MOVE_STEP * direction / TRIG_SCALE
    try_move(dx, dy)
end

local function handle_key(key)
    if key == KEY_ESC then
        state[S_QUIT] = 1
    elseif key == KEY_LEFT then
        state[S_ANGLE] = (state[S_ANGLE] - TURN_STEP + ANGLE_COUNT) % ANGLE_COUNT
    elseif key == KEY_RIGHT then
        state[S_ANGLE] = (state[S_ANGLE] + TURN_STEP) % ANGLE_COUNT
    elseif key == KEY_UP then
        move_forward(1)
    elseif key == KEY_DOWN then
        move_forward(-1)
    elseif key == KEY_SPACE then
        strafe(-1)
    elseif key == KEY_ENTER then
        strafe(1)
    end
end

-- ------------------------------------------------------------------ raycast
-- Cast one column.  The hit side is stored in state, since Lua functions can
-- return only one integer cell in this subset.
local function cast_ray(x, w)
    local camera = x * (CAMERA_SCALE * 2) / w - CAMERA_SCALE
    local dir_x, dir_y = cos_table[state[S_ANGLE]], sin_table[state[S_ANGLE]]
    local plane_x, plane_y = -dir_y, dir_x
    local ray_x = dir_x + plane_x * camera / CAMERA_SCALE
    local ray_y = dir_y + plane_y * camera / CAMERA_SCALE

    local ax, ay = abs(ray_x), abs(ray_y)
    if ax < 1 then
        ax = 1
    end
    if ay < 1 then
        ay = 1
    end
    local delta_x = (POS_SCALE << POS_SHIFT) / ax
    local delta_y = (POS_SCALE << POS_SHIFT) / ay

    local map_x, map_y = state[S_X] >> POS_SHIFT, state[S_Y] >> POS_SHIFT
    local side_x, side_y
    local step_x, step_y = 1, 1
    if ray_x < 0 then
        side_x = (state[S_X] - (map_x << POS_SHIFT)) * delta_x / POS_SCALE
        step_x = -1
    else
        side_x = (((map_x + 1) << POS_SHIFT) - state[S_X]) * delta_x / POS_SCALE
        step_x = 1
    end
    if ray_y < 0 then
        side_y = (state[S_Y] - (map_y << POS_SHIFT)) * delta_y / POS_SCALE
        step_y = -1
    else
        side_y = (((map_y + 1) << POS_SHIFT) - state[S_Y]) * delta_y / POS_SCALE
        step_y = 1
    end

    local side, steps = 0, 0
    repeat
        if side_x < side_y then
            side_x = side_x + delta_x
            map_x = map_x + step_x
            side = 0
        else
            side_y = side_y + delta_y
            map_y = map_y + step_y
            side = 1
        end
        if cell_at(map_x, map_y) ~= 0 then
            break
        end
        steps = steps + 1
    until steps >= MAX_STEPS

    local dist = side_x - delta_x
    if side == 1 then
        dist = side_y - delta_y
    end
    if dist < POS_SCALE then
        dist = POS_SCALE
    end
    state[S_SIDE] = side
    return dist
end

-- ------------------------------------------------------------------- drawing
-- The minimap is a framed HUD panel in the top-right corner of the viewport.
-- Cells use the house structure colour; the player is the accent cursor.
local function draw_minimap()
    local vx0 = state[S_VX0]
    local vy0 = state[S_VY0]
    local vx1 = state[S_VX1]
    local vy1 = state[S_VY1]
    local panel_w = MAP_W * MINI_SCALE + MINI_PAD * 2
    local panel_h = MAP_H * MINI_SCALE + MINI_PAD * 2

    local px = vx1 - MINI_MARGIN - panel_w + 1
    px = (px / TILE) * TILE
    local py = vy0 + MINI_MARGIN
    py = (py + TILE - 1) / TILE * TILE
    if px < vx0 or py < vy0 then
        return
    end
    if px + panel_w - 1 > vx1 or py + panel_h - 1 > vy1 then
        return
    end

    fill_rect(px, py, panel_w, panel_h, C_CANVAS)
    hline(px, py, panel_w, C_STRUCT)
    hline(px, py + panel_h - 1, panel_w, C_STRUCT)
    vline(px, py + 1, panel_h - 2, C_STRUCT)
    vline(px + panel_w - 1, py + 1, panel_h - 2, C_STRUCT)

    local ox = px + MINI_PAD
    local oy = py + MINI_PAD
    for my = 0, MAP_H - 1 do
        for mx = 0, MAP_W - 1 do
            if cell_at(mx, my) ~= 0 then
                fill_rect(ox + mx * MINI_SCALE, oy + my * MINI_SCALE,
                          MINI_SCALE, MINI_SCALE, C_STRUCT)
            end
        end
    end

    local cell_x = state[S_X] >> POS_SHIFT
    local cell_y = state[S_Y] >> POS_SHIFT
    local ppx = ox + cell_x * MINI_SCALE
    local ppy = oy + cell_y * MINI_SCALE
    fill_rect(ppx, ppy, MINI_SCALE, MINI_SCALE, C_ACCENT)

    set_color(C_INK)
    local nose_x = ppx + MINI_SCALE / 2 + cos_table[state[S_ANGLE]] * 4 / TRIG_SCALE
    local nose_y = ppy + MINI_SCALE / 2 + sin_table[state[S_ANGLE]] * 4 / TRIG_SCALE
    plot(nose_x, nose_y)
end

local function draw_frame()
    local w = state[S_W]
    local h = state[S_H]

    set_color(C_CANVAS)
    clear()

    -- Inverted header strip: title left, map size right.
    fill_rect(0, 0, w, HEADER_H, C_INK)
    draw_text(SRC_TITLE, TITLE_LEN, TILE, 0, C_CANVAS)
    local sx = w - TILE - STATUS_LEN * GLYPH_ADVANCE
    if sx < TILE then
        sx = TILE
    end
    draw_text(SRC_STATUS, STATUS_LEN, sx, 0, C_CANVAS)

    -- Hairline content box around the first-person view.
    local left = BOX_X
    local right = w - BOX_X
    local top = BOX_TOP
    local bottom = h - FOOTER_H
    hline(left, top, right - left, C_STRUCT)
    hline(left, bottom, right - left, C_STRUCT)
    vline(left, top + 1, bottom - top - 1, C_STRUCT)
    vline(right - 1, top + 1, bottom - top - 1, C_STRUCT)

    local vx0 = state[S_VX0]
    local vy0 = state[S_VY0]
    local vx1 = state[S_VX1]
    local vy1 = state[S_VY1]
    local vw = vx1 - vx0 + 1
    local vh = vy1 - vy0 + 1

    if vw > 0 and vh > 0 then
        -- Canvas floor and ceiling with a single structure hairline horizon.
        local horizon = vy0 + vh / 2
        hline(vx0, horizon, vw, C_STRUCT)

        -- Two close structure tints shade the hit sides while keeping the wall
        -- field uniform.  A crisp ink top edge keeps the silhouette readable.
        for x = 0, vw - 1 do
            local dist = cast_ray(x, vw)
            local line_h = (vh << POS_SHIFT) / dist
            if line_h > vh * 2 then
                line_h = vh * 2
            end
            local wall_y0 = vy0 + (vh - line_h) / 2
            local wall_y1 = wall_y0 + line_h
            if wall_y0 < vy0 then
                wall_y0 = vy0
            end
            if wall_y1 > vy1 + 1 then
                wall_y1 = vy1 + 1
            end
            if state[S_SIDE] == 0 then
                set_color(C_WALL_LIT)
            else
                set_color(C_WALL_DIM)
            end
            for y = wall_y0 + 1, wall_y1 - 1 do
                plot(vx0 + x, y)
            end
            set_color(C_INK)
            plot(vx0 + x, wall_y0)
        end

        -- Accent crosshair at the centre of the view.
        local cx = (vx0 + vx1) / 2
        local cy = (vy0 + vy1) / 2
        set_color(C_ACCENT)
        plot(cx, cy)
        plot(cx - 2, cy)
        plot(cx + 2, cy)
        plot(cx, cy - 2)
        plot(cx, cy + 2)

        draw_minimap()
    end

    -- Muted footer hint, centred on the house 6px advance.
    local hint_x = (w - HINT_LEN * GLYPH_ADVANCE) / 2
    if hint_x < BOX_X then
        hint_x = BOX_X
    end
    draw_text(SRC_HINT, HINT_LEN, hint_x, h - TILE, C_STRUCT)
    draw()
end

-- -------------------------------------------------------------------- start
print_str("RAY | arrows turn | up/down walk | space/enter strafe | esc quit")
if REPORT == 1 then
    print(state, map)
end

if ENABLE == 1 then
    local w, h = screen_size()
    state[S_W] = w
    state[S_H] = h
    state[S_X], state[S_Y] = 384, 384
    state[S_ANGLE] = 0
    state[S_SIDE] = 0
    state[S_FRAMES] = 0
    state[S_LAST] = 0
    state[S_QUIT] = 0
    state[S_VX0] = BOX_X + 1
    state[S_VY0] = BOX_TOP + 1
    state[S_VX1] = w - BOX_X - 2
    state[S_VY1] = h - FOOTER_H - 1

    draw_frame()

    while true do
        if quit_requested() == 1 or state[S_QUIT] == 1 then
            break
        end

        local key = read_key()
        if key == 0 then
            local wait = FRAME_MS - (now_ms() - state[S_LAST])
            if wait > 0 then
                if wait > 50 then
                    wait = 50
                end
                sleep(wait)
                continue
            end
        end

        state[S_LAST] = now_ms()
        if key ~= 0 then
            handle_key(key)
            draw_frame()
        end
        if state[S_QUIT] == 1 then
            break
        end

        state[S_FRAMES] = state[S_FRAMES] + 1
        if MAX_FRAMES ~= 0 and state[S_FRAMES] >= MAX_FRAMES then
            break
        end
    end
end

print_str("RAYCASTER OK")
