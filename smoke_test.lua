-- CE API 桩，用于在没有游戏的情况下冒烟测试 trainer.lua 的 UI/连接/写入逻辑。
local mem = {}
local buttons = {}
local edits = {}
local labels = {}
local row_buttons = {}
local memos = {}
local status_log = {}
local monitor_text_log = {}
local status_memo, monitor_memo, probe_memo
local timers = {}
local invoke_log = {}
local auto_connect = nil
local opened_pid = 0
local settings = {}
local caHide = 1
local logits_value = 100
local darwinium_value = 100
local item_owned = 500 -- ItemInfo["stat_science"].owned（UI 知识余额）
local scene = "main" -- main | beyond | dino | event

local CLASS = {}
local next_class = 500
local function class_id(name)
  if not CLASS[name] then
    next_class = next_class + 1
    CLASS[name] = next_class
  end
  return CLASS[name]
end

local method_info = {}
local method_by_name = {}
local next_method = 1000
local function new_method(cls, name)
  next_method = next_method + 1
  method_info[next_method] = { cls = cls, name = name }
  return next_method
end

function getSettings() return settings end
function convertKeyComboToString(...)
  local t = { ... }
  return table.concat(t, "+")
end
function isKeyPressed() return false end
function speedhack_setSpeed() return true end
function speedhack_getSpeed() return 1 end
function getProcessIDFromProcessName(name) return 4321 end
function getOpenedProcessID() return opened_pid end
function openProcess(pid) opened_pid = pid end
function LaunchMonoDataCollector() return true end
function mono_isValid() return true end

function mono_findClass(ns, name)
  return class_id(name)
end
function mono_findMethod(ns, cls, name, params)
  local h = method_by_name[name]
  if not h then
    h = new_method(cls, name)
    method_by_name[name] = h
  end
  return h, class_id(cls)
