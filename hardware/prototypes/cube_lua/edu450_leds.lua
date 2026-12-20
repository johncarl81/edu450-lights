-- EDU-450 ProfiLED: nav lights + per-LED control from companion computer
-- AUX5 = SERVO13_FUNCTION 132 (clock), AUX6 = SERVO14_FUNCTION 94 (Script 1)
-- Requires SCR_ENABLE = 1, SCR_HEAP_SIZE = 100352
--
-- LEDP_MODE: 0 = nav colors (+ white strobe when armed)
--            1 = off
--            2 = custom colors from LEDP_L1..LEDP_L8
--            3 = custom colors + white strobe when armed
-- LEDP_L1..LEDP_L8: per-LED color packed as 0xRRGGBB

local KEY, NUM = 72, 8
assert(param:add_table(KEY, "LEDP_", 1 + NUM), "param table")
assert(param:add_param(KEY, 1, "MODE", 0), "MODE")
for i = 1, NUM do
  assert(param:add_param(KEY, 1 + i, "L" .. i, 0), "L" .. i)
end

local ch = SRV_Channels:find_channel(94)
assert(ch, "set SERVO14_FUNCTION=94")
ch = ch + 1
serialLED:set_num_profiled(ch, NUM)

local function nav_colors()
  for i = 0, NUM - 1 do
    if i < 4 then serialLED:set_RGB(ch, i, 255, 0, 0)
    else          serialLED:set_RGB(ch, i, 0, 255, 0) end
  end
end

local function custom_colors()
  for i = 1, NUM do
    local v = math.floor(param:get("LEDP_L" .. i) or 0)
    serialLED:set_RGB(ch, i - 1, (v >> 16) & 0xFF, (v >> 8) & 0xFF, v & 0xFF)
  end
end

function update()
  local mode = math.floor(param:get("LEDP_MODE") or 0)
  local strobe = arming:is_armed() and (millis():tofloat() % 1000) < 100

  if mode == 1 then
    serialLED:set_RGB(ch, -1, 0, 0, 0)
  elseif mode == 2 then
    custom_colors()
  elseif mode == 3 and strobe then
    serialLED:set_RGB(ch, -1, 255, 255, 255)
  elseif mode == 3 then
    custom_colors()
  elseif strobe then
    serialLED:set_RGB(ch, -1, 255, 255, 255)
  else
    nav_colors()
  end
  serialLED:send(ch)
  return update, 50
end

gcs:send_text(6, "EDU450 LEDs: chan=" .. ch)
return update()
