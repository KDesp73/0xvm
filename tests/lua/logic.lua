-- SPDX-License-Identifier: MIT
-- Boolean operators, short-circuiting, and precedence fixture
function side()
    print(999)
    return 1
end

local zero = 0
local five = 5
local seven = 7

print(five and seven)
print(zero and seven)
print(five or seven)
print(zero or seven)
print(not zero)
print(not five)
print(not five == 0)
print(0 or five and seven)
print(five or zero and side())

if five > 0 and seven > 5 then
    print(100)
end
if zero ~= 0 or seven == 7 then
    print(101)
end
if not (zero ~= 0) and five < seven then
    print(102)
end

-- The right operand must not run when the left one decides the result.
if 0 and side() then
    print(103)
end
if 1 or side() then
    print(104)
end
if 1 and side() then
    print(105)
end
if 0 or side() then
    print(106)
end

const A = 2 and 3
const B = 0 or 4
const C = not 5
print(A)
print(B)
print(C)
