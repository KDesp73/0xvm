-- SPDX-License-Identifier: MIT
-- Declarations, multiple assignment, loop steps, and small syntax sugar.
local x
print(x)

local a, b = 1, 2
a, b = b, a
print(a, b)

for i = 1, 5, 2 do
    print(i)
end

for i = 3, 1, -1 do
    print(i)
end

local n = 0
repeat
    n = n + 1
until n == 3
print(n)

print(true)
print(false)

local function double(v)
    return v * 2
end
print(double(21))
