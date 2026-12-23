
-- Cell to Singularity Trainer for Cheat Engine 7.x
-- 货币/Logits 只做“增加指定数值”单次写入；面板按钮 + 可自定义热键。

local function trim(s)
  s = tostring(s or "")
  return (s:gsub("^%s+", ""):gsub("%s+$", ""))
end

-- 解析正数，支持普通数字与科学计数法。
-- 返回 {m=尾数[1,10), E=指数, d=double值或nil}, 或 nil, err。
local function parse_amount(text)
  local s = trim(text)
  if s == "" then
    return nil, "请输入要增加的数值。"
  end
  if s:sub(1, 1) == "+" then
    s = s:sub(2)
  end
  if s == "" then
    return nil, "请输入要增加的数值。"
  end
  if s:sub(1, 1) == "-" then
    return nil, "只能增加，不支持负数。"
  end
  if not s:match("^[%d%.eE%+%-]+$") then
    return nil, "数字格式无效，请输入如 1000、1e6、2.5e15 的正数。"
  end

  local mant, exp = s:match("^([%d%.]+)[eE]([%+%-]?%d+)$")
  if mant then
    -- ok
  else
    if s:find("[eE]") then
      return nil, "科学计数法格式无效，请输入如 1e6 或 2.5e15。"
    end
    mant = s
    exp = "0"
  end

  local intpart, fracpart = mant:match("^(%d*)%.?(%d*)$")
  if not intpart then
    return nil, "数字格式无效，请输入如 1000、1e6、2.5e15 的正数。"
  end
  local digits = intpart .. fracpart
  if not digits:find("%d") then
    return nil, "数字格式无效，请输入如 1000、1e6、2.5e15 的正数。"
  end
  local first = digits:find("[1-9]")
  if not first then
    return nil, "数值必须大于 0。"
  end

  local e0 = tonumber(exp)
  if not e0 then
    return nil, "指数格式无效。"
  end
  if e0 > 100000 or e0 < -100000 then
    return nil, "数值过大或过小，无法写入。"
  end
  local E = e0 + #intpart - first
  local first_digit = digits:sub(first, first)
  local rest = digits:sub(first + 1)
  local m
  if rest ~= "" then
    m = tonumber(first_digit .. "." .. rest)
  else
    m = tonumber(first_digit)
  end
  if not m then
    return nil, "数字格式无效。"
  end
  return { m = m, E = E, d = tonumber(s), text = s }
end

-- BigDouble 加法（mantissa * 10^exponent），返回归一化后的 (m, E)。
local function big_add(m1, E1, m2, E2)
  if m1 == 0 then return m2, E2 end
  if m2 == 0 then return m1, E1 end
  if E1 < E2 then
    m1, m2 = m2, m1
    E1, E2 = E2, E1
  end
  local diff = E1 - E2
  if diff > 11 then
    return m1, E1
  end
  local m = m1 + m2 / (10 ^ diff)
  local E = E1
  if m >= 10 then
    m = m / 10
    E = E + 1
  end
  return m, E
end

local function format_number(v)
  if type(v) ~= "number" then return "—" end
  if v ~= v or v == math.huge or v == -math.huge then return "异常" end
  if v == 0 then return "0" end
  return string.format("%.5g", v)
end

-- BigDouble（mantissa * 10^exponent）的可读格式。
local function format_big(m, E)
  if type(m) ~= "number" or type(E) ~= "number" then return "—" end
  if m ~= m or m == math.huge or m == -math.huge or E ~= E then return "异常" end
  if m == 0 then return "0" end
  return string.format("%.5ge%d", m, E)
end

-- 供独立 Lua 测试用的导出入口（CE 中不会设置该变量）。
if _G.CSTS_TRAINER_TEST then
  _G.CSTS_TRAINER_EXPORT = {
    parse_amount = parse_amount,
    big_add = big_add,
    format_number = format_number,
    format_big = format_big,
  }
  return
end

-- 重新加载表格脚本时，清理上一次创建的窗体和热键。
if type(_G.CellToSingularityTrainerCleanup) == "function" then
  pcall(_G.CellToSingularityTrainerCleanup)
end

local EXE_NAME = "CellToSingularity.exe"
local SETTINGS_KEY = "CellToSingularityTrainer"
local MAX_BIG_EXP = 1002
local TITLE = "Cell to Singularity 修改器"

local ITEMS = {
  { id = "logits",    label = "Logits（罗吉特）", kind = "logits",    default = "1000" },
  { id = "darwinium", label = "达尔文元素",      kind = "darwinium", default = "1000" },
  { id = "entropy",   label = "熵 / 星尘",       kind = "astral",    default = "1e6" },
  { id = "ideas",     label = "想法",            kind = "ideas",     default = "1e6" },
  { id = "metabits",  label = "元比特",          kind = "metabits",  default = "1e6" },
  { id = "mutagen",   label = "诱变剂",          kind = "mutagen",   default = "1e6" },
  { id = "dark",      label = "暗物质",          kind = "dark",      default = "1e6" },
  { id = "knowledge", label = "知识",            kind = "knowledge", default = "1e6" },
  { id = "fossils",   label = "化石",            kind = "fossils",   default = "1e6" },
  { id = "event1",    label = "探索活动货币①",   kind = "event1",    default = "1e6" },
  { id = "event2",    label = "探索活动货币②",   kind = "event2",    default = "1e6" },
}

local MODIFIER_SET = { [16] = true, [17] = true, [18] = true }
local HIDE_KEYS = { 17, 18, 72 } -- Ctrl+Alt+H

