-- CE API 桩，用于在没有游戏的情况下冒烟测试 trainer.lua 的 UI/连接/写入逻辑。
local mem = {}
local buttons = {}
local edits = {}
local labels = {}
local row_buttons = {}
local memos = {}
local status_log = {}
local notes_memo, status_memo, probe_memo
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
local shown_messages = {}
function showMessage(msg) shown_messages[#shown_messages + 1] = tostring(msg) end

local event_sprites = {}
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
local pressed = {}
function isKeyPressed(k) return pressed[k] == true end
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
  if n == "get_name" then return event_sprites[obj] or 0 end
  return 0
end
function mono_class_findMethod(cls, name)
  if name == "get_name" then
    if not method_by_name[name] then method_by_name[name] = new_method("Sprite", name) end
    return method_by_name[name]
  end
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
  if field == 9100 then return class_id("LTEData") end
  if field >= 9120 and field <= 9124 then return class_id("Sprite") end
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
  if cls == CLASS["LteServer"] then
    return {
      { name = "loadedData", isStatic = false, offset = 0x38, field = 9100 },
      { name = "_instance", isStatic = true, offset = 0, staticAddress = 0x15200, field = 9101 },
    }
  end
  if cls == CLASS["LTEData"] then
    local f = {
      { name = "LTE_Name", isStatic = false, offset = 0x18, field = 9110 },
      { name = "currencyCount", isStatic = false, offset = 0xD4, field = 9111 },
    }
    for i, suffix in ipairs({ "One", "Two", "Three", "Four" }) do
      f[#f + 1] = { name = "currency" .. suffix, isStatic = false,
                    offset = 0x80 + (i - 1) * 0x10, field = 9120 + i }
      f[#f + 1] = { name = "currency" .. suffix .. "Key", isStatic = false,
                    offset = 0x88 + (i - 1) * 0x10, field = 9130 + i }
    end
    return f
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
local wide_strings = {}
function readString(addr, size, wide) return wide_strings[addr] or "" end
local function put_mono_string(field_addr, sptr, text)
  if field_addr and field_addr ~= 0 then mem[field_addr] = sptr end
  mem[sptr + 16] = #text
  wide_strings[sptr + 20] = text
end
local EVENT_LTE, EVENT_LTD = 0x15000, 0x15100
local function set_event_data(name, count, icons)
  mem[0x15200] = EVENT_LTE
  mem[EVENT_LTE + 0x38] = EVENT_LTD
  mem[EVENT_LTD + 0xD4] = count
  put_mono_string(EVENT_LTD + 0x18, 0x15300, name or "money")
  event_sprites = {}
  for i = 1, 4 do
    local coff = 0x80 + (i - 1) * 0x10
    local koff = 0x88 + (i - 1) * 0x10
    mem[EVENT_LTD + koff] = 0
    if i <= count and icons and icons[i] then
      local saddr = 0x15400 + (i - 1) * 0x40
      local sptr = 0x15500 + (i - 1) * 0x40
      mem[EVENT_LTD + coff] = saddr
      put_mono_string(0, sptr, icons[i])
      event_sprites[saddr] = sptr
    else
      mem[EVENT_LTD + coff] = 0
    end
  end
end
function writeInteger(addr, v) mem[addr] = v; return true end
function readDouble(addr) return mem[addr] or 0.0 end
function writeDouble(addr, v) mem[addr] = v; return true end

local function new_control(kind)
  local c = { Font = {}, Lines = {}, Visible = false, Enabled = true }
  c.show = function() c.Visible = true end
  c.hide = function() c.Visible = false end
  c.bringToFront = function() end
  c.destroy = function() end
  if kind == "memo" then
    c.Lines.setText = function(text)
      c._text = text
    end
  end
  return c
end

function createForm(visible)
  local f = new_control("form")
  f.Visible = visible and true or false
  form = f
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
  if #memos == 1 then notes_memo = m
  elseif #memos == 2 then status_memo = m
  elseif #memos == 3 then probe_memo = m end
  m.Lines.setText = function(text)
    m._text = text
    if m == status_memo then status_log[#status_log + 1] = text end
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
  for i = 1, 13 do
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

_G.CSTS_TRAINER_LANG = "zh" -- 测试固定中文文案
local f, err = loadfile("E:/MOD/CellToSingularity-Trainer/trainer.lua")
if not f then fail("SYNTAX ERROR: " .. tostring(err)) end
local ok, runerr = pcall(f)
if not ok then fail("LOAD ERROR: " .. tostring(runerr)) end
if not auto_connect then fail("NO AUTO CONNECT TIMER") end
if #buttons ~= 40 or #edits ~= 13 or #memos ~= 3 then
  fail(string.format("EXPECTED 40 BUTTONS / 13 EDITS / 3 MEMOS, GOT %d / %d / %d",
    #buttons, #edits, #memos))
end

-- 按钮顺序：
-- 1 置顶 / 2 隐藏 / 3 增加模式 / 4 设为模式
-- 5..30 行按钮（13 行，每行：操作、热键） / 31 高级 / 32 深度备份 / 33 立即保存 / 34 连接
-- 35 重置速度 / 36 恢复默认热键 / 37 探测一次 / 38 导出日志 / 39 重置输入 / 40 语言
for i = 1, 13 do row_buttons[i] = buttons[3 + 2 * i] end
local btn_topmost, btn_hide = buttons[1], buttons[2]
local btn_add_mode, btn_set_mode = buttons[3], buttons[4]
local btn_advanced = buttons[31]
local btn_backup, btn_save, btn_connect = buttons[32], buttons[33], buttons[34]
local btn_reset_hotkeys = buttons[36]
local btn_probe, btn_export_probe, btn_reset_inputs = buttons[37], buttons[38], buttons[39]
local btn_lang = buttons[40]

-- 未连接时：写入按钮禁用、折叠高度 500、高级区隐藏
if row_buttons[1].Enabled ~= false then fail("ROW BUTTON SHOULD BE DISABLED BEFORE CONNECT") end
if btn_save.Enabled ~= false or btn_backup.Enabled ~= false then fail("SAVE BUTTONS SHOULD BE DISABLED BEFORE CONNECT") end
if btn_add_mode.Caption ~= "● 增加" then fail("ADD MODE SHOULD BE ACTIVE BY DEFAULT: " .. tostring(btn_add_mode.Caption)) end
if btn_set_mode.Caption ~= "设为（覆盖）" then fail("SET MODE CAPTION WRONG: " .. tostring(btn_set_mode.Caption)) end
if form.Height ~= 500 then fail("COLLAPSED HEIGHT EXPECTED 500, GOT " .. tostring(form.Height)) end
if notes_memo.Visible then fail("NOTES SHOULD BE HIDDEN WHEN COLLAPSED") end

local okc, errc = pcall(auto_connect)
if not okc then fail("AUTO CONNECT ERROR: " .. tostring(errc)) end
if row_buttons[1].Enabled ~= true then fail("ROW BUTTON SHOULD BE ENABLED AFTER CONNECT") end
if btn_save.Enabled ~= true or btn_backup.Enabled ~= true then fail("SAVE BUTTONS SHOULD BE ENABLED AFTER CONNECT") end

-- 热键不设默认值：初始全部「未设置」
for i = 1, 13 do
  local hb = buttons[4 + 2 * i]
  if hb.Caption ~= "未设置  改" then
    fail("HOTKEY SHOULD BE UNSET BY DEFAULT AT ROW " .. i .. ": " .. tostring(hb.Caption))
  end
end
if btn_reset_hotkeys.Caption ~= "清除全部热键" then fail("CLEAR HOTKEYS CAPTION WRONG") end

local function check_available(expected, tag)
  local t = {}
  for i = 1, 13 do
    if edits[i].Visible then t[#t + 1] = i end
  end
  local got = table.concat(t, ",")
  if got ~= expected then
    fail("AVAILABLE ROWS " .. tag .. " EXPECTED [" .. expected .. "] GOT [" .. got .. "]")
  end
end

-- P5：主模拟可用行 = 通用 + 熵/想法/元比特/知识；其余行常驻但置灰并显示提示
check_available("1,2,3,4,5,8", "main")
-- 只显示当前场景可用货币：隐藏行不再显示提示标签，6 行布局高度 500 + (6-11)*26 = 370
if find_label("仅中生代山谷可用") or find_label("仅超越可用") or find_label("仅探索活动场景可用") then
  fail("HIDDEN ROWS SHOULD NOT SHOW HINTS")
end
if not find_label("熵") or find_label("星尘") then fail("MAIN SCENE ROW LABEL WRONG") end
if form.Height ~= 370 then fail("MAIN HEIGHT EXPECTED 370, GOT " .. tostring(form.Height)) end

local monitor_timer
for _, t in ipairs(timers) do
  if t.Interval == 1500 then monitor_timer = t end
end
if not monitor_timer then fail("NO MONITOR TIMER") end
local ok_mon, err_mon = pcall(monitor_timer.OnTimer, monitor_timer)
if not ok_mon then fail("MONITOR ERROR: " .. tostring(err_mon)) end

-- 顶栏与行内当前值
if not find_label("已连接 · PID 4321") then fail("TOP BAR CONNECTION TEXT MISSING") end
if not find_label("主模拟") then fail("TOP BAR SCENE TEXT MISSING") end
if not find_label("1e2") then fail("ROW VALUE ENTROPY MISSING") end
if not find_label("2e3") then fail("ROW VALUE IDEAS MISSING") end
if not find_label("1000") then fail("ROW VALUE METABITS MISSING") end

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
-- 不可用行点击无效且无副作用
for _, i in ipairs({ 6, 7, 9, 10, 11 }) do click_hidden(i) end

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

monitor_timer.OnTimer(monitor_timer)
if not find_label("1100") then fail("ROW VALUE LOGITS/DARWINIUM MISSING AFTER WRITE") end
if not find_label("1.0001e6") then fail("ROW VALUE ENTROPY MISSING AFTER WRITE") end
if not find_label("1.002e6") then fail("ROW VALUE IDEAS MISSING AFTER WRITE") end
if not find_label("1.001e+06") then fail("ROW VALUE METABITS MISSING AFTER WRITE") end
if not find_label("1e+06") then fail("ROW VALUE KNOWLEDGE MISSING AFTER WRITE") end

-- ===== 模式切换 / 设为模式 =====
click(btn_set_mode)
if btn_set_mode.Caption ~= "● 设为（覆盖）" then fail("SET MODE ACTIVE CAPTION WRONG: " .. tostring(btn_set_mode.Caption)) end
if btn_add_mode.Caption ~= "增加" then fail("ADD MODE INACTIVE CAPTION WRONG") end
for _, i in ipairs({ 1, 2, 3, 4, 5, 8 }) do
  if row_buttons[i].Caption ~= "设为" then fail("EXPECTED 设为 AT ROW " .. i) end
end

local targets = { "1234", "4321", "2.5e7", "3e4", "777", "1e6", "1e6" }
for i = 1, 7 do edits[i].Text = targets[i] end
for i = 1, 5 do click(row_buttons[i]) end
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

-- ===== 存档 / 备份 =====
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
if not find_label("已深度备份。") then fail("LATEST STATUS SHOULD SHOW BACKUP MESSAGE") end

click(btn_add_mode)
if btn_add_mode.Caption ~= "● 增加" then fail("ADD MODE ACTIVE CAPTION WRONG") end
for _, i in ipairs({ 1, 2, 3, 4, 5, 8 }) do
  if row_buttons[i].Caption ~= "增加" then fail("EXPECTED 增加 AT ROW " .. i) end
end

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
  "达尔文元素", "熵", "想法", "知识",
  "累计诱变剂：500",
})

-- 知识「设为」同样写 bank.g，不触碰 Cry.e 与 ItemInfo[stat_science]
click(btn_set_mode)
edits[8].Text = "42"
click(row_buttons[8])
if not approx(mem[bank + 0x50] or 0, 42) then fail("SET KNOWLEDGE WRONG: " .. tostring(mem[bank + 0x50])) end
if not approx(mem[bank + 0x40] or 0, 0) then fail("SET KNOWLEDGE TOUCHED CRY.E") end
if not approx(item_owned, 500) then fail("SET KNOWLEDGE TOUCHED ITEMINFO") end
click(btn_add_mode)

-- ===== P2：探索活动 / 中生代山谷 / 超越场景隔离与新增货币 =====
scene = "event"
check_probe("探索活动场景", {
  "活动货币①", "活动货币②",
})
monitor_timer.OnTimer(monitor_timer)
check_available("1,2,10,11", "event")
if form.Height ~= 318 then fail("EVENT (2 CURRENCIES) HEIGHT EXPECTED 318, GOT " .. tostring(form.Height)) end
if not find_label("探索活动场景") then fail("EVENT SCENE LABEL MISSING") end
if not find_label("场景：探索活动场景") then fail("EVENT SCENE STATUS MISSING") end
click_hidden(3)
click_hidden(4)
for i = 1, 2 do edits[9 + i].Text = "5e8" end
click(row_buttons[10])
click(row_buttons[11])
if not approx(mem[bank + 0x08], 5.25) or mem[bank + 0x10] ~= 8 then fail("EVENT CURRENCY 1 WRITE WRONG") end
if not approx(mem[bank + 0x20], 5.0003) or mem[bank + 0x28] ~= 8 then fail("EVENT CURRENCY 2 WRITE WRONG") end
monitor_timer.OnTimer(monitor_timer)
if not find_label("5.25e8") then fail("EVENT ROW VALUE 1 MISSING") end
if not find_label("5.0003e8") then fail("EVENT ROW VALUE 2 MISSING") end

-- ===== 探索活动 4 货币：动态显示 event3/event4，布局整体下移 =====
set_event_data("money", 4, { "EmojiTwo_4", "EmojiTwo_5", "EmojiTwo_13", "EmojiTwo_14" })
_G.CellToSingularityTrainerRefreshEvent(true)
monitor_timer.OnTimer(monitor_timer)
check_available("1,2,10,11,12,13", "event4")
if form.Height ~= 370 then fail("4-CURRENCY EVENT HEIGHT EXPECTED 370, GOT " .. tostring(form.Height)) end
if btn_advanced.Top ~= 428 - 130 then fail("BELOW CONTROLS SHOULD SHIFT WITH ROWS: " .. tostring(btn_advanced.Top)) end
if not find_label("探索活动货币①（EmojiTwo_4）") then fail("DYNAMIC EVENT LABEL 1 MISSING") end
if not find_label("探索活动货币④（EmojiTwo_14）") then fail("DYNAMIC EVENT LABEL 4 MISSING") end
edits[12].Text = "10"
edits[13].Text = "20"
click(row_buttons[12])
click(row_buttons[13])
if not approx(mem[bank + 0x40] or 0, 10) then
  fail("EVENT CURRENCY 3 (Cry.e) WRITE WRONG: " .. tostring(mem[bank + 0x40]))
end
if not approx(mem[bank + 0x48] or 0, 20) then
  fail("EVENT CURRENCY 4 (Cry.f) WRITE WRONG: " .. tostring(mem[bank + 0x48]))
end
monitor_timer.OnTimer(monitor_timer)
if not find_label("10") then fail("EVENT CURRENCY 3 VALUE MISSING") end
-- 清理测试写入的 Cry.e / Cry.f，避免与中生代山谷（诱变剂缓冲 / 化石）用例串扰
mem[bank + 0x40] = 0
mem[bank + 0x48] = 0
-- 切回 2 货币活动：event3/event4 行隐藏，布局恢复
set_event_data("import", 2, { "IconA", "IconB" })
_G.CellToSingularityTrainerRefreshEvent(true)
monitor_timer.OnTimer(monitor_timer)
check_available("1,2,10,11", "event2")
if form.Height ~= 318 then fail("2-CURRENCY EVENT HEIGHT EXPECTED 318, GOT " .. tostring(form.Height)) end
if btn_advanced.Top ~= 428 - 182 then fail("BELOW CONTROLS SHOULD RETURN: " .. tostring(btn_advanced.Top)) end
if find_label("探索活动货币③（EmojiTwo_13）") then fail("STALE DYNAMIC LABEL AFTER SHRINK") end

scene = "dino"
check_probe("中生代山谷", {
  "诱变剂", "化石",
})
monitor_timer.OnTimer(monitor_timer)
check_available("1,2,6,9", "dino")
if form.Height ~= 318 then fail("DINO HEIGHT EXPECTED 318, GOT " .. tostring(form.Height)) end
if not find_label("中生代山谷") then fail("DINO SCENE LABEL MISSING") end
click_hidden(5)
click_hidden(8)
click_hidden(10)
click(btn_set_mode)
if row_buttons[6].Caption ~= "仅增加" then
  fail("MUTAGEN SHOULD SHOW 仅增加 IN SET MODE: " .. tostring(row_buttons[6].Caption))
end
if row_buttons[6].Enabled ~= false then fail("MUTAGEN SET BUTTON SHOULD BE DISABLED") end
local before_set_reject = #status_log
click(row_buttons[6])
if not status_since(before_set_reject, "只支持增加") then
  fail("SET MODE SHOULD REJECT MUTAGEN")
end
click(btn_add_mode)
if row_buttons[6].Caption ~= "增加" or row_buttons[6].Enabled ~= true then
  fail("MUTAGEN BUTTON NOT RESTORED IN ADD MODE")
end
edits[9].Text = "2e5"
click(row_buttons[9])
if not approx(mem[bank + 0x48], 200000) then fail("FOSSILS WRITE WRONG") end
local invoke_before_mutagen = #invoke_log
click(row_buttons[6])
local mutagen_called = false
for i = invoke_before_mutagen + 1, #invoke_log do
  if invoke_log[i].name == "GiveScience" then mutagen_called = true end
end
if not mutagen_called then fail("MUTAGEN SHOULD CALL GiveScience IN DINO") end
monitor_timer.OnTimer(monitor_timer)
if not find_label("2e+05") then fail("DINO FOSSIL ROW VALUE MISSING") end

scene = "beyond"
check_probe("超越", {
  "星尘", "超越能量", "暗物质",
})
monitor_timer.OnTimer(monitor_timer)
check_available("1,2,3,7", "beyond")
if form.Height ~= 318 then fail("BEYOND HEIGHT EXPECTED 318, GOT " .. tostring(form.Height)) end
if not find_label("星尘") or find_label("熵") then fail("BEYOND SCENE ROW LABEL WRONG") end
for _, idx in ipairs({ 5, 8, 9, 10, 11 }) do click_hidden(idx) end
click(btn_set_mode)
if row_buttons[7].Caption ~= "仅增加" or row_buttons[7].Enabled ~= false then
  fail("DARK SET BUTTON SHOULD BE DISABLED")
end
local before_dark_reject = #status_log
click(row_buttons[7])
if not status_since(before_dark_reject, "只支持增加") then
  fail("SET MODE SHOULD REJECT DARK MATTER")
end
click(btn_add_mode)
click(row_buttons[3])
if not approx(mem[bank + 0x08], 5.5) or mem[bank + 0x10] ~= 8 then fail("STARDUST WRITE WRONG") end
monitor_timer.OnTimer(monitor_timer)
if not find_label("超越") then fail("BEYOND SCENE LABEL MISSING") end
if not find_label("5.5e8") then fail("BEYOND STARDUST ROW VALUE MISSING") end

-- ===== 高级折叠区 / 置顶 / 重置输入 / 恢复默认热键 / 回车执行 =====
if form.Height ~= 318 then fail("HEIGHT SHOULD BE 318 COLLAPSED IN BEYOND, GOT " .. tostring(form.Height)) end
click(btn_advanced)
if form.Height ~= 694 then fail("EXPANDED HEIGHT EXPECTED 694, GOT " .. tostring(form.Height)) end
if not notes_memo.Visible or not status_memo.Visible or not probe_memo.Visible then
  fail("ADVANCED MEMOS SHOULD BE VISIBLE")
end
if not btn_probe.Visible or not btn_reset_hotkeys.Visible then
  fail("ADVANCED BUTTONS SHOULD BE VISIBLE")
end
if not btn_advanced.Caption:find("▾", 1, true) then fail("ADVANCED CAPTION SHOULD SHOW EXPANDED MARK") end
click(btn_advanced)
if form.Height ~= 318 or notes_memo.Visible then fail("ADVANCED SHOULD COLLAPSE BACK") end

click(btn_topmost)
if btn_topmost.Caption ~= "已置顶" then fail("TOPMOST CAPTION WRONG: " .. tostring(btn_topmost.Caption)) end
if settings["topmost"] ~= "1" then fail("TOPMOST NOT PERSISTED") end
click(btn_topmost)
if btn_topmost.Caption ~= "置顶" then fail("TOPMOST OFF CAPTION WRONG") end

edits[1].Text = "abc"
click(btn_reset_inputs)
if edits[1].Text ~= "1000" then fail("RESET INPUTS FAILED: " .. tostring(edits[1].Text)) end
if not find_label("已重置输入。") then fail("LATEST STATUS LABEL NOT UPDATED") end

local capture_timer
for _, t in ipairs(timers) do
  if t.Interval == 20 then capture_timer = t end
end
if not capture_timer then fail("NO CAPTURE TIMER") end
local hk_btn = buttons[4 + 2 * 1]
click(hk_btn)
if hk_btn.Caption ~= "请按键…" then fail("HOTKEY CAPTURE PROMPT MISSING") end
pressed[17] = true; pressed[18] = true; pressed[112] = true
capture_timer.OnTimer(capture_timer)
if hk_btn.Caption ~= "松开按键…" then
  fail("HOTKEY CAPTURE ARMED CAPTION WRONG: " .. tostring(hk_btn.Caption))
end
pressed[17] = nil; pressed[18] = nil; pressed[112] = nil
capture_timer.OnTimer(capture_timer)
if hk_btn.Caption ~= "17+18+112  改" then
  fail("HOTKEY CAPTION AFTER SET WRONG: " .. tostring(hk_btn.Caption))
end
if not find_label("【Logits】热键：17+18+112") then fail("HOTKEY SET STATUS MISSING") end
click(btn_reset_hotkeys)
if hk_btn.Caption ~= "未设置  改" then
  fail("CLEAR HOTKEY SHOULD RESET CAPTION: " .. tostring(hk_btn.Caption))
end
if not find_label("已清除全部热键。") then fail("CLEAR HOTKEYS STATUS MISSING") end

scene = "main"
monitor_timer.OnTimer(monitor_timer)
edits[1].Text = "1000"
if not edits[1].OnKeyPress then fail("EDIT ONKEYPRESS NOT SET") end
local before_enter = #status_log
edits[1].OnKeyPress(edits[1], 13)
if not status_since(before_enter, "【Logits】已增加 1000") then fail("ENTER KEY SHOULD EXECUTE") end

-- ===== 存档版本校验 =====
if _G.CellToSingularityTrainerGameVersion ~= "52_46" then fail("GAME VERSION CONSTANT WRONG") end
if type(_G.CellToSingularityTrainerCheckVersion) ~= "function" then fail("VERSION CHECK NOT EXPOSED") end
local function write_version_save(ver)
  local path = (os.getenv("TEMP") or ".") .. "/csts_smoke_version.gd"
  local f = assert(io.open(path, "wb"))
  f:write("\x01\x0bsaveVersion\x06\x15\x07\x00\x00" .. string.char(#ver) .. ver .. "\x01tail")
  f:close()
  return path
end
local vpath = write_version_save("52_46")
shown_messages = {}
if _G.CellToSingularityTrainerCheckVersion(vpath) ~= true then fail("VERSION MATCH SHOULD RETURN TRUE") end
if #shown_messages ~= 0 then fail("VERSION MATCH SHOULD NOT POPUP") end
if not find_label("存档版本 52_46，与适配版本一致。") then fail("VERSION MATCH STATUS MISSING") end

vpath = write_version_save("53_1")
shown_messages = {}
local before_v = #status_log
if _G.CellToSingularityTrainerCheckVersion(vpath) ~= false then fail("VERSION MISMATCH SHOULD RETURN FALSE") end
if #shown_messages ~= 1 then fail("VERSION MISMATCH SHOULD POPUP ONCE, GOT " .. tostring(#shown_messages)) end
if not shown_messages[1]:find("53_1", 1, true) or not shown_messages[1]:find("52_46", 1, true) then
  fail("VERSION POPUP SHOULD MENTION BOTH VERSIONS")
end
if not status_since(before_v, "不一致") then fail("VERSION MISMATCH STATUS MISSING") end

-- 版本不一致仍允许继续使用：写入照常生效
scene = "main"
monitor_timer.OnTimer(monitor_timer)
edits[1].Text = "5"
local before_after_mismatch = #status_log
click(row_buttons[1])
if not status_since(before_after_mismatch, "【Logits】已增加 5") then
  fail("WRITE SHOULD STILL WORK AFTER VERSION MISMATCH")
end
os.remove(vpath)

-- ===== 多语言：切换英文后可正常操作，再切回中文 =====
if btn_lang.Caption ~= "简体中文" then
  fail("LANG BUTTON INITIAL CAPTION WRONG: " .. tostring(btn_lang.Caption))
end
click(btn_lang)
if btn_lang.Caption ~= "English" then
  fail("LANG BUTTON CAPTION AFTER TOGGLE WRONG: " .. tostring(btn_lang.Caption))
end
if settings["lang"] ~= "en" then fail("LANG SETTING NOT PERSISTED") end
if not find_button("Deep Backup") or find_button("深度备份") then
  fail("EN BACKUP BUTTON CAPTION WRONG")
end
if btn_reset_hotkeys.Caption ~= "Clear All Hotkeys" then fail("EN RESET HOTKEYS CAPTION WRONG") end
if not find_label("Connected · PID 4321") then fail("EN CONN TEXT MISSING") end
if not notes_memo._text:find("Game version 52_46", 1, true) then fail("EN NOTES TEXT MISSING") end
scene = "main"
monitor_timer.OnTimer(monitor_timer)
edits[1].Text = "7"
local before_en = #status_log
click(row_buttons[1])
if not status_since(before_en, "[Logits] Added 7") then fail("EN WRITE STATUS WRONG") end
check_available("1,2,3,4,5,8", "en-main")
if find_label("Main only") or find_label("仅主模拟可用") then fail("HIDDEN ROWS SHOULD NOT SHOW HINTS") end
shown_messages = {}
local en_vpath = write_version_save("53_1")
if _G.CellToSingularityTrainerCheckVersion(en_vpath) ~= false then fail("EN VERSION MISMATCH RESULT WRONG") end
if not shown_messages[1]:find("Save version is 53_1", 1, true) then fail("EN VERSION POPUP WRONG") end
os.remove(en_vpath)

click(btn_lang)
if btn_lang.Caption ~= "简体中文" then fail("LANG BUTTON CAPTION AFTER RESTORE WRONG: " .. tostring(btn_lang.Caption)) end
if settings["lang"] ~= "zh" then fail("LANG SETTING NOT RESTORED") end
if not find_button("深度备份") then fail("ZH BACKUP BUTTON CAPTION MISSING") end
if not find_label("已连接 · PID 4321") then fail("ZH CONN TEXT MISSING") end
if not notes_memo._text:find("适配版本 52_46", 1, true) then fail("ZH NOTES TEXT MISSING") end
monitor_timer.OnTimer(monitor_timer)
edits[1].Text = "3"
local before_zh = #status_log
click(row_buttons[1])
if not status_since(before_zh, "【Logits】已增加 3") then fail("ZH WRITE STATUS WRONG AFTER RESTORE") end

print("SMOKE_OK", action_count, #status_log, "buttons", #buttons)
print("LAST_STATUS:/n" .. tostring(status_log[#status_log]))