end
function mono_invoke_method(domain, method, obj, args)
  local info = method_info[method]
  if not info then return nil, "unknown method" end
  local n = info.name
  invoke_log[#invoke_log + 1] = { name = n, args = args or {} }
  if n == "IsMainSim" then return (scene == "main") and 1 or 0 end
  if n == "IsBeyond" then return (scene == "beyond") and 1 or 0 end
  if n == "IsDinosaurSim" then return (scene == "dino") and 1 or 0 end
  if n == "IsEventScene" then return (scene == "event") and 1 or 0 end
  if n == "GetLogitsCount" then return logits_value end
  if n == "GetDarwiniumCount" then return darwinium_value end
  if n == "ModifyLogits" then
    if args[2] == 1 then logits_value = args[1] else logits_value = logits_value + args[1] end
    return 0
  end
  if n == "ModifyDarwiniumAmount" then
    if args[2] == 1 then darwinium_value = args[1] else darwinium_value = darwinium_value + args[1] end
    return 0
  end
  if n == "WriteSaveFile" then return 1 end
  if n == "SaveDeepBackup" then return 0 end
  if n == "FindItem" then return args[1] == "stat_science" and 0x3000 or 0 end
  if n == "get_ownedDouble" then return item_owned end
  if n == "set_ownedDouble" then item_owned = args[1]; return 0 end
  if n == "get_instance" then return mem[0x2000] or 0 end
  return 0
end
function mono_class_findMethod(cls, name)
  return method_by_name[name] or 0
end
function mono_method_get_parameters() return { parameters = {} } end
local getter_method
function mono_class_enumMethods(cls)
  if cls == CLASS["Calculator"] then
    if not getter_method then getter_method = new_method("Calculator", "get_instance") end
    return { { name = "get_instance", method = getter_method } }
  end
  return {}
end
function mono_class_getParent() return 0 end
function mono_field_getClass(field)
  if field == 9001 then return class_id("__Cry") end
  return 0
end
function mono_class_enumFields(cls, includeParents, expanded)
  if cls == CLASS["Calculator"] then
    return {
      { name = "_bank", isStatic = false, offset = 0x100, field = 9001 },
      -- 模拟 CE 拿不到泛型父类静态字段地址的情况，迫使走 get_instance() 分支。
      { name = "_instance", isStatic = true, offset = 0, field = 9002 },
    }
  end
  if cls == CLASS["__Cry"] then
    return {
      { name = "_a", offset = 0x10, field = 9010 },
      { name = "backingA.mantissa", offset = 0x18, field = 9011 },
      { name = "backingA.exponent", offset = 0x20, field = 9012 },
      { name = "_b", offset = 0x28, field = 9013 },
      { name = "backingB.mantissa", offset = 0x30, field = 9014 },
      { name = "backingB.exponent", offset = 0x38, field = 9015 },
      { name = "c", offset = 0x40, field = 9016 },
      { name = "d", offset = 0x48, field = 9017 },
      { name = "e", offset = 0x50, field = 9018 },
      { name = "f", offset = 0x58, field = 9019 },
      { name = "g", offset = 0x60, field = 9020 },
      { name = "h", offset = 0x68, field = 9021 },
    }
  end
  return {}
end

function readPointer(addr) return mem[addr] or 0 end
function readInteger(addr) return mem[addr] or 0 end
function writeInteger(addr, v) mem[addr] = v; return true end
function readDouble(addr) return mem[addr] or 0.0 end
function writeDouble(addr, v) mem[addr] = v; return true end

local function new_control(kind)
  local c = { Font = {}, Lines = {}, Visible = false }
  c.show = function() c.Visible = true end
  c.hide = function() c.Visible = false end
  c.bringToFront = function() end
  c.destroy = function() end
  if kind == "memo" then
    c.Lines.setText = function(text)
      status_log[#status_log + 1] = text
      c._text = text
    end
  end
  return c
end

function createForm(visible)
  local f = new_control("form")
  f.Visible = visible and true or false
  return f
end
function createLabel(owner)
  local l = new_control("label")
  labels[#labels + 1] = l
  return l
end
function createEdit(owner)
  local e = new_control("edit")
  edits[#edits + 1] = e
  return e
end
function createButton(owner)
  local b = new_control("button")
  buttons[#buttons + 1] = b
  return b
end
function createMemo(owner)
  local m = new_control("memo")
  memos[#memos + 1] = m
  if #memos == 1 then monitor_memo = m
  elseif #memos == 2 then status_memo = m
  elseif #memos == 4 then probe_memo = m end
  m.Lines.setText = function(text)
    m._text = text
    if m == status_memo then status_log[#status_log + 1] = text end
    if m == monitor_memo then monitor_text_log[#monitor_text_log + 1] = text end
  end
  return m
end
function createTrackBar(owner) return new_control("trackbar") end
function createTimer(a, b)
  local t = { destroy = function() end }
  if type(a) == "number" then
    t.Interval = a
    t.Enabled = true
    t.OnTimer = b
    auto_connect = b
  else
    t.owner = a
    t.Enabled = b or false
    t.Interval = 0
  end
  timers[#timers + 1] = t
  return t
end
function createHotkeyEx(down, up, ...)
  local hk = {}
  hk.keys = { ... }
  function hk.setKeys(...) end
  function hk.destroy() end
  return hk
end

-- 模拟游戏内存：Calculator 实例指针、bank 偏移及初始货币。
mem[0x2000] = 0x1000
local bank = 0x1100
mem[bank + 0x08] = 1.0          -- bank.a.mantissa = 1
mem[bank + 0x10] = 2            -- bank.a.exponent = 2  => 1e2
mem[bank + 0x14] = 0
mem[bank + 0x20] = 2.0          -- bank.b.mantissa = 2
mem[bank + 0x28] = 3            -- bank.b.exponent = 3  => 2e3
mem[bank + 0x2c] = 0
mem[bank + 0x38] = 1000.0       -- bank.d = 1000

local function fail(msg)
  io.stderr:write("SMOKE FAIL: " .. tostring(msg) .. "\n")
  os.exit(1)
end
local function approx(a, b, eps)
  eps = eps or 1e-9
  return math.abs(a - b) <= eps * math.max(1, math.abs(a), math.abs(b))
end
local function find_button(caption)
  for _, b in ipairs(buttons) do
    if b.Caption == caption then return b end
  end
  return nil
end
local function count_buttons(caption)
  local n = 0
  for _, b in ipairs(buttons) do
    if b.Caption == caption then n = n + 1 end
  end
  return n
end
local function snapshot_mem()
  local keys = {}
  for k in pairs(mem) do keys[#keys + 1] = k end
  table.sort(keys)
  local parts = {}
  for _, k in ipairs(keys) do
    parts[#parts + 1] = tostring(k) .. "=" .. tostring(mem[k])
  end
  return table.concat(parts, "|")
end
local function status_since(idx, needle)
  for j = idx + 1, #status_log do
    if type(status_log[j]) == "string" and status_log[j]:find(needle, 1, true) then return true end
  end
  return false
end
local function click(b)
  local ok, err = pcall(b.OnClick, b)
  if not ok then fail("CLICK ERROR: " .. tostring(err)) end
end
local function visible_rows()
  local t = {}
  for i = 1, 11 do
    if edits[i].Visible and row_buttons[i].Visible then t[#t + 1] = i end
  end
  return table.concat(t, ",")
end
local function check_visible(expected, tag)
  local got = visible_rows()
  if got ~= expected then
    fail("VISIBLE ROWS " .. tag .. " EXPECTED [" .. expected .. "] GOT [" .. got .. "]")
  end
end
local function click_hidden(idx)
  local before = #status_log
  local snap = snapshot_mem()
  click(row_buttons[idx])
  if #status_log ~= before then fail("HIDDEN ROW " .. idx .. " WROTE STATUS") end
  if snapshot_mem() ~= snap then fail("HIDDEN ROW " .. idx .. " MODIFIED MEMORY") end
end
local function find_label(caption)
  for _, l in ipairs(labels) do
    if l.Caption == caption then return l end
  end
  return nil
end

local f, err = loadfile("E:/MOD/CellToSingularity-Trainer/trainer.lua")
if not f then fail("SYNTAX ERROR: " .. tostring(err)) end
local ok, runerr = pcall(f)
if not ok then fail("LOAD ERROR: " .. tostring(runerr)) end
if not auto_connect then fail("NO AUTO CONNECT TIMER") end
local okc, errc = pcall(auto_connect)
if not okc then fail("AUTO CONNECT ERROR: " .. tostring(errc)) end

if #buttons ~= 31 or #edits ~= 11 then
  fail(string.format("EXPECTED 31 BUTTONS / 11 EDITS, GOT %d / %d", #buttons, #edits))
end
-- buttons[1]=增加模式, buttons[2]=设为模式；每行依次为操作按钮与热键按钮
for i = 1, 11 do row_buttons[i] = buttons[2 + 2 * i - 1] end
-- P5：主模拟只显示通用 + 熵/想法/元比特/知识
check_visible("1,2,3,4,5,8", "main")
if not find_label("熵") or find_label("星尘") then fail("MAIN SCENE ROW LABEL WRONG") end
local action_count = 0
local status_before_clicks = #status_log
for _, i in ipairs({ 1, 2, 3, 4, 5, 8 }) do
  local b = row_buttons[i]
  if b.Caption ~= "增加" then fail("EXPECTED 增加 AT ROW " .. i) end
  action_count = action_count + 1
  click(b)
end
if action_count ~= 6 then fail("EXPECTED 6 MAIN-SCENE ACTIONS") end
if status_since(status_before_clicks, "失败") then fail("UNEXPECTED FAILURE IN MAIN SCENE") end
-- 隐藏行（诱变剂/暗物质/化石/活动货币）点击无效且无副作用
for _, i in ipairs({ 6, 7, 9, 10, 11 }) do click_hidden(i) end

-- 冒烟校验：bank.a 从 1e2 加 1e6 -> 1.0001e6；bank.b 从 2e3 加 1e6 -> 1.002e6；bank.d 1000 加 1e6。
if not approx(mem[bank + 0x08], 1.0001) or mem[bank + 0x10] ~= 6 or mem[bank + 0x14] ~= 0 then
  fail(string.format("A WRITE WRONG: m=%s e=%s hi=%s", tostring(mem[bank + 0x08]), tostring(mem[bank + 0x10]), tostring(mem[bank + 0x14])))
end
if not approx(mem[bank + 0x20], 1.002) or mem[bank + 0x28] ~= 6 or mem[bank + 0x2c] ~= 0 then
  fail(string.format("B WRITE WRONG: m=%s e=%s hi=%s", tostring(mem[bank + 0x20]), tostring(mem[bank + 0x28]), tostring(mem[bank + 0x2c])))
end
if not approx(mem[bank + 0x38], 1001000.0) then
  fail("D WRITE WRONG: " .. tostring(mem[bank + 0x38]))
end
if not approx(mem[bank + 0x50] or 0, 1000000.0) then
  fail("KNOWLEDGE BANK.G WRITE WRONG: " .. tostring(mem[bank + 0x50]))
end
if not approx(mem[bank + 0x40] or 0, 0) then
  fail("KNOWLEDGE MUST NOT WRITE CRY.E BUFFER: " .. tostring(mem[bank + 0x40]))
end
if not approx(item_owned, 500) then
  fail("KNOWLEDGE MUST NOT WRITE ITEMINFO[STAT_SCIENCE]: " .. tostring(item_owned))
end
if mem[bank + 0x00] ~= -math.huge or mem[bank + 0x18] ~= -math.huge then
  fail("CACHE MARKER WRONG")
end

-- ===== P0 扩展：实时监视 / 设为模式 / 存档安全 =====
local monitor_timer
for _, t in ipairs(timers) do
  if t.Interval == 1500 then monitor_timer = t end
end
if not monitor_timer then fail("NO MONITOR TIMER") end
local ok_mon, err_mon = pcall(monitor_timer.OnTimer, monitor_timer)
if not ok_mon then fail("MONITOR ERROR: " .. tostring(err_mon)) end
local monitor_text = monitor_text_log[#monitor_text_log] or ""
for _, needle in ipairs({
  "场景：主模拟", "Logits：1100", "达尔文元素：1100",
  "熵：1.0001e6", "想法：1.002e6", "元比特：1.001e+06",
  "知识（Cry.g / bank_g）：1e+06",
}) do
  if not monitor_text:find(needle, 1, true) then
    fail("MONITOR TEXT MISSING [" .. needle .. "]: " .. monitor_text)
  end
end

local set_mode_btn = find_button("设为")
if not set_mode_btn then fail("NO SET MODE BUTTON") end
click(set_mode_btn)
if count_buttons("设为") ~= 11 then fail("EXPECTED 11 SET BUTTONS, GOT " .. count_buttons("设为")) end

local set_buttons = {}
for _, b in ipairs(buttons) do
  if b.Caption == "设为" then set_buttons[#set_buttons + 1] = b end
end
local targets = { "1234", "4321", "2.5e7", "3e4", "777", "1e6", "1e6" }
for i = 1, 7 do edits[i].Text = targets[i] end
for i = 1, 5 do click(set_buttons[i]) end
if logits_value ~= 1234 or darwinium_value ~= 4321 then
  fail(string.format("SET STATIC WRONG: logits=%s darwinium=%s", tostring(logits_value), tostring(darwinium_value)))
end
if not approx(mem[bank + 0x08], 2.5) or mem[bank + 0x10] ~= 7 or mem[bank + 0x14] ~= 0 then
  fail(string.format("SET A WRONG: m=%s e=%s hi=%s", tostring(mem[bank + 0x08]), tostring(mem[bank + 0x10]), tostring(mem[bank + 0x14])))
end
if not approx(mem[bank + 0x20], 3) or mem[bank + 0x28] ~= 4 or mem[bank + 0x2c] ~= 0 then
  fail(string.format("SET B WRONG: m=%s e=%s hi=%s", tostring(mem[bank + 0x20]), tostring(mem[bank + 0x28]), tostring(mem[bank + 0x2c])))
end
if not approx(mem[bank + 0x38], 777) then
  fail("SET D WRONG: " .. tostring(mem[bank + 0x38]))
end

local save_btn, backup_btn = find_button("立即保存"), find_button("深度备份")
if not save_btn or not backup_btn then fail("MISSING SAVE BUTTONS") end
local invoke_before = #invoke_log
for _, b in ipairs({ save_btn, backup_btn }) do click(b) end
local save_calls = { WriteSaveFile = false, SaveDeepBackup = false }
for i = invoke_before + 1, #invoke_log do
  save_calls[invoke_log[i].name] = true
end
if not save_calls.WriteSaveFile or not save_calls.SaveDeepBackup then
  fail("SAVE METHODS NOT CALLED")
end

local add_mode_btn = buttons[1]
if add_mode_btn.Caption ~= "增加（当前）" and add_mode_btn.Caption ~= "增加" then
  fail("NO ADD MODE BUTTON")
end
click(add_mode_btn)
if count_buttons("增加") ~= 11 then fail("MODE SWITCH BACK FAILED") end

-- ===== P1：Cry 8 槽位只读探测 =====
local readonly_methods = {
  GetLogitsCount = true, GetDarwiniumCount = true,
  IsMainSim = true, IsBeyond = true, IsDinosaurSim = true, IsEventScene = true,
  get_instance = true, FindItem = true, get_ownedDouble = true,
}
local function check_probe(scene_name, needles)
  local btn = find_button("探测一次")
  local export_btn = find_button("导出日志")
  if not btn or not export_btn or not probe_memo then fail("MISSING PROBE UI") end
  local mem_before = snapshot_mem()
  local invoke_before_probe = #invoke_log
  click(btn)
  local text = probe_memo._text or ""
  if not text:find("场景：" .. scene_name, 1, true) then
    fail("PROBE SCENE WRONG [" .. scene_name .. "]: " .. text)
  end
  if not text:find("只读探测（未写入内存）", 1, true) then fail("PROBE HEADER MISSING") end
  for _, needle in ipairs(needles) do
    if not text:find(needle, 1, true) then
      fail("PROBE TEXT MISSING [" .. needle .. "]: " .. text)
    end
  end
  if snapshot_mem() ~= mem_before then fail("PROBE MODIFIED MEMORY!") end
  for i = invoke_before_probe + 1, #invoke_log do
    if not readonly_methods[invoke_log[i].name] then
      fail("PROBE CALLED NON-READONLY METHOD: " .. invoke_log[i].name)
    end
  end
  return text
end

check_probe("主模拟", {
  "Logits：1234", "达尔文元素：4321",
  "槽位0 backingA  = 2.5e7", "槽位1 backingB  = 3e4",
  "槽位2 c         = 0", "槽位3 d         = 777", "槽位7 h         = 0",
  "达尔文元素（Cry.c）", "熵（stat_entropy）", "想法（Cry.b）",
  "知识结算缓冲（非 UI 余额）", "知识（bank_g）",
  "ItemInfo[stat_science].owned（累计诱变剂 totalMutagen，非知识）：500",
})

-- 知识「设为」同样写 bank.g，不触碰 Cry.e 与 ItemInfo[stat_science]
click(set_mode_btn)
edits[8].Text = "42"
click(set_buttons[8])
if not approx(mem[bank + 0x50] or 0, 42) then fail("SET KNOWLEDGE WRONG: " .. tostring(mem[bank + 0x50])) end
if not approx(mem[bank + 0x40] or 0, 0) then fail("SET KNOWLEDGE TOUCHED CRY.E") end
if not approx(item_owned, 500) then fail("SET KNOWLEDGE TOUCHED ITEMINFO") end
click(add_mode_btn)

-- ===== P2：探索活动 / 中生代山谷 / 超越场景隔离与新增货币 =====
-- 探索活动：Cry.a/b 是活动货币①②，熵/想法必须拒绝
scene = "event"
check_probe("探索活动场景", {
  "活动货币①（stat_currency_event）", "活动货币②（stat_currency_event_2）",
})
monitor_timer.OnTimer(monitor_timer)
check_visible("1,2,10,11", "event")
click_hidden(3) -- 熵/星尘
click_hidden(4) -- 想法
for i = 1, 2 do edits[9 + i].Text = "5e8" end
click(row_buttons[10]) -- 活动货币①
click(row_buttons[11]) -- 活动货币②
if not approx(mem[bank + 0x08], 5.25) or mem[bank + 0x10] ~= 8 then fail("EVENT CURRENCY 1 WRITE WRONG") end
if not approx(mem[bank + 0x20], 5.0003) or mem[bank + 0x28] ~= 8 then fail("EVENT CURRENCY 2 WRITE WRONG") end
monitor_timer.OnTimer(monitor_timer)
monitor_text = monitor_text_log[#monitor_text_log] or ""
for _, needle in ipairs({ "场景：探索活动场景", "活动货币①：5.25e8", "活动货币②：5.0003e8", "熵/想法项已禁用" }) do
  if not monitor_text:find(needle, 1, true) then
    fail("EVENT MONITOR MISSING [" .. needle .. "]: " .. monitor_text)
  end
end

-- 中生代山谷：化石=Cry.f、诱变剂=GiveScience；知识与元比特仅限主模拟
scene = "dino"
check_probe("中生代山谷", {
  "诱变剂结算缓冲（Cry.e）", "化石（stat_currency）",
})
monitor_timer.OnTimer(monitor_timer)
check_visible("1,2,6,9", "dino")
click_hidden(5) -- 元比特
click_hidden(8) -- 知识
click_hidden(10) -- 活动货币①
local before_set_reject = #status_log
click(set_mode_btn)
click(set_buttons[6]) -- 诱变剂设为应拒绝
if not status_since(before_set_reject, "只支持增加") then
  fail("SET MODE SHOULD REJECT MUTAGEN")
end
click(add_mode_btn)
edits[9].Text = "2e5"
click(row_buttons[9]) -- 化石
if not approx(mem[bank + 0x48], 200000) then fail("FOSSILS WRITE WRONG") end
local invoke_before_mutagen = #invoke_log
click(row_buttons[6]) -- 诱变剂
local mutagen_called = false
for i = invoke_before_mutagen + 1, #invoke_log do
  if invoke_log[i].name == "GiveScience" then mutagen_called = true end
end
if not mutagen_called then fail("MUTAGEN SHOULD CALL GiveScience IN DINO") end
monitor_timer.OnTimer(monitor_timer)
monitor_text = monitor_text_log[#monitor_text_log] or ""
for _, needle in ipairs({ "场景：中生代山谷", "化石：2e+05", "诱变剂缓冲（Cry.e）：0" }) do
  if not monitor_text:find(needle, 1, true) then
    fail("DINO MONITOR MISSING [" .. needle .. "]: " .. monitor_text)
  end
end

-- 超越：星尘=Cry.a、暗物质=Cry.e，知识/化石/活动货币必须拒绝
scene = "beyond"
check_probe("超越", {
  "星尘（stat_stardust）", "超越能量（stat_energy）", "暗物质（stat_dark_matter）",
})
monitor_timer.OnTimer(monitor_timer)
check_visible("1,2,3,7", "beyond")
if not find_label("星尘") or find_label("熵") then fail("BEYOND SCENE ROW LABEL WRONG") end
for _, idx in ipairs({ 5, 8, 9, 10, 11 }) do click_hidden(idx) end
local before_dark_reject = #status_log
click(set_mode_btn)
click(set_buttons[7]) -- 暗物质设为应拒绝
if not status_since(before_dark_reject, "只支持增加") then
  fail("SET MODE SHOULD REJECT DARK MATTER")
end
click(add_mode_btn)
click(row_buttons[3]) -- 星尘
if not approx(mem[bank + 0x08], 5.5) or mem[bank + 0x10] ~= 8 then fail("STARDUST WRITE WRONG") end
monitor_timer.OnTimer(monitor_timer)
monitor_text = monitor_text_log[#monitor_text_log] or ""
for _, needle in ipairs({ "场景：超越", "星尘：5.5e8", "超越能量：5.0003e8" }) do
  if not monitor_text:find(needle, 1, true) then
    fail("BEYOND MONITOR MISSING [" .. needle .. "]: " .. monitor_text)
  end
end

print("SMOKE_OK", action_count, #status_log, "buttons", #buttons)
print("LAST_STATUS:\n" .. tostring(status_log[#status_log]))