-- 捕获热键时可识别的主键（不含修饰键和 Esc）。
local CAPTURE_MAIN = {}
do
  local excluded = { [16] = true, [17] = true, [18] = true, [20] = true, [27] = true,
                     [91] = true, [92] = true, [144] = true, [145] = true }
  local ranges = { { 8, 28 }, { 32, 57 }, { 59, 90 }, { 96, 135 }, { 186, 192 }, { 219, 222 } }
  for _, r in ipairs(ranges) do
    for k = r[1], r[2] do
      if not excluded[k] then
        CAPTURE_MAIN[#CAPTURE_MAIN + 1] = k
      end
    end
  end
end

local unpack_fn = table.unpack or unpack

local settings
do
  local ok, s = pcall(getSettings, SETTINGS_KEY)
  if ok and s then settings = s else settings = {} end
end

local function sget(key, default)
  local v = settings[key]
  if v == nil or v == "" then return default end
  return v
end

local function sset(key, value)
  settings[key] = value
end

local function is_fkey(k)
  return k >= 112 and k <= 135
end

local function combo_text(keys)
  local ok, s = pcall(convertKeyComboToString, unpack_fn(keys))
  if ok and s and s ~= "" then return s end
  return table.concat(keys, "+")
end

local function combo_signature(keys)
  local t = {}
  for i, k in ipairs(keys) do t[i] = k end
  table.sort(t)
  return table.concat(t, ",")
end

local function validate_keys(keys)
  if type(keys) ~= "table" then return false, "invalid" end
  if #keys < 1 or #keys > 5 then return false, "length" end
  local seen = {}
  local hasMod = false
  local mainCount = 0
  local mainKey = nil
  for _, k in ipairs(keys) do
    if type(k) ~= "number" or k % 1 ~= 0 or k < 1 or k > 255 then return false, "key" end
    if seen[k] then return false, "duplicate" end
    seen[k] = true
    if k == 27 then return false, "esc" end
    if MODIFIER_SET[k] then
      hasMod = true
    else
      mainCount = mainCount + 1
      mainKey = k
    end
  end
  if mainCount ~= 1 then return false, "main" end
  if not hasMod and not is_fkey(mainKey) then return false, "needsmod" end
  if seen[17] and seen[18] and seen[72] then return false, "reserved" end
  return true, mainKey
end

local hotkeyKeys = {}

local function keys_conflict(keys, except_index)
  local sig = combo_signature(keys)
  if sig == combo_signature(HIDE_KEYS) then return "隐藏面板热键" end
  for i = 1, #hotkeyKeys do
    if i ~= except_index and combo_signature(hotkeyKeys[i]) == sig then
      return ITEMS[i].label
    end
  end
  return nil
end

local function parse_stored_keys(raw)
  if type(raw) == "number" then raw = tostring(raw) end
  if type(raw) ~= "string" or raw == "" then return nil end
  local t = {}
  for part in string.gmatch(raw, "[^,]+") do
    local n = tonumber(trim(part))
    if not n then return nil end
    t[#t + 1] = n
  end
  if #t == 0 then return nil end
  return t
end

local function default_keys(i)
  return { 17, 18, 111 + i } -- Ctrl+Alt+F1..F11
end

do
  local used = {}
  used[combo_signature(HIDE_KEYS)] = true
  for i, item in ipairs(ITEMS) do
    local keys = parse_stored_keys(sget("hk_" .. item.id, ""))
    local ok = keys and validate_keys(keys)
    if not ok then keys = default_keys(i) end
    local sig = combo_signature(keys)
    if used[sig] then
      keys = default_keys(i)
      sig = combo_signature(keys)
    end
    hotkeyKeys[i] = keys
    used[sig] = true
    sset("hk_" .. item.id, table.concat(keys, ","))
  end
end

-- 重载表格时默认回到「增加」模式，避免误覆盖货币。
local state = { ready = false, pid = 0, last_error = nil, speed = 1.0, symbols = nil, mode = "add", visibleRows = nil }
local edits = {}
local hotkeyButtons = {}
local actionHotkeys = {}
local statusLines = {}
local form, statusMemo, connLabel, speedBar, speedLabel, captureTimer
local btnConnect, btnHide, resetBtn, btnAddMode, btnSetMode, btnSave, btnBackup
local monitorMemo, monitorTimer, probeMemo, btnProbe, btnExportProbe
local apply_scene_layout
local PROBE_LOG_PATH = "E:\\MOD\\CellToSingularity-Trainer\\probe_log.txt"
local probeHistory = {}
local capturingIndex = nil
local captureArmed = false
local captureCombo = nil
local captureRejected = false
local hideHotkey = nil

-- 读取/写入 BigDouble 的 64 位有符号 exponent。
local function read_int64(addr)
  local lo = readInteger(addr)
  local hi = readInteger(addr + 4)
  lo = lo % 4294967296
  hi = hi % 4294967296
  if hi >= 2147483648 then hi = hi - 4294967296 end
  return hi * 4294967296 + lo
end

local function write_int64(addr, value)
  local lo = value % 4294967296
  local hi = math.floor(value / 4294967296) % 4294967296
  if lo >= 2147483648 then lo = lo - 4294967296 end
  if hi >= 2147483648 then hi = hi - 4294967296 end
  local ok1 = writeInteger(addr, lo)
  local ok2 = writeInteger(addr + 4, hi)
  return ok1 and ok2
end

local function set_font(ctrl, size)
  pcall(function()
    ctrl.Font.Name = "Microsoft YaHei"
    ctrl.Font.Size = size or 9
    ctrl.Font.CharSet = 134
  end)
end

local function add_status(msg)
  local line = tostring(msg)
  local ok, ts = pcall(os.date, "%H:%M:%S")
  if ok and ts then line = ts .. "  " .. line end
  statusLines[#statusLines + 1] = line
  while #statusLines > 4 do
    table.remove(statusLines, 1)
  end
  if statusMemo then
    pcall(function()
      statusMemo.Lines.setText(table.concat(statusLines, "\r\n"))
    end)
  end
end

local function set_connection(ready, pid)
  if not connLabel then return end
  if ready then
    pcall(function() connLabel.Caption = "状态：已连接（PID " .. tostring(pid) .. "）" end)
  else
    pcall(function() connLabel.Caption = "状态：未连接" end)
  end
end

local function invoke_static(method, args)
  if not method then error("内部错误：方法句柄为空。") end
  local r, exc = mono_invoke_method(0, method, 0, args or {})
  if r == nil then
    error("调用游戏方法失败：" .. tostring(exc))
  end
  if exc and exc ~= "" then
    error(tostring(exc))
  end
  return r
end

local function scene_flag(method)
  local r = invoke_static(method, {})
  return r == true or (type(r) == "number" and r ~= 0)
end

-- 按 Calculator::UpdateStat 的 IL 分支顺序判定场景。
-- 探索活动与主模拟共用 Cry.backingA/backingB（活动货币①②），必须先判活动，
-- 否则活动场景会被误识别为「熵/想法」，导致写错货币。
local function scene_kind()
  local sym = state.symbols
  if not sym then return "unknown" end
  local m = sym.methods
  if m.is_event and scene_flag(m.is_event) then return "event" end
  if scene_flag(m.is_dino) then return "dino" end
  if scene_flag(m.is_beyond) then return "beyond" end
  if scene_flag(m.is_main) then return "main" end
  return "other"
end

local function read_static_double(method)
  if not method then return nil end
  local ok, r, exc = pcall(mono_invoke_method, 0, method, 0, {})
  if not ok or r == nil then return nil end
  if exc and exc ~= "" then return nil end
  if type(r) == "number" then return r end
  return nil
end

-- ItemInfo 条目余额：主模拟「知识」等 UI 货币以 ItemInfo.owned 为准，
-- Cry 槽位只是结算缓冲，直接改缓冲不会更新 UI。
local function get_item_object(item_id)
  local sym = state.symbols
  if not sym or not sym.methods.item_find then return nil end
  local ok, obj, exc = pcall(mono_invoke_method, 0, sym.methods.item_find, 0, { item_id })
  if not ok or (exc and exc ~= "") then return nil end
  if type(obj) ~= "number" or obj == 0 then return nil end
  return obj
end

local function read_item_double(item_id)
  local sym = state.symbols
  if not sym or not sym.methods.item_get_owned then return nil end
  local obj = get_item_object(item_id)
  if not obj then return nil end
  local ok, val, exc = pcall(mono_invoke_method, 0, sym.methods.item_get_owned, obj, {})
  if not ok or (exc and exc ~= "") or type(val) ~= "number" then return nil end
  return val
end

local function write_item_double(item_id, value, is_set)
  local sym = state.symbols
  if not sym or not sym.methods.item_set_owned then
    error("找不到 ItemInfo.set_ownedDouble，无法写入 " .. item_id .. "。")
  end
  local obj = get_item_object(item_id)
  if not obj then error("找不到 ItemInfo 条目：" .. item_id .. "。") end
  local cur
  if sym.methods.item_get_owned then
    local ok, val, exc = pcall(mono_invoke_method, 0, sym.methods.item_get_owned, obj, {})
    if ok and not (exc and exc ~= "") and type(val) == "number" then cur = val end
  end
  if cur then
    if cur ~= cur or cur == math.huge or cur == -math.huge or cur < 0 then
      error("当前余额异常（NaN/∞/负数），未写入。")
    end
  end
  local nv = value
  if not is_set then
    if not cur then error("无法读取当前余额，未写入。") end
    nv = cur + value
    if nv ~= nv or nv == math.huge or nv == -math.huge then
      error("增加后会超过 double 上限（约 1.8e308），未写入。")
    end
  end
  local ok, r, exc = pcall(mono_invoke_method, 0, sym.methods.item_set_owned, obj, { nv })
  if not ok or (exc and exc ~= "") then
    error("调用 ItemInfo.set_ownedDouble 失败：" .. tostring(exc or r))
  end
  local check = read_item_double(item_id)
  if not check or check ~= nv then
    error("写入后校验失败（ItemInfo 读回值与目标不一致）。")
  end
end

local function resolve_symbols()
  local function find_class(name)
    local c = mono_findClass("", name)
    if not c or c == 0 then
      error("找不到 Mono 类：" .. name .. "（游戏可能已更新，或尚未加载完成）")
    end
    return c
  end
  local function find_method(classname, methodname, params)
    local m = mono_findMethod("", classname, methodname, params)
    if type(m) ~= "number" or m == 0 then
      error("找不到 Mono 方法：" .. classname .. "." .. methodname .. "(" .. params .. ")")
    end
    return m
  end
  local function try_method(classname, methodname, params)
    local ok, m = pcall(mono_findMethod, "", classname, methodname, params)
    if ok and type(m) == "number" and m ~= 0 then return m end
    return nil
  end
  local function try_method_any(classname, methodname)
    local ok, c = pcall(mono_findClass, "", classname)
    if ok and c and c ~= 0 then
      local okm, m = pcall(mono_class_findMethod, c, methodname)
      if okm and type(m) == "number" and m ~= 0 then return m end
    end
    return nil
  end

  local methods = {
    modify_logits = find_method("DooberAndLogitsDebugMenuController", "ModifyLogits", "double,bool"),
    get_logits = try_method("DooberAndLogitsDebugMenuController", "GetLogitsCount", ""),
    modify_darwinium = find_method("DarwiniumDebugMenuController", "ModifyDarwiniumAmount", "double,bool"),
    get_darwinium = try_method("DarwiniumDebugMenuController", "GetDarwiniumCount", ""),
    give_science = find_method("DebugController", "GiveScience", "double"),
    give_darkmatter = find_method("DebugController", "GiveDarkmatter", "double"),
    is_main = find_method("GameScene", "IsMainSim", ""),
    is_beyond = find_method("GameScene", "IsBeyond", ""),
    is_dino = find_method("GameScene", "IsDinosaurSim", ""),
    is_event = try_method("GameScene", "IsEventScene", ""),
    save_file = try_method("SaveSystem", "WriteSaveFile", ""),
    deep_backup = try_method("SaveSystem", "SaveDeepBackup", ""),
    -- 主模拟「知识」余额在 ItemInfo["stat_science"] 上，而非 Cry.e 缓冲槽
    item_find = try_method("ItemInfo", "FindItem", "string") or try_method_any("ItemInfo", "FindItem"),
    item_get_owned = try_method("ItemInfo", "get_ownedDouble", "") or try_method_any("ItemInfo", "get_ownedDouble"),
    item_set_owned = try_method("ItemInfo", "set_ownedDouble", "double") or try_method_any("ItemInfo", "set_ownedDouble"),
  }

  local calcClass = find_class("Calculator")
  local fields = mono_class_enumFields(calcClass, true, false)
  if not fields then error("无法枚举 Calculator 字段。") end
  local bankField, instField
  for _, f in ipairs(fields) do
    if not f.isStatic and f.name == "_bank" then bankField = f end
    if f.isStatic and (f.name == "_instance" or f.name == "instance") then instField = f end
  end
  if not bankField then error("找不到 Calculator._bank 字段（游戏可能已更新）。") end

  -- Calculator 的单例字段在泛型父类上；某些 CE/Mono 版本拿不到该泛型类的静态字段地址。
  -- 这时改用从父类继承来的静态方法 get_instance() 取得单例对象。
  local staticAddr = instField and instField.staticAddress or 0
  local instanceGetter
  if not staticAddr or staticAddr == 0 then
    -- 从 Calculator 本身开始，沿父类链找最近的 get_instance()（避免同名的多层继承方法歧义）。
    local cur, guard = calcClass, 0
    while cur and cur ~= 0 and guard < 64 and not instanceGetter do
      local okm, mlist = pcall(mono_class_enumMethods, cur, false)
      if okm and mlist then
        for _, mm in ipairs(mlist) do
          if mm.name == "get_instance" or mm.name == "GetInstance" or mm.name == "get_Instance" then
            local okp, sig = pcall(mono_method_get_parameters, mm.method)
            if okp and sig and sig.parameters and #sig.parameters == 0 then
              instanceGetter = mm.method
              break
            end
          end
        end
      end
      local pok, parent = pcall(mono_class_getParent, cur)
      cur = (pok and parent and parent ~= 0) and parent or nil
      guard = guard + 1
    end
  end
  if (not staticAddr or staticAddr == 0) and not instanceGetter then
    error("找不到 Calculator 单例入口（_instance 静态字段或 get_instance 方法）。")
  end

  local cryClass = mono_field_getClass(bankField.field)
  if not cryClass or cryClass == 0 then error("无法获取 Cry 类型。") end
  local cryFields = mono_class_enumFields(cryClass, false, true)
  if not cryFields then error("无法枚举 Cry 字段。") end
  local fm = {}
  for _, f in ipairs(cryFields) do fm[f.name] = f end
  local function need_field(name)
    local f = fm[name]
    if not f then error("找不到 Cry 字段：" .. name .. "（游戏可能已更新）") end
    return f
  end

  -- 结构体字段偏移包含对象头；嵌入到 Calculator 后要减去首字段偏移。
  local base = need_field("_a").offset
  local function rel(name)
    return need_field(name).offset - base
  end
  local function big_part(prefix)
    local mf = fm[prefix .. ".mantissa"]
    local ef = fm[prefix .. ".exponent"]
    if mf and ef then
      return mf.offset - base, ef.offset - base
    end
    local parentField = need_field(prefix)
    local bdClass = mono_field_getClass(parentField.field)
    local bdFields = mono_class_enumFields(bdClass, false, false)
    local bm, be
    for _, f in ipairs(bdFields or {}) do
      if not f.isStatic then
        if f.name == "mantissa" then bm = f end
        if f.name == "exponent" then be = f end
      end
    end
    if not bm or not be then error("找不到 BigDouble 的 mantissa/exponent 字段。") end
    local bdBase = bm.offset
    return parentField.offset - base + (bm.offset - bdBase),
           parentField.offset - base + (be.offset - bdBase)
  end

  local a_m, a_e = big_part("backingA")
  local b_m, b_e = big_part("backingB")
  local off = {
    a_m = a_m, a_e = a_e, b_m = b_m, b_e = b_e,
    a_cache = rel("_a"), b_cache = rel("_b"),
    c = rel("c"), d = rel("d"), e = rel("e"),
    f = rel("f"), g = rel("g"), h = rel("h"),
  }

  state.symbols = {
    methods = methods,
    instance_addr = (staticAddr and staticAddr ~= 0) and staticAddr or nil,
    instance_getter = instanceGetter,
    bank_offset = bankField.offset,
    off = off,
  }
end

local function connect_game(silent)
  state.ready = false
  state.symbols = nil
  state.last_error = nil

  local pid = getProcessIDFromProcessName(EXE_NAME)
  if not pid or pid == 0 then
    local msg = "未找到游戏进程 " .. EXE_NAME .. "，请先启动游戏。"
    state.last_error = msg
    set_connection(false)
    if not silent then add_status(msg) end
    return false, msg
  end

  local ok, err = pcall(function()
    if getOpenedProcessID() ~= pid then
      openProcess(pid)
    end
    if getOpenedProcessID() ~= pid then
      error("CE 无法附加到游戏进程。")
    end
    local mok, merr = LaunchMonoDataCollector()
    if not mok then
      error("Mono 初始化失败" .. (merr and ("：" .. tostring(merr)) or "。请确认游戏已进入主界面后点「连接 / 重连」。"))
    end
    local valid = false
    pcall(function() valid = mono_isValid() end)
    if not valid then error("Mono 尚未就绪，请进入游戏主界面后重试。") end
    resolve_symbols()
  end)

  if not ok then
    state.ready = false
    state.symbols = nil
    state.last_error = tostring(err)
    set_connection(false)
    if not silent then add_status("连接失败：" .. tostring(err)) end
    return false, tostring(err)
  end

  state.pid = pid
  state.ready = true
  set_connection(true, pid)
  if apply_scene_layout then
    local lok, lkind = pcall(scene_kind)
    if lok then pcall(apply_scene_layout, lkind) end
  end
  local sp_ok, sp_err = pcall(speedhack_setSpeed, state.speed)
  if not sp_ok and not silent then
    add_status("已连接，但应用速度倍率失败：" .. tostring(sp_err))
  end
  if not silent then
    add_status("已连接游戏（PID " .. tostring(pid) .. "），Mono 已就绪。")
  end
  return true
end

local function ensure_ready()
  if state.ready and state.pid and getOpenedProcessID() == state.pid then
    local ok, valid = pcall(mono_isValid)
    if ok and valid then return end
  end
  state.ready = false
  local ok, err = connect_game(true)
  if not ok then error(err or "未连接游戏。") end
end

local function get_bank_address()
  local sym = state.symbols
  if not sym then error("尚未解析游戏数据，请先连接游戏。") end
  local inst
  local getter_err
  if sym.instance_getter then
    local ok, r, exc = pcall(mono_invoke_method, 0, sym.instance_getter, 0, {})
    if ok and type(r) == "number" and r ~= 0 then
      inst = r
    else
      getter_err = exc
    end
  end
  if (not inst or inst == 0) and sym.instance_addr then
    inst = readPointer(sym.instance_addr)
  end
  if not inst or inst == 0 then
    if getter_err and getter_err ~= "" then
      error("获取 Calculator 单例失败：" .. tostring(getter_err))
    end
    error("游戏中的 Calculator 单例尚未创建（可能还在加载）。")
  end
  return inst + sym.bank_offset
end

local function execute(i)
  local item = ITEMS[i]
  local edit = edits[i]
  if not edit then error("内部错误：未找到输入框。") end

  local is_set = (state.mode == "set")
  if is_set and (item.kind == "mutagen" or item.kind == "dark") then
    error("【" .. item.label .. "】只支持增加，请切换到「增加」模式。")
  end

  local num, perr = parse_amount(edit.Text)
  if not num then error(perr) end

  local is_bank_double = (item.kind == "metabits" or item.kind == "knowledge" or
                          item.kind == "fossils")
  local is_double_arg = (item.kind == "logits" or item.kind == "darwinium" or
                         item.kind == "mutagen" or item.kind == "dark" or is_bank_double)
  if is_double_arg then
    if not num.d or num.d ~= num.d or num.d <= 0 or num.d == math.huge then
      error("数值超过 double 范围（约 1.8e308）或过小，无法写入。")
    end
  else
    if num.E > MAX_BIG_EXP then
      error("数值过大：本面板上限约为 1e1003（指数最多 1002）。")
    end
  end

  ensure_ready()
  local sym = state.symbols
  local bank
  local function get_bank()
    if not bank then bank = get_bank_address() end
    return bank
  end
  local off = sym.off
  local amount_text = trim(edit.Text)
  local verb = is_set and "设为" or "增加"

  local function write_big(moff, eoff, cacheoff, nm, nE)
    if nE > MAX_BIG_EXP then
      error((is_set and "目标值" or "增加后") .. "会超过本面板上限（约 1e1003），未写入。")
    end
    local b = get_bank()
    if not writeDouble(b + moff, nm) then error("写入 mantissa 失败。") end
    if not write_int64(b + eoff, nE) then error("写入 exponent 失败。") end
    if not writeDouble(b + cacheoff, -math.huge) then error("写入缓存标记失败。") end
    if read_int64(b + eoff) ~= nE or readDouble(b + moff) ~= nm then
      error("写入后校验失败。")
    end
  end

  local function update_big(moff, eoff, cacheoff)
    local nm, nE = num.m, num.E
    if not is_set then
      local b = get_bank()
      local cm = readDouble(b + moff)
      local cE = read_int64(b + eoff)
      if cm ~= cm or cm == math.huge or cm == -math.huge or cm < 0 then
        error("当前值异常（NaN/∞/负数），未写入。")
      end
      if cm ~= 0 then
        nm, nE = big_add(cm, cE, num.m, num.E)
      end
    end
    write_big(moff, eoff, cacheoff, nm, nE)
  end

  local function update_double_field(foff)
    local nv = num.d
    if not is_set then
      local b = get_bank()
      local cur = readDouble(b + foff)
      if cur ~= cur or cur == math.huge or cur == -math.huge then
        error("当前值异常（NaN/∞），未写入。")
      end
      nv = cur + num.d
      if nv ~= nv or nv == math.huge or nv == -math.huge then
        error("增加后会超过 double 上限（约 1.8e308），未写入。")
      end
    end
    if not writeDouble(get_bank() + foff, nv) then error("写入失败。") end
    if readDouble(get_bank() + foff) ~= nv then error("写入后校验失败。") end
  end

  local function check_double_room(getter)
    local cur = read_static_double(getter)
    if cur then
      if cur ~= cur or cur == math.huge or cur == -math.huge or cur < 0 then
        error("当前值异常（NaN/∞/负数），未写入。")
      end
      local nv = cur + num.d
      if nv ~= nv or nv == math.huge or nv == -math.huge then
        error("增加后会超过 double 上限（约 1.8e308），未写入。")
      end
    end
  end

  local scene = scene_kind()
  local msg
  if item.kind == "logits" then
    if not is_set then check_double_room(sym.methods.get_logits) end
    invoke_static(sym.methods.modify_logits, { num.d, is_set and 1 or 0 })
    msg = "【" .. item.label .. "】已" .. verb .. " " .. amount_text .. "。"
  elseif item.kind == "darwinium" then
    if not is_set then check_double_room(sym.methods.get_darwinium) end
    invoke_static(sym.methods.modify_darwinium, { num.d, is_set and 1 or 0 })
    msg = "【" .. item.label .. "】已" .. verb .. " " .. amount_text .. "。"
  elseif item.kind == "mutagen" then
    invoke_static(sym.methods.give_science, { num.d })
    msg = "【" .. item.label .. "】已增加 " .. amount_text .. "。"
  elseif item.kind == "dark" then
    invoke_static(sym.methods.give_darkmatter, { num.d })
    msg = "【" .. item.label .. "】已增加 " .. amount_text .. "。"
  elseif item.kind == "astral" then
    if scene == "event" then
      error("当前为探索活动场景：backingA 是活动货币①而非熵/星尘，请改用【探索活动货币①】。")
    elseif scene == "main" then
      update_big(off.a_m, off.a_e, off.a_cache)
      msg = "【熵】已" .. verb .. " " .. amount_text .. "（主模拟）。"
    elseif scene == "beyond" then
      update_big(off.a_m, off.a_e, off.a_cache)
      msg = "【星尘】已" .. verb .. " " .. amount_text .. "（超越）。"
    else
      error("熵 / 星尘只能在主模拟或超越界面使用（主模拟=熵，超越=星尘）。")
    end
  elseif item.kind == "ideas" then
    if scene == "event" then
      error("当前为探索活动场景：backingB 是活动货币②而非想法，请改用【探索活动货币②】。")
    elseif scene ~= "main" then
      error("想法只能在主模拟界面使用。")
    end
    update_big(off.b_m, off.b_e, off.b_cache)
    msg = "【想法】已" .. verb .. " " .. amount_text .. "（主模拟）。"
  elseif item.kind == "metabits" then
    if scene ~= "main" then
      error("元比特只在主模拟使用（熵 → 元比特）。")
    end
    update_double_field(off.d)
    msg = "【元比特】已" .. verb .. " " .. amount_text .. "（主模拟）。"
  elseif item.kind == "knowledge" then
    -- 主模拟知识余额 = bank.g（Cry.g / 存档键 bank_g），同时是知识升级的支付货币；
    -- ItemInfo["stat_science"] 是累计诱变剂（totalMutagen），Cry.e 是诱变剂结算缓冲，两者都不是知识。
    if scene ~= "main" then
      error("知识只在主模拟使用（想法 → 知识）。")
    end
    update_double_field(off.g)
    msg = "【知识】已" .. verb .. " " .. amount_text .. "（Cry.g / bank_g）。"
  elseif item.kind == "fossils" then
    -- Calculator::UpdateStat 恐龙分支：stat_currency（化石）= Cry.f
    if scene ~= "dino" then
      error("化石仅在中生代山谷可用。")
    end
    update_double_field(off.f)
    msg = "【化石】已" .. verb .. " " .. amount_text .. "（中生代山谷）。"
  elseif item.kind == "event1" then
    -- Calculator::UpdateStat 活动分支：stat_currency_event = Cry.backingA
    if scene ~= "event" then
      error("探索活动货币①只能在探索活动场景使用。")
    end
    update_big(off.a_m, off.a_e, off.a_cache)
    msg = "【探索活动货币①】已" .. verb .. " " .. amount_text .. "（活动场景）。"
  elseif item.kind == "event2" then
    -- Calculator::UpdateStat 活动分支：stat_currency_event_2 = Cry.backingB
    if scene ~= "event" then
      error("探索活动货币②只能在探索活动场景使用。")
    end
    update_big(off.b_m, off.b_e, off.b_cache)
    msg = "【探索活动货币②】已" .. verb .. " " .. amount_text .. "（活动场景）。"
  else
    error("未知项目。")
  end

  sset("val_" .. item.id, edit.Text)
  return msg
end

local function run_action(i)
  if capturingIndex then return end
  -- 当前场景隐藏的货币行不响应点击或热键，避免误触发场景拒绝提示。
  if state.visibleRows and state.visibleRows[i] == false then return end
  local item = ITEMS[i]
  local ok, msg = pcall(execute, i)
  if ok then
    add_status(msg)
  else
    add_status("失败（" .. item.label .. "）：" .. tostring(msg))
  end
end

-- ---------- 创建面板 ----------
form = createForm(false)
form.Caption = TITLE
form.Width = 620
form.Height = 940
form.Position = "poScreenCenter"
pcall(function() form.DoNotSaveInTable = true end)
pcall(function() form.FormStyle = "fsSystemStayOnTop" end)
set_font(form, 9)

local actionButtons = {}
local rowLabels = {}
local lowerControls = {}

local function track_lower(ctrl)
  if ctrl then lowerControls[#lowerControls + 1] = { ctrl = ctrl, top = ctrl.Top } end
  return ctrl
end

local function add_label(text, x, y, w, h, size)
  local l = createLabel(form)
  l.Left = x
  l.Top = y
  l.Width = w
  l.Height = h
  l.Caption = text
  pcall(function() l.AutoSize = false end)
  pcall(function() l.WordWrap = true end)
  pcall(function() l.Transparent = true end)
  set_font(l, size or 9)
  return l
end

local function add_button(caption, x, y, w, h)
  local b = createButton(form)
  b.Left = x
  b.Top = y
  b.Width = w
  b.Height = h
  b.Caption = caption
  pcall(function() b.AutoSize = false end)
  set_font(b, 9)
  return b
end

local titleLabel = add_label("Cell to Singularity 数值修改器", 12, 6, 568, 22, 12)
local introLabel = add_label(
  "仅显示当前场景对应货币；输入数值后点击「增加 / 设为」或按热键（点行尾可改键）。",
  12, 28, 568, 22, 9)

add_label("模式：", 12, 54, 46, 22, 9)
btnAddMode = add_button("增加", 60, 52, 110, 24)
btnSetMode = add_button("设为", 178, 52, 110, 24)
add_label("「设为」对诱变剂/暗物质不可用", 298, 54, 282, 22, 9)

monitorMemo = createMemo(form)
monitorMemo.Left = 12
monitorMemo.Top = 80
monitorMemo.Width = 568
monitorMemo.Height = 58
set_font(monitorMemo, 9)
pcall(function() monitorMemo.ReadOnly = true end)
pcall(function() monitorMemo.WordWrap = true end)
pcall(function() monitorMemo.ScrollBars = "ssAutoVertical" end)
pcall(function() monitorMemo.Lines.setText("场景：未连接｜等待游戏…") end)

local head1 = add_label("货币", 12, 146, 120, 18, 9)
local head2 = add_label("要输入的数量", 136, 146, 190, 18, 9)
local head3 = add_label("操作", 330, 146, 76, 18, 9)
local head4 = add_label("热键（点击可改）", 410, 146, 170, 18, 9)

local rowStart = 166
local rowStep = 26
for i, item in ipairs(ITEMS) do
  local y = rowStart + (i - 1) * rowStep
  local lbl = add_label(item.label, 12, y, 120, 22, 9)
  rowLabels[i] = lbl

  local ed = createEdit(form)
  ed.Left = 136
  ed.Top = y
  ed.Width = 190
  ed.Height = 22
  ed.Text = tostring(sget("val_" .. item.id, item.default))
  set_font(ed, 9)
  edits[i] = ed

  local btn = add_button(state.mode == "set" and "设为" or "增加", 330, y, 76, 22)
  local idx = i
  btn.OnClick = function(sender) run_action(idx) end
  actionButtons[i] = btn

  local hb = add_button(combo_text(hotkeyKeys[i]), 410, y, 170, 22)
  hotkeyButtons[i] = hb
end

local function update_mode_ui()
  btnAddMode.Caption = (state.mode == "add") and "增加（当前）" or "增加"
  btnSetMode.Caption = (state.mode == "set") and "设为（当前）" or "设为"
  local caption = (state.mode == "set") and "设为" or "增加"
  for i = 1, #ITEMS do
    if actionButtons[i] then actionButtons[i].Caption = caption end
  end
end

local function set_mode(mode)
  state.mode = mode
  update_mode_ui()
  add_status("已切换为「" .. (mode == "set" and "设为" or "增加") .. "」模式。")
end

btnAddMode.OnClick = function(sender) set_mode("add") end
btnSetMode.OnClick = function(sender) set_mode("set") end
update_mode_ui()

track_lower(add_label("速度倍率（0.10x–10.00x）", 12, 460, 210, 20, 9))
speedBar = createTrackBar(form)
speedBar.Left = 226
speedBar.Top = 452
speedBar.Width = 200
speedBar.Height = 30
speedBar.Min = 10
speedBar.Max = 1000
speedBar.Position = 100
track_lower(speedBar)
speedLabel = track_lower(add_label("1.00x", 432, 460, 56, 20, 9))
resetBtn = track_lower(add_button("重置 1.00x", 498, 454, 82, 24))

statusMemo = createMemo(form)
statusMemo.Left = 12
statusMemo.Top = 494
statusMemo.Width = 568
statusMemo.Height = 54
set_font(statusMemo, 9)
pcall(function() statusMemo.ReadOnly = true end)
pcall(function() statusMemo.WordWrap = true end)
pcall(function() statusMemo.ScrollBars = "ssAutoVertical" end)
track_lower(statusMemo)

local notesText = [==[
【常用货币归属（已确认）】
• 通用：Logits、达尔文元素（任意场景）
• 主模拟：熵(Cry.a) → 元比特(Cry.d)；想法(Cry.b) → 知识(Cry.g / bank_g)
• 中生代山谷：化石(Cry.f)、诱变剂(GiveScience → stat_stored_muta)
• 超越：星尘(Cry.a)、暗物质(GiveDarkmatter → stat_stored_dark)；星座货币仅任务奖励获得，未接入
• 探索活动：活动货币①②(Cry.a/b)，名称随活动变化
• 面板自动按当前场景只显示对应货币，其余隐藏；未连接时显示全部项。
【规则与风险】
• 单次写入（非冻结），支持科学计数法；「设为」覆盖（诱变剂/暗物质仅增加）。
• 知识是 bank.g（知识升级的支付货币）；Cry.e 只是诱变剂结算缓冲（中生代山谷=诱变剂、超越=暗物质），ItemInfo[stat_science] 是累计诱变剂（totalMutagen），均不是知识。
• 活动与主模拟共用 Cry.a/b，活动场景禁用「熵/星尘/想法」；知识仅主模拟开放。
• BigDouble 指数上限 1002（约 1e1003）；double 类上限约 1.8e308。
• Logits/达尔文作弊检测阈值 500000，元比特约 1e75（源码，未官方证实）。
• 修改前点「深度备份」；存档：%USERPROFILE%\AppData\LocalLow\Computer Lunch\Cell to Singularity\savedGames.gd
• 速度用 CE Speedhack（0.10x–10.00x）；隐藏热键 Ctrl+Alt+H。游戏更新后若类/方法失效需更新偏移。
]==]
local notesMemo = createMemo(form)
notesMemo.Left = 12
notesMemo.Top = 556
notesMemo.Width = 568
notesMemo.Height = 150
set_font(notesMemo, 9)
pcall(function() notesMemo.ReadOnly = true end)
pcall(function() notesMemo.WordWrap = true end)
pcall(function() notesMemo.ScrollBars = "ssAutoVertical" end)
pcall(function() notesMemo.Lines.setText(notesText) end)
track_lower(notesMemo)

track_lower(add_label("存档安全", 12, 718, 62, 20, 9))
btnSave = track_lower(add_button("立即保存", 80, 714, 120, 26))
btnBackup = track_lower(add_button("深度备份", 208, 714, 120, 26))
track_lower(add_label("WriteSaveFile / SaveDeepBackup", 338, 718, 242, 20, 9))

btnConnect = track_lower(add_button("连接 / 重连", 12, 750, 120, 26))
btnConnect.OnClick = function(sender) connect_game(false) end

btnHide = track_lower(add_button("隐藏（Ctrl+Alt+H）", 140, 750, 140, 26))

connLabel = track_lower(add_label("状态：未连接", 290, 754, 290, 22, 9))

track_lower(add_label("Cry 槽位只读探测", 12, 782, 160, 20, 9))
btnProbe = track_lower(add_button("探测一次", 12, 804, 110, 24))
btnExportProbe = track_lower(add_button("导出日志", 130, 804, 110, 24))
track_lower(add_label("切换场景/操作后再探测，标注随场景自动变化", 250, 806, 328, 20, 9))
probeMemo = createMemo(form)
probeMemo.Left = 12
probeMemo.Top = 830
probeMemo.Width = 568
probeMemo.Height = 96
set_font(probeMemo, 9)
pcall(function() probeMemo.ReadOnly = true end)
pcall(function() probeMemo.WordWrap = true end)
pcall(function() probeMemo.ScrollBars = "ssAutoVertical" end)
pcall(function() probeMemo.Lines.setText("点击「探测一次」读取 Cry 的 8 个槽位（纯只读，不写入内存）。") end)
track_lower(probeMemo)

captureTimer = createTimer(form, false)
captureTimer.Interval = 20
captureTimer.Enabled = false

-- ---------- 速度 ----------
local function on_speed_change()
  local v = speedBar.Position / 100
  state.speed = v
  speedLabel.Caption = string.format("%.2fx", v)
  if state.ready and state.pid and getOpenedProcessID() == state.pid then
    local ok, err = pcall(speedhack_setSpeed, v)
    if not ok then
      add_status("设置速度失败：" .. tostring(err))
    end
  end
end

speedBar.OnChange = function(sender) on_speed_change() end
resetBtn.OnClick = function(sender)
  speedBar.Position = 100
  on_speed_change()
end

-- ---------- 热键捕获 ----------
local function stop_capture(apply, quiet)
  if captureTimer then captureTimer.Enabled = false end
  local idx = capturingIndex
  local newkeys = captureCombo
  capturingIndex = nil
  captureArmed = false
  captureCombo = nil
  captureRejected = false
  if not idx then return end

  if hotkeyButtons[idx] then
    hotkeyButtons[idx].Caption = combo_text(hotkeyKeys[idx])
  end
  if apply and newkeys then
    hotkeyKeys[idx] = newkeys
    sset("hk_" .. ITEMS[idx].id, table.concat(newkeys, ","))
    if actionHotkeys[idx] then
      local ok, err = pcall(actionHotkeys[idx].setKeys, unpack_fn(newkeys))
      if not ok then add_status("更新热键失败：" .. tostring(err)) end
    end
    if hotkeyButtons[idx] then hotkeyButtons[idx].Caption = combo_text(newkeys) end
    if not quiet then
      add_status("已为【" .. ITEMS[idx].label .. "】设置热键：" .. combo_text(newkeys))
    end
  else
    if not quiet then add_status("已取消热键设置。") end
  end
end

local function start_capture(i)
  if capturingIndex then stop_capture(false, true) end
  capturingIndex = i
  captureArmed = false
  captureRejected = false
  captureCombo = nil
  if hotkeyButtons[i] then hotkeyButtons[i].Caption = "请按键…" end
  if captureTimer then captureTimer.Enabled = true end
  add_status("正在为【" .. ITEMS[i].label .. "】设置热键：按下新组合键（Esc 取消）。捕获期间动作热键暂停。")
end

local function poll_capture()
  if not capturingIndex then return end
  if isKeyPressed(27) then
    stop_capture(false)
    return
  end

  local mods = {}
  if isKeyPressed(17) then mods[#mods + 1] = 17 end
  if isKeyPressed(18) then mods[#mods + 1] = 18 end
  if isKeyPressed(16) then mods[#mods + 1] = 16 end
  local mainKey = nil
  for _, k in ipairs(CAPTURE_MAIN) do
    if isKeyPressed(k) then
      mainKey = k
      break
    end
  end
  local totalDown = #mods + (mainKey and 1 or 0)

  if not captureArmed then
    if mainKey then
      if not captureRejected then
        local keys = {}
        for _, m in ipairs(mods) do keys[#keys + 1] = m end
        keys[#keys + 1] = mainKey
        local ok, reason = validate_keys(keys)
        if not ok then
          captureRejected = true
          if reason == "needsmod" then
            add_status("字母/数字等键需要搭配 Ctrl、Alt 或 Shift；F1–F24 可以单独使用。请重新按下组合键（Esc 取消）。")
          elseif reason == "reserved" then
            add_status("Ctrl+Alt+H 是隐藏面板的保留热键，请换一个组合。")
          else
            add_status("无效组合键：需要恰好一个主键，可搭配 Ctrl/Alt/Shift（最多 5 键）。请重新按下。")
          end
        else
          local conflict = keys_conflict(keys, capturingIndex)
          if conflict then
            captureRejected = true
            add_status("该组合键已被【" .. conflict .. "】占用，请换一个。")
          else
            captureCombo = keys
            captureArmed = true
            if hotkeyButtons[capturingIndex] then hotkeyButtons[capturingIndex].Caption = "松开按键…" end
            add_status("已记录组合键：" .. combo_text(keys) .. "，请松开所有按键。")
          end
        end
      end
    else
      captureRejected = false
    end
  else
    if totalDown == 0 then
      stop_capture(true)
    end
  end
end

captureTimer.OnTimer = function(timer) poll_capture() end

-- ---------- 按场景显示对应货币（其余隐藏并紧凑重排） ----------
local SCENE_NAMES = {
  main = "主模拟", beyond = "超越", dino = "中生代山谷",
  event = "探索活动场景", other = "其他场景", unknown = "未连接",
}
local COMMON_IDS = { logits = true, darwinium = true }
local SCENE_VISIBLE_IDS = {
  main   = { entropy = true, ideas = true, metabits = true, knowledge = true },
  dino   = { mutagen = true, fossils = true },
  beyond = { entropy = true, dark = true }, -- 星尘复用「熵 / 星尘」行
  event  = { event1 = true, event2 = true },
}
local BASE_FORM_HEIGHT = 940
local lastLayoutScene = nil

apply_scene_layout = function(kind)
  if not form then return end
  local visible = {}
  local visCount = 0
  for i, item in ipairs(ITEMS) do
    local show = (kind == "unknown") or COMMON_IDS[item.id] or
                 (SCENE_VISIBLE_IDS[kind] and SCENE_VISIBLE_IDS[kind][item.id])
    show = show and true or false
    visible[i] = show
    local y = rowStart + visCount * rowStep
    if show then visCount = visCount + 1 end
    local row = { rowLabels[i], edits[i], actionButtons[i], hotkeyButtons[i] }
    for _, ctrl in ipairs(row) do
      if ctrl then
        pcall(function() ctrl.Visible = show end)
        if show then pcall(function() ctrl.Top = y end) end
      end
    end
    if rowLabels[i] then
      if item.id == "entropy" and kind == "main" then
        rowLabels[i].Caption = "熵"
      elseif item.id == "entropy" and kind == "beyond" then
        rowLabels[i].Caption = "星尘"
      else
        rowLabels[i].Caption = item.label
      end
    end
  end
  state.visibleRows = visible
  if capturingIndex and not visible[capturingIndex] then
    stop_capture(false, true)
  end

  local dy = (visCount - #ITEMS) * rowStep
  for _, entry in ipairs(lowerControls) do
    pcall(function() entry.ctrl.Top = entry.top + dy end)
  end
  pcall(function() form.Height = BASE_FORM_HEIGHT + dy end)

  if lastLayoutScene ~= kind then
    if lastLayoutScene ~= nil and kind ~= "unknown" then
      add_status("当前场景：" .. (SCENE_NAMES[kind] or "其他场景") .. "，仅显示对应货币。")
    end
    lastLayoutScene = kind
  end
end

for i = 1, #ITEMS do
  local idx = i
  local hb = hotkeyButtons[idx]
  hb.OnClick = function(sender) start_capture(idx) end
  local ok, hk = pcall(createHotkeyEx,
    function() run_action(idx) end,
    function() end,
    unpack_fn(hotkeyKeys[idx]))
  if ok and hk then
    actionHotkeys[idx] = hk
    pcall(function() hk.DelayBetweenActivate = 200 end)
  else
    add_status("注册热键失败（" .. ITEMS[idx].label .. "）：" .. tostring(hk))
  end
end

-- ---------- 存档安全 ----------
btnSave.OnClick = function(sender)
  local ok, msg = pcall(function()
    ensure_ready()
    local m = state.symbols.methods.save_file
    if not m then error("当前游戏版本没有 SaveSystem.WriteSaveFile，无法立即保存。") end
    local r = invoke_static(m, {})
    if r == false or r == 0 then error("WriteSaveFile 返回失败。") end
  end)
  if ok then
    add_status("已触发游戏存档写入（WriteSaveFile）。")
  else
    add_status("立即保存失败：" .. tostring(msg))
  end
end

btnBackup.OnClick = function(sender)
  local ok, msg = pcall(function()
    ensure_ready()
    local m = state.symbols.methods.deep_backup
    if not m then error("当前游戏版本没有 SaveSystem.SaveDeepBackup，无法深度备份。") end
    invoke_static(m, {})
  end)
  if ok then
    add_status("已触发游戏深度备份（SaveDeepBackup）。")
  else
    add_status("深度备份失败：" .. tostring(msg))
  end
end

-- ---------- 实时数值监视 ----------
local function current_scene_text()
  return SCENE_NAMES[scene_kind()] or "其他场景"
end

local function refresh_monitor()
  if not monitorMemo then return end
  local ok, text = pcall(function()
    if not state.ready or not state.symbols then
      return "场景：未连接｜点击「连接 / 重连」或稍候自动连接"
    end
    ensure_ready()
    local sym = state.symbols
    local kind = scene_kind()
    apply_scene_layout(kind)
    local scene = current_scene_text()
    local logits = read_static_double(sym.methods.get_logits)
    local darwinium = read_static_double(sym.methods.get_darwinium)
    local b = get_bank_address()
    local off = sym.off
    local line1 = "场景：" .. scene .. "  ｜  Logits：" .. format_number(logits) ..
                  "  ｜  达尔文元素：" .. format_number(darwinium)
    local a_big = format_big(readDouble(b + off.a_m), read_int64(b + off.a_e))
    local b_big = format_big(readDouble(b + off.b_m), read_int64(b + off.b_e))
    local line2, line3
    if kind == "event" then
      line2 = "活动货币①：" .. a_big .. "  ｜  活动货币②：" .. b_big
      line3 = "（活动场景与主模拟共用 Cry.a/b，熵/想法项已禁用）"
    elseif kind == "dino" then
      line2 = "化石：" .. format_number(readDouble(b + off.f)) ..
              "  ｜  诱变剂缓冲（Cry.e）：" .. format_number(readDouble(b + off.e))
      line3 = ""
    elseif kind == "beyond" then
      line2 = "星尘：" .. a_big .. "  ｜  超越能量：" .. b_big ..
              "  ｜  暗物质：" .. format_number(readDouble(b + off.e))
      line3 = ""
    else
      line2 = "熵：" .. a_big .. "  ｜  想法：" .. b_big ..
              "  ｜  元比特：" .. format_number(readDouble(b + off.d))
      line3 = "知识（Cry.g / bank_g）：" .. format_number(readDouble(b + off.g))
    end
    if line3 ~= "" then
      return line1 .. "\r\n" .. line2 .. "\r\n" .. line3
    end
    return line1 .. "\r\n" .. line2
  end)
  if not ok then
    text = "场景：读取失败（将在下次刷新重试）"
  end
  pcall(function() monitorMemo.Lines.setText(text) end)
end

monitorTimer = createTimer(form, false)
monitorTimer.Interval = 1500
monitorTimer.Enabled = true
monitorTimer.OnTimer = function(timer) refresh_monitor() end

-- ---------- Cry 槽位只读探测 ----------
-- 只读读取 bank 的 8 个槽位，帮助用户对照游戏 UI 确认各货币映射；绝不写入。
local function run_probe()
  local ok, result = pcall(function()
    ensure_ready()
    local sym = state.symbols
    local off = sym.off
    local b = get_bank_address()
    local scene = current_scene_text()
    local function big_str(moff, eoff)
      return format_big(readDouble(b + moff), read_int64(b + eoff))
    end
    local function dbl_str(foff)
      return format_number(readDouble(b + foff))
    end
    local kind = scene_kind()
    local a_label, b_label, e_label, f_label, g_label = "场景相关", "场景相关", "未确认", "未确认", "未确认"
    if kind == "event" then
      a_label, b_label = "活动货币①（stat_currency_event）", "活动货币②（stat_currency_event_2）"
    elseif kind == "dino" then
      a_label = "恐龙场景不更新"
      b_label = "想法（仅主模拟）"
      e_label, f_label = "诱变剂结算缓冲（Cry.e）", "化石（stat_currency）"
    elseif kind == "beyond" then
      a_label = "星尘（stat_stardust）"
      b_label = "超越能量（stat_energy）"
      e_label = "暗物质（stat_dark_matter）"
    elseif kind == "main" then
      a_label, b_label, e_label, g_label = "熵（stat_entropy）", "想法（Cry.b）", "知识结算缓冲（非 UI 余额）", "知识（bank_g）"
    end
    local slots = {
      { "0", "backingA", big_str(off.a_m, off.a_e), a_label },
      { "1", "backingB", big_str(off.b_m, off.b_e), b_label },
      { "2", "c",        dbl_str(off.c), "达尔文元素（Cry.c）" },
      { "3", "d",        dbl_str(off.d), "元比特（主模拟）" },
      { "4", "e",        dbl_str(off.e), e_label },
      { "5", "f",        dbl_str(off.f), f_label },
      { "6", "g",        dbl_str(off.g), g_label },
      { "7", "h",        dbl_str(off.h), "未确认" },
    }
    local ok_ts, ts = pcall(os.date, "%Y-%m-%d %H:%M:%S")
    if not ok_ts then ts = "" end
    local lines = { "[" .. tostring(ts) .. "] 场景：" .. scene .. "  ｜  只读探测（未写入内存）" }
    lines[#lines + 1] = "Logits：" .. format_number(read_static_double(sym.methods.get_logits)) ..
                        "  ｜  达尔文元素：" .. format_number(read_static_double(sym.methods.get_darwinium))
    local kn = read_item_double("stat_science")
    lines[#lines + 1] = "ItemInfo[stat_science].owned（累计诱变剂 totalMutagen，非知识）：" ..
                        (kn and format_number(kn) or "读取失败")
    for _, s in ipairs(slots) do
      lines[#lines + 1] = string.format("槽位%s %-9s = %-16s  %s", s[1], s[2], s[3], s[4])
    end
    return table.concat(lines, "\r\n")
  end)
  if not ok then
    result = "探测失败：" .. tostring(result)
  end
  probeHistory[#probeHistory + 1] = result
  while #probeHistory > 30 do table.remove(probeHistory, 1) end
  if probeMemo then
    pcall(function() probeMemo.Lines.setText(result) end)
  end
  if ok then
    add_status("Cry 8 槽位只读探测完成。")
  else
    add_status("Cry 槽位探测失败：" .. tostring(result))
  end
end

local function export_probe_log()
  if #probeHistory == 0 then
    add_status("尚无探测记录，请先点「探测一次」。")
    return
  end
  local f, err = io.open(PROBE_LOG_PATH, "a")
  if not f then
    add_status("导出失败：" .. tostring(err))
    return
  end
  local ok, werr = pcall(function()
    f:write("\r\n===== Cry 槽位探测记录 =====\r\n")
    for _, rec in ipairs(probeHistory) do
      f:write(rec .. "\r\n")
    end
  end)
  f:close()
  if ok then
    add_status("已导出 " .. #probeHistory .. " 条探测记录到 " .. PROBE_LOG_PATH)
  else
    add_status("导出失败：" .. tostring(werr))
  end
end

btnProbe.OnClick = function(sender) run_probe() end
btnExportProbe.OnClick = function(sender) export_probe_log() end

-- ---------- 面板显示/隐藏 ----------
local function hide_panel()
  if capturingIndex then stop_capture(false, true) end
  form.hide()
end

local function toggle_panel()
  if capturingIndex then return end
  if form.Visible then
    hide_panel()
  else
    form.show()
    form.bringToFront()
  end
end

btnHide.OnClick = function(sender) hide_panel() end

do
  local ok, hk = pcall(createHotkeyEx,
    function() toggle_panel() end,
    function() end,
    unpack_fn(HIDE_KEYS))
  if ok and hk then
    hideHotkey = hk
    pcall(function() hideHotkey.DelayBetweenActivate = 200 end)
  end
end

form.OnClose = function(sender)
  if capturingIndex then stop_capture(false, true) end
  return caHide
end

_G.CellToSingularityTrainerCleanup = function()
  if capturingIndex then
    pcall(stop_capture, false, true)
  end
  if hideHotkey then pcall(function() hideHotkey.destroy() end) end
  for _, hk in ipairs(actionHotkeys or {}) do
    pcall(function() hk.destroy() end)
  end
  if captureTimer then pcall(function() captureTimer.destroy() end) end
  if monitorTimer then pcall(function() monitorTimer.destroy() end) end
  if state.ready and state.pid and state.pid ~= 0 and getOpenedProcessID() == state.pid then
    pcall(speedhack_setSpeed, 1.0)
  end
  if form then pcall(function() form.destroy() end) end
end

form.show()
add_status("面板已加载。正在尝试连接游戏……")
createTimer(500, function()
  connect_game(false)
end)

