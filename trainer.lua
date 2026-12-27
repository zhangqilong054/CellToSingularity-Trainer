-- Cell to Singularity Trainer for Cheat Engine 7.x
-- 货币/Logits 只做“增加指定数值”单次写入；面板按钮 + 可自定义热键。

-- 适配的游戏版本（存档 savedGames.gd 中的 saveVersion）。
local GAME_VERSION = "52_46"

-- 界面语言：zh（简体中文）/ en（English）。
local LANG = "zh"

-- 按当前语言选择文案。
local function L(zh, en)
  if LANG == "en" then return en end
  return zh
end

local function default_save_path()
  local home = os.getenv("USERPROFILE")
  if not home or home == "" then home = os.getenv("HOME") end
  if not home or home == "" then return nil end
  return home .. "\\AppData\\LocalLow\\Computer Lunch\\Cell to Singularity\\savedGames.gd"
end

-- 从存档读取 saveVersion；文件缺失或解析失败返回 nil。
-- 存档为二进制格式，键与值之间隔着若干控制字节：
--   ... saveVersion \x06\x15\x07\x00\x00\x05 52_46 ...
local function read_save_version(path)
  path = path or default_save_path()
  if not path or path == "" then return nil end
  local f = io.open(path, "rb")
  if not f then return nil end
  local ok, data = pcall(f.read, f, "*a")
  f:close()
  if not ok or type(data) ~= "string" then return nil end
  local pos = data:find("saveVersion", 1, true)
  if not pos then return nil end
  local tail = data:sub(pos + #"saveVersion", pos + #"saveVersion" + 48)
  return tail:match("[%g]+")
end

local function trim(s)
  s = tostring(s or "")
  return (s:gsub("^%s+", ""):gsub("%s+$", ""))
end

-- 解析正数，支持普通数字与科学计数法。
-- 返回 {m=尾数[1,10), E=指数, d=double值或nil}, 或 nil, err。
local function parse_amount(text)
  local s = trim(text)
  if s == "" then
    return nil, L("请输入数值。", "Enter a value.")
  end
  if s:sub(1, 1) == "+" then
    s = s:sub(2)
  end
  if s == "" then
    return nil, L("请输入数值。", "Enter a value.")
  end
  if s:sub(1, 1) == "-" then
    return nil, L("不支持负数。", "Negative values are not supported.")
  end
  if not s:match("^[%d%.eE%+%-]+$") then
    return nil, L("格式无效，示例：1000、1e6、2.5e15。", "Invalid format; e.g. 1000, 1e6, 2.5e15.")
  end

  local mant, exp = s:match("^([%d%.]+)[eE]([%+%-]?%d+)$")
  if mant then
    -- ok
  else
    if s:find("[eE]") then
      return nil, L("科学计数法格式无效，如 1e6。", "Invalid scientific notation; e.g. 1e6.")
    end
    mant = s
    exp = "0"
  end

  local intpart, fracpart = mant:match("^(%d*)%.?(%d*)$")
  if not intpart then
    return nil, L("格式无效，示例：1000、1e6、2.5e15。", "Invalid format; e.g. 1000, 1e6, 2.5e15.")
  end
  local digits = intpart .. fracpart
  if not digits:find("%d") then
    return nil, L("格式无效，示例：1000、1e6、2.5e15。", "Invalid format; e.g. 1000, 1e6, 2.5e15.")
  end
  local first = digits:find("[1-9]")
  if not first then
    return nil, L("数值必须大于 0。", "Value must be greater than 0.")
  end

  local e0 = tonumber(exp)
  if not e0 then
    return nil, L("指数格式无效。", "Invalid exponent.")
  end
  if e0 > 100000 or e0 < -100000 then
    return nil, L("数值超出范围。", "Value out of range.")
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
    return nil, L("格式无效。", "Invalid format.")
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
  if v ~= v or v == math.huge or v == -math.huge then return L("异常", "invalid") end
  if v == 0 then return "0" end
  return string.format("%.5g", v)
end

-- BigDouble（mantissa * 10^exponent）的可读格式。
local function format_big(m, E)
  if type(m) ~= "number" or type(E) ~= "number" then return "—" end
  if m ~= m or m == math.huge or m == -math.huge or E ~= E then return L("异常", "invalid") end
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
    read_save_version = read_save_version,
    GAME_VERSION = GAME_VERSION,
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
  { id = "logits",    label = "Logits",          en = "Logits",           kind = "logits",    default = "1000" },
  { id = "darwinium", label = "达尔文元素",      en = "Darwinium",        kind = "darwinium", default = "1000" },
  { id = "entropy",   label = "熵/星尘",         en = "Entropy/Stardust", kind = "astral",    default = "1e6" },
  { id = "ideas",     label = "想法",            en = "Ideas",            kind = "ideas",     default = "1e6" },
  { id = "metabits",  label = "元比特",          en = "Metabits",         kind = "metabits",  default = "1e6" },
  { id = "mutagen",   label = "诱变剂",          en = "Mutagen",          kind = "mutagen",   default = "1e6" },
  { id = "dark",      label = "暗物质",          en = "Dark Matter",      kind = "dark",      default = "1e6" },
  { id = "knowledge", label = "知识",            en = "Knowledge",        kind = "knowledge", default = "1e6" },
  { id = "fossils",   label = "化石",            en = "Fossils",          kind = "fossils",   default = "1e6" },
  { id = "event1",    label = "探索活动货币①",   en = "Event Currency 1", kind = "event1",    default = "1e6" },
  { id = "event2",    label = "探索活动货币②",   en = "Event Currency 2", kind = "event2",    default = "1e6" },
  { id = "event3",    label = "探索活动货币③",   en = "Event Currency 3", kind = "event3",    default = "1e6" },
  { id = "event4",    label = "探索活动货币④",   en = "Event Currency 4", kind = "event4",    default = "1e6" },
}
-- 活动货币行由 LTEData.currencyCount 决定显示数量（1~4）；名称随图标名动态生成。
local eventLabels = {}

-- 本地化的货币名称。
local function item_label(item)
  if eventLabels and eventLabels[item.id] then return eventLabels[item.id] end
  if LANG == "en" then return item.en or item.label end
  return item.label
end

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

-- 界面语言：设置项优先；其次测试/外部注入；再按系统区域（非中文默认英文）；默认中文。
do
  local saved = sget("lang", "")
  if saved == "en" or saved == "zh" then
    LANG = saved
  elseif _G.CSTS_TRAINER_LANG == "en" or _G.CSTS_TRAINER_LANG == "zh" then
    LANG = _G.CSTS_TRAINER_LANG
  else
    local ok, loc = pcall(os.setlocale, "", "monetary")
    if ok and type(loc) == "string" and loc ~= "" then
      local low = loc:lower()
      if not (low:find("chinese") or low:find("936") or low:find("950") or loc:find("中文")) then
        LANG = "en"
      end
    end
  end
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

local function hotkey_caption(keys)
  if not keys or #keys == 0 then return L("未设置  改", "Not set  Edit") end
  return combo_text(keys) .. L("  改", "  Edit")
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
  if sig == combo_signature(HIDE_KEYS) then return L("隐藏面板热键", "Hide-panel hotkey") end
  for i = 1, #hotkeyKeys do
    if i ~= except_index and combo_signature(hotkeyKeys[i]) == sig then
      return item_label(ITEMS[i])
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

do
  local used = {}
  used[combo_signature(HIDE_KEYS)] = true
  for i, item in ipairs(ITEMS) do
    local keys = parse_stored_keys(sget("hk_" .. item.id, ""))
    local ok = keys and validate_keys(keys)
    -- 热键不设默认值：旧版本自动写入的 Ctrl+Alt+F1..F11 视为未设置。
    if not ok or combo_signature(keys) == combo_signature({ 17, 18, 111 + i }) then
      keys = {}
    end
    local sig = #keys > 0 and combo_signature(keys) or nil
    if sig and used[sig] then
      keys = {}
      sig = nil
    end
    hotkeyKeys[i] = keys
    if sig then used[sig] = true end
    sset("hk_" .. item.id, #keys > 0 and table.concat(keys, ",") or "")
  end
end

-- 重载表格时默认回到「增加」模式，避免误覆盖货币。
local state = {
  ready = false, pid = 0, last_error = nil, speed = 1.0, symbols = nil,
  mode = "add", rowAvailable = nil, topmost = false, advanced = false,
  eventInfo = nil, rowExtra = nil, rowShown = nil, layoutKey = nil,
}
-- 当前活动启用的货币数量（1~4）；未读到配置时回退 2 种。
local function active_event_count()
  local info = state.eventInfo
  local n = info and tonumber(info.count) or 2
  if n < 1 then return 1 elseif n > 4 then return 4 end
  return n
end
local function event_row_active(k)
  return k <= active_event_count()
end
local function row_shown_by_config(item)
  local k = item and item.id and string.match(item.id, "^event(%d)$")
  if not k then return true end
  return tonumber(k) <= active_event_count()
end
local edits = {}
local hotkeyButtons = {}
local actionHotkeys = {}
local statusLines = {}
local form, statusLogMemo, latestStatus, connDot, connText, sceneText, speedBar, speedLabel, captureTimer
local btnConnect, btnHide, btnTopmost, resetBtn, btnAddMode, btnSetMode, btnSave, btnBackup
local btnAdvanced, btnResetHotkeys, btnResetInputs, btnLang
local monitorTimer, probeMemo, btnProbe, btnExportProbe
local apply_scene_layout, update_row_states, set_advanced, stop_capture
local function default_probe_log_path()
  local dir = os.getenv("TEMP")
  if not dir or dir == "" then dir = os.getenv("TMP") end
  if not dir or dir == "" then dir = os.getenv("USERPROFILE") or os.getenv("HOME") or "." end
  return dir .. "\\probe_log.txt"
end
local PROBE_LOG_PATH = default_probe_log_path()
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

local function set_color(ctrl, color)
  if not ctrl then return end
  pcall(function() ctrl.Font.Color = color end)
end

local STATUS_COLORS = { ok = 0x3C781E, err = 0x2828C8, info = 0x555555 }

local function infer_status_level(msg)
  if msg:find("失败") or msg:find("错误") or msg:find("无效") or msg:find("占用")
    or msg:find("缺少") or msg:find("超出") or msg:find("无法") or msg:find("未找到")
    or msg:find("未就绪") or msg:find("不支持") or msg:find("仅限") or msg:find("尚未")
    or msg:find("请先") or msg:find("保留热键")
    or msg:find("^Failed") or msg:find("^Error") or msg:find("invalid") or msg:find("in use")
    or msg:find("missing") or msg:find("exceed") or msg:find("cannot") or msg:find("Cannot")
    or msg:find("not found") or msg:find("not ready") or msg:find("not supported")
    or msg:find(" only") or msg:find("not connected") or msg:find("reserved") then
    return "err"
  end
  return "ok"
end

local function add_status(msg, level)
  local text = tostring(msg)
  level = level or infer_status_level(text)
  local ok, ts = pcall(os.date, "%H:%M:%S")
  local line = (ok and ts) and (ts .. "  " .. text) or text
  statusLines[#statusLines + 1] = line
  while #statusLines > 100 do table.remove(statusLines, 1) end
  if statusLogMemo then
    pcall(function()
      statusLogMemo.Lines.setText(table.concat(statusLines, "\r\n"))
    end)
  end
  if latestStatus then
    pcall(function()
      latestStatus.Caption = text
      latestStatus.Font.Color = STATUS_COLORS[level] or STATUS_COLORS.info
    end)
  end
end

-- 存档版本校验：读取 saveVersion 与适配版本比对；不一致时弹窗提示，但仍允许继续使用。
local function check_game_version(path)
  local ver = read_save_version(path)
  if not ver then
    add_status(L("未读取到存档版本（适配版本 " .. GAME_VERSION .. "），跳过版本校验。",
                 "No save version found (target " .. GAME_VERSION .. "); version check skipped."), "info")
    return nil
  end
  if ver == GAME_VERSION then
    add_status(L("存档版本 " .. ver .. "，与适配版本一致。",
                 "Save version " .. ver .. " matches the target version."), "ok")
    return true
  end
  local msg = L("检测到存档版本为 " .. ver .. "，修改器适配版本为 " .. GAME_VERSION .. "。\n"
      .. "版本不一致时部分货币或场景可能无法识别，修改器仍可继续使用。",
      "Save version is " .. ver .. ", but this trainer targets " .. GAME_VERSION .. ".\n"
      .. "Some currencies or scenes may not be recognized; the trainer remains usable.")
  add_status(L("存档版本 " .. ver .. " 与适配版本 " .. GAME_VERSION .. " 不一致，仍可继续使用。",
               "Save version " .. ver .. " differs from target " .. GAME_VERSION .. "; continuing anyway."), "err")
  pcall(function() showMessage(msg) end)
  return false
end

_G.CellToSingularityTrainerGameVersion = GAME_VERSION
_G.CellToSingularityTrainerCheckVersion = check_game_version

local function set_connection(ready, pid)
  if connDot then
    pcall(function() connDot.Font.Color = ready and 0x4F9E2E or 0x909090 end)
  end
  if connText then
    pcall(function()
      connText.Caption = ready and (L("已连接 · PID ", "Connected · PID ") .. tostring(pid))
        or L("未连接", "Not connected")
    end)
  end
  if update_row_states then pcall(update_row_states) end
end

local function invoke_static(method, args)
  if not method then error(L("缺少方法句柄。", "Missing method handle.")) end
  local r, exc = mono_invoke_method(0, method, 0, args or {})
  if r == nil then
    error(L("调用失败：", "Call failed: ") .. tostring(exc))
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
    error(L("缺少 ItemInfo.set_ownedDouble。", "Missing ItemInfo.set_ownedDouble."))
  end
  local obj = get_item_object(item_id)
  if not obj then error(L("找不到条目：", "Item not found: ") .. item_id) end
  local cur
  if sym.methods.item_get_owned then
    local ok, val, exc = pcall(mono_invoke_method, 0, sym.methods.item_get_owned, obj, {})
    if ok and not (exc and exc ~= "") and type(val) == "number" then cur = val end
  end
  if cur then
    if cur ~= cur or cur == math.huge or cur == -math.huge or cur < 0 then
      error(L("当前值异常，未写入。", "Current value is invalid; not written."))
    end
  end
  local nv = value
  if not is_set then
    if not cur then error(L("无法读取当前值，未写入。", "Cannot read current value; not written.")) end
    nv = cur + value
    if nv ~= nv or nv == math.huge or nv == -math.huge then
      error(L("超出 double 上限，未写入。", "Exceeds the double limit; not written."))
    end
  end
  local ok, r, exc = pcall(mono_invoke_method, 0, sym.methods.item_set_owned, obj, { nv })
  if not ok or (exc and exc ~= "") then
    error(L("写入失败：", "Write failed: ") .. tostring(exc or r))
  end
  local check = read_item_double(item_id)
  if not check or check ~= nv then
    error(L("写入后校验失败。", "Post-write verification failed."))
  end
end

-- 探索活动货币配置读取链路：LteServer 单例 -> loadedData -> LTEData。
-- 任一环缺失返回 nil（回退默认 2 种活动货币），不影响主流程。
local function resolve_event_config()
  local ok, cfg = pcall(function()
    local lteCls = mono_findClass("", "LteServer")
    if type(lteCls) ~= "number" or lteCls == 0 then return nil end
    -- LteServer 继承自泛型单例基类，_instance 静态字段可能在父类上。
    local instAddr = 0
    local cur, guard = lteCls, 0
    while type(cur) == "number" and cur ~= 0 and guard < 8 and instAddr == 0 do
      local okf, fields = pcall(mono_class_enumFields, cur, true, false)
      if okf and fields then
        for _, f in ipairs(fields) do
          if f.isStatic and (f.name == "_instance" or f.name == "instance")
            and type(f.staticAddress) == "number" and f.staticAddress ~= 0 then
            instAddr = f.staticAddress
            break
          end
        end
      end
      local okp, parent = pcall(mono_class_getParent, cur)
      cur = (okp and type(parent) == "number" and parent ~= 0) and parent or nil
      guard = guard + 1
    end
    if instAddr == 0 then return nil end

    local loaded
    local okl, lteFields = pcall(mono_class_enumFields, lteCls, true, true)
    if okl and lteFields then
      for _, f in ipairs(lteFields) do
        if not f.isStatic and f.name == "loadedData" then loaded = f; break end
      end
    end
    if not loaded then return nil end

    local ltdCls = 0
    local okc, fc = pcall(mono_field_getClass, loaded.field)
    if okc and type(fc) == "number" and fc ~= 0 then ltdCls = fc end
    if ltdCls == 0 then
      local okn, c = pcall(mono_findClass, "", "LTEData")
      if okn and type(c) == "number" and c ~= 0 then ltdCls = c end
    end
    if ltdCls == 0 then return nil end

    local okd, ltdFields = pcall(mono_class_enumFields, ltdCls, true, true)
    if not okd or not ltdFields then return nil end
    local fm = {}
    for _, f in ipairs(ltdFields) do
      if not f.isStatic then fm[f.name] = f end
    end
    if not fm["currencyCount"] then return nil end
    local function off_of(name)
      local f = fm[name]
      return f and f.offset or nil
    end
    local currency_offsets, key_offsets = {}, {}
    for i, suffix in ipairs({ "One", "Two", "Three", "Four" }) do
      currency_offsets[i] = off_of("currency" .. suffix)
      key_offsets[i] = off_of("currency" .. suffix .. "Key")
    end
    local sprite_name = 0
    local cf = fm["currencyOne"]
    if cf then
      local oks, spriteCls = pcall(mono_field_getClass, cf.field)
      if oks and type(spriteCls) == "number" and spriteCls ~= 0 then
        local okm, m = pcall(mono_class_findMethod, spriteCls, "get_name")
        if okm and type(m) == "number" and m ~= 0 then sprite_name = m end
      end
    end
    return {
      lte_instance_addr = instAddr,
      loaded_data_off = loaded.offset,
      currency_count_off = fm["currencyCount"].offset,
      currency_offsets = currency_offsets,
      key_offsets = key_offsets,
      lte_name_off = off_of("LTE_Name"),
      sprite_get_name = sprite_name,
    }
  end)
  if ok and type(cfg) == "table" then return cfg end
  return nil
end

local function resolve_symbols()
  local function find_class(name)
    local c = mono_findClass("", name)
    if not c or c == 0 then
      error(L("找不到类：", "Class not found: ") .. name .. L("（游戏未加载或已更新）", " (the game is not loaded or has updated)"))
    end
    return c
  end
  local function find_method(classname, methodname, params)
    local m = mono_findMethod("", classname, methodname, params)
    if type(m) ~= "number" or m == 0 then
      error(L("找不到方法：", "Method not found: ") .. classname .. "." .. methodname)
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
  if not fields then error(L("无法读取 Calculator 字段。", "Cannot read Calculator fields.")) end
  local bankField, instField
  for _, f in ipairs(fields) do
    if not f.isStatic and f.name == "_bank" then bankField = f end
    if f.isStatic and (f.name == "_instance" or f.name == "instance") then instField = f end
  end
  if not bankField then error(L("找不到 Calculator._bank（游戏可能已更新）。", "Calculator._bank not found (the game may have updated).")) end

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
    error(L("找不到 Calculator 单例。", "Calculator singleton not found."))
  end

  local cryClass = mono_field_getClass(bankField.field)
  if not cryClass or cryClass == 0 then error(L("无法获取 Cry 类型。", "Failed to resolve Cry type.")) end
  local cryFields = mono_class_enumFields(cryClass, false, true)
  if not cryFields then error(L("无法读取 Cry 字段。", "Cannot read Cry fields.")) end
  local fm = {}
  for _, f in ipairs(cryFields) do fm[f.name] = f end
  local function need_field(name)
    local f = fm[name]
    if not f then error(L("找不到 Cry 字段：", "Cry field not found: ") .. name .. L("（游戏可能已更新）", " (the game may have updated)")) end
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
    if not bm or not be then error(L("找不到 BigDouble 字段。", "BigDouble fields not found.")) end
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
    event_cfg = resolve_event_config(),
  }
  state.eventInfo = nil
  eventLabels = {}
end

local function connect_game(silent)
  state.ready = false
  state.symbols = nil
  state.last_error = nil

  local pid = getProcessIDFromProcessName(EXE_NAME)
  if not pid or pid == 0 then
    local msg = L("未找到游戏进程，请先启动游戏。", "Game process not found; start the game first.")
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
      error(L("无法附加到游戏进程。", "Cannot attach to the game process."))
    end
    local mok, merr = LaunchMonoDataCollector()
    if not mok then
      error(L("Mono 初始化失败", "Mono initialization failed")
        .. (merr and (L("：", ": ") .. tostring(merr)) or L("，请进入主界面后重试。", "; enter the main screen and try again.")))
    end
    local valid = false
    pcall(function() valid = mono_isValid() end)
    if not valid then error(L("Mono 未就绪，请进入主界面后重试。", "Mono is not ready; enter the main screen and try again.")) end
    resolve_symbols()
  end)

  if not ok then
    state.ready = false
    state.symbols = nil
    state.last_error = tostring(err)
    set_connection(false)
    if not silent then add_status(L("连接失败：", "Connection failed: ") .. tostring(err)) end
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
    add_status(L("应用速度失败：", "Failed to apply speed: ") .. tostring(sp_err))
  end
  if not silent then
    add_status(L("已连接（PID ", "Connected (PID ") .. tostring(pid) .. L("）。", ")."))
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
  if not ok then error(err or L("未连接游戏。", "Not connected to the game.")) end
end

local function get_bank_address()
  local sym = state.symbols
  if not sym then error(L("请先连接游戏。", "Connect to the game first.")) end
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
      error(L("获取单例失败：", "Failed to get singleton: ") .. tostring(getter_err))
    end
    error(L("Calculator 尚未创建（可能还在加载）。", "Calculator is not created yet (the game may still be loading)."))
  end
  return inst + sym.bank_offset
end

local function execute(i)
  local item = ITEMS[i]
  local edit = edits[i]
  if not edit then error(L("未找到输入框。", "Input box not found.")) end

  local is_set = (state.mode == "set")
  if is_set and (item.kind == "mutagen" or item.kind == "dark") then
    error(L("【" .. item_label(item) .. "】只支持增加。", "[" .. item_label(item) .. "] only supports adding."))
  end

  local num, perr = parse_amount(edit.Text)
  if not num then error(perr) end

  local is_bank_double = (item.kind == "metabits" or item.kind == "knowledge" or
                          item.kind == "fossils" or item.kind == "event3" or
                          item.kind == "event4")
  local is_double_arg = (item.kind == "logits" or item.kind == "darwinium" or
                         item.kind == "mutagen" or item.kind == "dark" or is_bank_double)
  if is_double_arg then
    if not num.d or num.d ~= num.d or num.d <= 0 or num.d == math.huge then
      error(L("超出 double 范围（≤1.8e308）。", "Out of double range (<= 1.8e308)."))
    end
  else
    if num.E > MAX_BIG_EXP then
      error(L("超出上限（约 1e1003）。", "Exceeds the limit (about 1e1003)."))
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
  local function done_msg(label, amount)
    if LANG == "en" then
      return "[" .. label .. "] " .. (is_set and "Set to " or "Added ") .. amount .. "."
    end
    return "【" .. label .. "】已" .. (is_set and "设为" or "增加") .. " " .. amount .. "。"
  end
  local function done_add_msg(label, amount)
    if LANG == "en" then
      return "[" .. label .. "] Added " .. amount .. "."
    end
    return "【" .. label .. "】已增加 " .. amount .. "。"
  end

  local function write_big(moff, eoff, cacheoff, nm, nE)
    if nE > MAX_BIG_EXP then
      error(L("超出上限（约 1e1003），未写入。", "Exceeds the limit (about 1e1003); not written."))
    end
    local b = get_bank()
    if not writeDouble(b + moff, nm) then error(L("写入失败。", "Write failed.")) end
    if not write_int64(b + eoff, nE) then error(L("写入失败。", "Write failed.")) end
    if not writeDouble(b + cacheoff, -math.huge) then error(L("写入失败。", "Write failed.")) end
    if read_int64(b + eoff) ~= nE or readDouble(b + moff) ~= nm then
      error(L("写入后校验失败。", "Post-write verification failed."))
    end
  end

  local function update_big(moff, eoff, cacheoff)
    local nm, nE = num.m, num.E
    if not is_set then
      local b = get_bank()
      local cm = readDouble(b + moff)
      local cE = read_int64(b + eoff)
      if cm ~= cm or cm == math.huge or cm == -math.huge or cm < 0 then
        error(L("当前值异常，未写入。", "Current value is invalid; not written."))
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
        error(L("当前值异常，未写入。", "Current value is invalid; not written."))
      end
      nv = cur + num.d
      if nv ~= nv or nv == math.huge or nv == -math.huge then
        error(L("超出 double 上限，未写入。", "Exceeds the double limit; not written."))
      end
    end
    if not writeDouble(get_bank() + foff, nv) then error(L("写入失败。", "Write failed.")) end
    if readDouble(get_bank() + foff) ~= nv then error(L("写入后校验失败。", "Post-write verification failed.")) end
  end

  local function check_double_room(getter)
    local cur = read_static_double(getter)
    if cur then
      if cur ~= cur or cur == math.huge or cur == -math.huge or cur < 0 then
        error(L("当前值异常，未写入。", "Current value is invalid; not written."))
      end
      local nv = cur + num.d
      if nv ~= nv or nv == math.huge or nv == -math.huge then
        error(L("超出 double 上限，未写入。", "Exceeds the double limit; not written."))
      end
    end
  end

  local scene = scene_kind()
  local msg
  if item.kind == "logits" then
    if not is_set then check_double_room(sym.methods.get_logits) end
    invoke_static(sym.methods.modify_logits, { num.d, is_set and 1 or 0 })
    msg = done_msg(item_label(item), amount_text)
  elseif item.kind == "darwinium" then
    if not is_set then check_double_room(sym.methods.get_darwinium) end
    invoke_static(sym.methods.modify_darwinium, { num.d, is_set and 1 or 0 })
    msg = done_msg(item_label(item), amount_text)
  elseif item.kind == "mutagen" then
    invoke_static(sym.methods.give_science, { num.d })
    msg = done_add_msg(item_label(item), amount_text)
  elseif item.kind == "dark" then
    invoke_static(sym.methods.give_darkmatter, { num.d })
    msg = done_add_msg(item_label(item), amount_text)
  elseif item.kind == "astral" then
    if scene == "event" then
      error(L("活动场景请用【探索活动货币①】。", "Use [Event Currency 1] in the Event scene."))
    elseif scene == "main" then
      update_big(off.a_m, off.a_e, off.a_cache)
      msg = done_msg(L("熵", "Entropy"), amount_text)
    elseif scene == "beyond" then
      update_big(off.a_m, off.a_e, off.a_cache)
      msg = done_msg(L("星尘", "Stardust"), amount_text)
    else
      error(L("熵/星尘仅限主模拟或超越。", "Entropy/Stardust is only available in Main Simulation or Beyond."))
    end
  elseif item.kind == "ideas" then
    if scene == "event" then
      error(L("活动场景请用【探索活动货币②】。", "Use [Event Currency 2] in the Event scene."))
    elseif scene ~= "main" then
      error(L("想法仅限主模拟。", "Ideas are only available in the Main Simulation."))
    end
    update_big(off.b_m, off.b_e, off.b_cache)
    msg = done_msg(L("想法", "Ideas"), amount_text)
  elseif item.kind == "metabits" then
    if scene ~= "main" then
      error(L("元比特仅限主模拟。", "Metabits are only available in the Main Simulation."))
    end
    update_double_field(off.d)
    msg = done_msg(L("元比特", "Metabits"), amount_text)
  elseif item.kind == "knowledge" then
    -- 主模拟知识余额 = bank.g（Cry.g / 存档键 bank_g），同时是知识升级的支付货币；
    -- ItemInfo["stat_science"] 是累计诱变剂（totalMutagen），Cry.e 是诱变剂结算缓冲，两者都不是知识。
    if scene ~= "main" then
      error(L("知识仅限主模拟。", "Knowledge is only available in the Main Simulation."))
    end
    update_double_field(off.g)
    msg = done_msg(L("知识", "Knowledge"), amount_text)
  elseif item.kind == "fossils" then
    -- Calculator::UpdateStat 恐龙分支：stat_currency（化石）= Cry.f
    if scene ~= "dino" then
      error(L("化石仅限中生代山谷。", "Fossils are only available in Mesozoic Valley."))
    end
    update_double_field(off.f)
    msg = done_msg(L("化石", "Fossils"), amount_text)
  elseif item.kind == "event1" then
    -- Calculator::UpdateStat 活动分支：stat_currency_event = Cry.backingA
    if scene ~= "event" then
      error(L("仅限探索活动场景。", "Only available in the Exploration Event scene."))
    end
    update_big(off.a_m, off.a_e, off.a_cache)
    msg = done_msg(item_label(item), amount_text)
  elseif item.kind == "event2" then
    -- Calculator::UpdateStat 活动分支：stat_currency_event_2 = Cry.backingB
    if scene ~= "event" then
      error(L("仅限探索活动场景。", "Only available in the Exploration Event scene."))
    end
    update_big(off.b_m, off.b_e, off.b_cache)
    msg = done_msg(item_label(item), amount_text)
  elseif item.kind == "event3" then
    -- 活动第 3 种货币：BankGroupUI 活动分支直接显示 Cry.e（double）
    if scene ~= "event" then
      error(L("仅限探索活动场景。", "Only available in the Exploration Event scene."))
    end
    if not event_row_active(3) then
      error(L("当前活动未启用第 3 种活动货币。", "This event has no 3rd currency."))
    end
    update_double_field(off.e)
    msg = done_msg(item_label(item), amount_text)
  elseif item.kind == "event4" then
    -- 活动第 4 种货币：BankGroupUI 活动分支直接显示 Cry.f（double）
    if scene ~= "event" then
      error(L("仅限探索活动场景。", "Only available in the Exploration Event scene."))
    end
    if not event_row_active(4) then
      error(L("当前活动未启用第 4 种活动货币。", "This event has no 4th currency."))
    end
    update_double_field(off.f)
    msg = done_msg(item_label(item), amount_text)
  else
    error(L("未知项目。", "Unknown item."))
  end

  sset("val_" .. item.id, edit.Text)
  return msg
end

local function run_action(i)
  if capturingIndex then return end
  -- 当前场景不可用的货币行不响应点击或热键，避免误触发场景拒绝提示。
  if state.rowAvailable and state.rowAvailable[i] == false then return end
  if state.rowShown and state.rowShown[i] == false then return end
  local item = ITEMS[i]
  local ok, msg = pcall(execute, i)
  if ok then
    add_status(msg)
  else
    add_status(L("失败（", "Failed (") .. item_label(item) .. L("）：", "): ") .. tostring(msg))
  end
end

-- ---------- 创建面板 ----------
form = createForm(false)
form.Caption = L(TITLE, "Cell to Singularity Trainer")
form.Width = 620
form.Height = 500
form.Position = "poScreenCenter"
pcall(function() form.DoNotSaveInTable = true end)
set_font(form, 9)

local COLOR_NORMAL = 0x000000
local COLOR_MUTED = 0x777777
local COLOR_ACTIVE = 0xCC6600
local COLOR_SEP = 0xB8B8B8
local COLOR_DOT_OK = 0x4F9E2E
local COLOR_DOT_OFF = 0x909090

local actionButtons = {}
local rowLabels = {}
local valueLabels = {}
local rowHints = {}
local advancedControls = {}
local BASE_FORM_HEIGHT = 500
local ADV_FORM_HEIGHT = 876

local translatable = {}
-- 表格行数变化时，需要整体上下平移的控件（状态条、底部按钮与高级区控件）。
local belowRowControls = {}
local function below_row(ctrl)
  if ctrl then
    local top = tonumber(ctrl.Top) or 0
    belowRowControls[#belowRowControls + 1] = { ctrl = ctrl, baseTop = top }
  end
  return ctrl
end
local function add_label(zh, x, y, w, h, size, en)
  local l = createLabel(form)
  l.Left = x
  l.Top = y
  l.Width = w
  l.Height = h
  l.Caption = L(zh, en or zh)
  pcall(function() l.AutoSize = false end)
  pcall(function() l.WordWrap = true end)
  pcall(function() l.Transparent = true end)
  set_font(l, size or 9)
  if en then translatable[#translatable + 1] = { ctrl = l, zh = zh, en = en } end
  return l
end

local function add_button(zh, x, y, w, h, en)
  local b = createButton(form)
  b.Left = x
  b.Top = y
  b.Width = w
  b.Height = h
  b.Caption = L(zh, en or zh)
  pcall(function() b.AutoSize = false end)
  set_font(b, 9)
  if en then translatable[#translatable + 1] = { ctrl = b, zh = zh, en = en } end
  return b
end

local function add_separator(y)
  local l = add_label(string.rep("─", 46), 12, y, 568, 12, 9)
  set_color(l, COLOR_SEP)
  return l
end

local function track_advanced(ctrl)
  if ctrl then
    advancedControls[#advancedControls + 1] = ctrl
    pcall(function() ctrl.Visible = false end)
  end
  return ctrl
end

-- 顶栏：连接状态 + 当前场景 + 窗口操作
connDot = add_label("●", 12, 10, 16, 22, 11)
set_color(connDot, COLOR_DOT_OFF)
connText = add_label("未连接", 30, 10, 180, 22, 10)
sceneText = add_label("", 214, 10, 130, 22, 9)
btnTopmost = add_button("置顶", 330, 6, 58, 26)
btnHide = add_button("隐藏 (Ctrl+Alt+H)", 394, 6, 130, 26, "Hide (Ctrl+Alt+H)")

-- 模式
btnAddMode = add_button("增加", 12, 40, 86, 28)
btnSetMode = add_button("设为（覆盖）", 102, 40, 112, 28)
add_label("诱变剂/暗物质仅可增加；仅显示当前场景货币", 222, 44, 358, 22, 9,
          "Mutagen/Dark Matter: add only; current scene's currencies only")

-- 表格
add_separator(72)
local headerLabels = {
  add_label("货币", 12, 86, 64, 18, 9, "Currency"),
  add_label("当前值", 80, 86, 76, 18, 9, "Value"),
  add_label("输入", 160, 86, 158, 18, 9, "Input"),
  add_label("操作", 322, 86, 72, 18, 9, "Action"),
  add_label("热键", 398, 86, 182, 18, 9, "Hotkey"),
}

local rowStart = 106
local rowStep = 26
for i, item in ipairs(ITEMS) do
  local y = rowStart + (i - 1) * rowStep
  rowLabels[i] = add_label(item_label(item), 12, y, 64, 24, 9)

  local vl = add_label("—", 80, y, 76, 24, 10)
  set_color(vl, COLOR_MUTED)
  valueLabels[i] = vl

  local ed = createEdit(form)
  ed.Left = 160
  ed.Top = y
  ed.Width = 158
  ed.Height = 24
  ed.Text = tostring(sget("val_" .. item.id, item.default))
  set_font(ed, 9)
  pcall(function() ed.Visible = true end)
  edits[i] = ed

  local btn = add_button("增加", 322, y, 72, 24)
  local idx = i
  btn.OnClick = function(sender) run_action(idx) end
  actionButtons[i] = btn

  local hb = add_button(hotkey_caption(hotkeyKeys[i]), 398, y, 182, 24)
  hotkeyButtons[i] = hb

  local hint = add_label("", 160, y, 420, 24, 9)
  set_color(hint, COLOR_MUTED)
  pcall(function() hint.Visible = false end)
  rowHints[i] = hint

  pcall(function()
    ed.OnKeyPress = function(sender, key)
      if key == 13 then run_action(idx) end
      return key
    end
  end)
end

-- 状态条（最新一条，颜色区分成败）
latestStatus = below_row(add_label("", 12, 398, 568, 24, 10))
btnAdvanced = below_row(add_button("▸ 高级：速度 / 槽位探测 / 说明 / 日志", 12, 428, 568, 26))

-- 底部：存档与连接
btnBackup = below_row(add_button("深度备份", 12, 462, 120, 28, "Deep Backup"))
btnSave = below_row(add_button("立即保存", 140, 462, 120, 28, "Save Now"))
below_row(add_label("修改前先备份", 270, 466, 160, 20, 9, "Back up before editing"))
btnConnect = below_row(add_button("连接/重连", 448, 462, 132, 28, "Connect / Reconnect"))
btnConnect.OnClick = function(sender) connect_game(false) end

-- 高级区（默认折叠）
below_row(track_advanced(add_separator(500)))
below_row(track_advanced(add_label("速度", 12, 520, 48, 20, 9, "Speed")))
speedBar = createTrackBar(form)
speedBar.Left = 64
speedBar.Top = 512
speedBar.Width = 250
speedBar.Height = 30
speedBar.Min = 10
speedBar.Max = 1000
speedBar.Position = 100
below_row(track_advanced(speedBar))
speedLabel = below_row(track_advanced(add_label("1.00x", 320, 520, 52, 20, 10)))
resetBtn = below_row(track_advanced(add_button("重置", 376, 516, 78, 24, "Reset")))
btnResetHotkeys = below_row(track_advanced(add_button("清除全部热键", 462, 516, 118, 24, "Clear All Hotkeys")))

local function notes_text()
  local zh = [==[
• 仅显示当前场景货币；未连接时显示全部。
• 单次写入，支持科学计数法；诱变剂/暗物质仅可增加。
• 上限：BigDouble 约 1e1003，double 约 1.8e308。
• 修改前先「深度备份」。
• 适配版本 @GAME_VERSION@；存档：AppData\LocalLow\Computer Lunch\Cell to Singularity\savedGames.gd
• 隐藏面板：Ctrl+Alt+H
]==]
  local en = [==[
• Only the current scene's currencies are shown; all are shown while disconnected.
• Single write per click; scientific notation supported; Mutagen/Dark Matter are add-only.
• Limits: BigDouble about 1e1003, double about 1.8e308.
• Run "Deep Backup" before editing.
• Game version @GAME_VERSION@; save: AppData\LocalLow\Computer Lunch\Cell to Singularity\savedGames.gd
• Hide panel: Ctrl+Alt+H
]==]
  return (L(zh, en):gsub("@GAME_VERSION@", GAME_VERSION))
end
local notesText = notes_text()
local notesMemo = createMemo(form)
notesMemo.Left = 12
notesMemo.Top = 548
notesMemo.Width = 568
notesMemo.Height = 92
set_font(notesMemo, 9)
pcall(function() notesMemo.ReadOnly = true end)
pcall(function() notesMemo.WordWrap = true end)
pcall(function() notesMemo.ScrollBars = "ssAutoVertical" end)
pcall(function() notesMemo.Lines.setText(notesText) end)
below_row(track_advanced(notesMemo))

statusLogMemo = createMemo(form)
statusLogMemo.Left = 12
statusLogMemo.Top = 802
statusLogMemo.Width = 568
statusLogMemo.Height = 66
set_font(statusLogMemo, 9)
pcall(function() statusLogMemo.ReadOnly = true end)
pcall(function() statusLogMemo.WordWrap = true end)
pcall(function() statusLogMemo.ScrollBars = "ssAutoVertical" end)
below_row(track_advanced(statusLogMemo))

below_row(track_advanced(add_label("槽位探测", 12, 648, 66, 20, 9, "Slot Probe")))
btnProbe = below_row(track_advanced(add_button("探测一次", 82, 644, 96, 24, "Probe Now")))
btnExportProbe = below_row(track_advanced(add_button("导出日志", 184, 644, 96, 24, "Export Log")))
btnResetInputs = below_row(track_advanced(add_button("重置输入", 286, 644, 96, 24, "Reset Inputs")))
below_row(track_advanced(add_label("只读，不写入", 390, 648, 190, 20, 9, "Read-only")))
btnLang = add_button("简体中文", 530, 6, 78, 26, "English")
probeMemo = createMemo(form)
probeMemo.Left = 12
probeMemo.Top = 674
probeMemo.Width = 568
probeMemo.Height = 96
set_font(probeMemo, 9)
pcall(function() probeMemo.ReadOnly = true end)
pcall(function() probeMemo.WordWrap = true end)
pcall(function() probeMemo.ScrollBars = "ssAutoVertical" end)
pcall(function() probeMemo.Lines.setText(L("点击「探测一次」读取 8 个槽位（只读）。",
    "Click \"Probe Now\" to read the 8 slots (read-only).")) end)
below_row(track_advanced(probeMemo))

below_row(track_advanced(add_label("操作日志", 12, 780, 80, 20, 9, "Operation Log")))

captureTimer = createTimer(form, false)
captureTimer.Interval = 20
captureTimer.Enabled = false

-- ---------- 模式 / 高级区 / 置顶 ----------
local function update_mode_ui()
  local add_active = state.mode == "add"
  btnAddMode.Caption = add_active and L("● 增加", "● Add") or L("增加", "Add")
  btnSetMode.Caption = (not add_active) and L("● 设为（覆盖）", "● Set (overwrite)")
    or L("设为（覆盖）", "Set (overwrite)")
  set_color(btnAddMode, add_active and COLOR_ACTIVE or COLOR_NORMAL)
  set_color(btnSetMode, (not add_active) and COLOR_ACTIVE or COLOR_NORMAL)
  local caption = (state.mode == "set") and L("设为", "Set") or L("增加", "Add")
  for i = 1, #ITEMS do
    if actionButtons[i] then actionButtons[i].Caption = caption end
  end
  if update_row_states then update_row_states() end
end

local function set_mode(mode)
  state.mode = mode
  update_mode_ui()
  local name = (mode == "set") and L("设为", "Set") or L("增加", "Add")
  add_status(L("已切换为「" .. name .. "」。", "Switched mode to \"" .. name .. "\"."))
end

btnAddMode.OnClick = function(sender) set_mode("add") end
btnSetMode.OnClick = function(sender) set_mode("set") end

set_advanced = function(expanded, silent)
  state.advanced = expanded and true or false
  for _, ctrl in ipairs(advancedControls) do
    pcall(function() ctrl.Visible = state.advanced end)
  end
  pcall(function()
    form.Height = (state.advanced and ADV_FORM_HEIGHT or BASE_FORM_HEIGHT)
      + (state.rowExtra or 0) * rowStep
  end)
  if btnAdvanced then
    local zh = state.advanced and "▾ 高级：速度 / 槽位探测 / 说明 / 日志"
      or "▸ 高级：速度 / 槽位探测 / 说明 / 日志"
    local en = state.advanced and "▾ Advanced: Speed / Probe / Notes / Log"
      or "▸ Advanced: Speed / Probe / Notes / Log"
    btnAdvanced.Caption = L(zh, en)
  end
  if not silent then sset("advanced", state.advanced and "1" or "0") end
end

btnAdvanced.OnClick = function(sender)
  set_advanced(not state.advanced)
end

local function apply_topmost()
  pcall(function() form.FormStyle = state.topmost and "fsSystemStayOnTop" or "fsNormal" end)
  if btnTopmost then
    btnTopmost.Caption = state.topmost and L("已置顶", "On Top") or L("置顶", "Top")
    set_color(btnTopmost, state.topmost and COLOR_ACTIVE or COLOR_NORMAL)
  end
end

btnTopmost.OnClick = function(sender)
  state.topmost = not state.topmost
  sset("topmost", state.topmost and "1" or "0")
  apply_topmost()
  add_status(state.topmost and L("已置顶。", "Window pinned on top.") or L("已取消置顶。", "Window un-pinned."))
end

btnResetInputs.OnClick = function(sender)
  for i, item in ipairs(ITEMS) do
    if edits[i] then
      edits[i].Text = tostring(item.default)
      sset("val_" .. item.id, tostring(item.default))
    end
  end
  add_status(L("已重置输入。", "Inputs reset."))
end

btnResetHotkeys.OnClick = function(sender)
  if capturingIndex then stop_capture(false, true) end
  for i, item in ipairs(ITEMS) do
    if actionHotkeys[i] then
      pcall(function() actionHotkeys[i].destroy() end)
      actionHotkeys[i] = nil
    end
    hotkeyKeys[i] = {}
    sset("hk_" .. item.id, "")
    if hotkeyButtons[i] then hotkeyButtons[i].Caption = hotkey_caption({}) end
  end
  add_status(L("已清除全部热键。", "All hotkeys cleared."))
end

-- ---------- 速度 ----------
local function on_speed_change()
  local v = speedBar.Position / 100
  state.speed = v
  speedLabel.Caption = string.format("%.2fx", v)
  if state.ready and state.pid and getOpenedProcessID() == state.pid then
    local ok, err = pcall(speedhack_setSpeed, v)
    if not ok then
      add_status(L("设置速度失败：", "Failed to set speed: ") .. tostring(err))
    end
  end
end

speedBar.OnChange = function(sender) on_speed_change() end
resetBtn.OnClick = function(sender)
  speedBar.Position = 100
  on_speed_change()
end

-- ---------- 热键捕获 ----------
stop_capture = function(apply, quiet)
  if captureTimer then captureTimer.Enabled = false end
  local idx = capturingIndex
  local newkeys = captureCombo
  capturingIndex = nil
  captureArmed = false
  captureCombo = nil
  captureRejected = false
  if not idx then return end

  if hotkeyButtons[idx] then
    hotkeyButtons[idx].Caption = hotkey_caption(hotkeyKeys[idx])
  end
  if apply and newkeys then
    hotkeyKeys[idx] = newkeys
    sset("hk_" .. ITEMS[idx].id, table.concat(newkeys, ","))
    if actionHotkeys[idx] then
      local ok, err = pcall(actionHotkeys[idx].setKeys, unpack_fn(newkeys))
      if not ok then add_status(L("更新热键失败：", "Failed to update hotkey: ") .. tostring(err)) end
    else
      local ok, hk = pcall(createHotkeyEx,
        function() run_action(idx) end,
        function() end,
        unpack_fn(newkeys))
      if ok and hk then
        actionHotkeys[idx] = hk
        pcall(function() hk.DelayBetweenActivate = 200 end)
      else
        add_status(L("注册热键失败（", "Failed to register hotkey (") .. item_label(ITEMS[idx])
          .. L("）：", "): ") .. tostring(hk))
      end
    end
    if hotkeyButtons[idx] then hotkeyButtons[idx].Caption = hotkey_caption(newkeys) end
    if not quiet then
      add_status(L("【", "[") .. item_label(ITEMS[idx]) .. L("】热键：", "] Hotkey: ") .. combo_text(newkeys))
    end
  else
    if not quiet then add_status(L("已取消热键设置。", "Hotkey capture cancelled."), "info") end
  end
end

local function start_capture(i)
  if capturingIndex then stop_capture(false, true) end
  capturingIndex = i
  captureArmed = false
  captureRejected = false
  captureCombo = nil
  if hotkeyButtons[i] then hotkeyButtons[i].Caption = L("请按键…", "Press keys…") end
  if captureTimer then captureTimer.Enabled = true end
  add_status(L("【", "[") .. item_label(ITEMS[i])
    .. L("】设置热键：按下新组合，Esc 取消。", "] Set hotkey: press a new combo, Esc to cancel."))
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
            add_status(L("字母/数字需搭配 Ctrl/Alt/Shift；F1–F24 可单按。",
              "Letters/digits need Ctrl/Alt/Shift; F1–F24 work alone."))
          elseif reason == "reserved" then
            add_status(L("Ctrl+Alt+H 为保留热键。", "Ctrl+Alt+H is reserved."))
          else
            add_status(L("无效组合：需 1 个主键，可配 Ctrl/Alt/Shift。",
              "Invalid combo: needs 1 main key, optionally with Ctrl/Alt/Shift."))
          end
        else
          local conflict = keys_conflict(keys, capturingIndex)
          if conflict then
            captureRejected = true
            add_status(L("已被【" .. conflict .. "】占用。", "Already used by [" .. conflict .. "]."))
          else
            captureCombo = keys
            captureArmed = true
            if hotkeyButtons[capturingIndex] then hotkeyButtons[capturingIndex].Caption = L("松开按键…", "Release keys…") end
            add_status(L("已记录 " .. combo_text(keys) .. "，请松开按键。",
              "Captured " .. combo_text(keys) .. "; release the keys."))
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

-- ---------- 按场景过滤可用货币（隐藏不可用行，窗体高度随行数变化） ----------
local SCENE_NAMES = {
  main = "主模拟", beyond = "超越", dino = "中生代山谷",
  event = "探索活动场景", other = "其他场景", unknown = "未连接",
}
local SCENE_NAMES_EN = {
  main = "Main Simulation", beyond = "Beyond", dino = "Mesozoic Valley",
  event = "Exploration Event", other = "Other Scene", unknown = "Not connected",
}
local function scene_label(kind)
  return L(SCENE_NAMES[kind] or "其他场景", SCENE_NAMES_EN[kind] or "Other Scene")
end
local COMMON_IDS = { logits = true, darwinium = true }
local SCENE_VISIBLE_IDS = {
  main   = { entropy = true, ideas = true, metabits = true, knowledge = true },
  dino   = { mutagen = true, fossils = true },
  beyond = { entropy = true, dark = true }, -- 星尘复用「熵/星尘」行
  event  = { event1 = true, event2 = true, event3 = true, event4 = true },
}
local ROW_HINTS = {
  entropy = "仅主模拟 / 超越可用",
  ideas = "仅主模拟可用",
  metabits = "仅主模拟可用",
  knowledge = "仅主模拟可用",
  mutagen = "仅中生代山谷可用",
  fossils = "仅中生代山谷可用",
  dark = "仅超越可用",
  event1 = "仅探索活动场景可用",
  event2 = "仅探索活动场景可用",
  event3 = "仅探索活动场景可用",
  event4 = "仅探索活动场景可用",
}
local ROW_HINTS_EN = {
  entropy = "Main / Beyond only",
  ideas = "Main only",
  metabits = "Main only",
  knowledge = "Main only",
  mutagen = "Mesozoic Valley only",
  fossils = "Mesozoic Valley only",
  dark = "Beyond only",
  event1 = "Exploration Event only",
  event2 = "Exploration Event only",
  event3 = "Exploration Event only",
  event4 = "Exploration Event only",
}
local function row_hint_text(item_id)
  return L(ROW_HINTS[item_id] or "当前场景不可用", ROW_HINTS_EN[item_id] or "Unavailable in this scene")
end
local lastLayoutScene = nil

-- ---------- 探索活动货币配置（LTEData.currencyCount / 图标名） ----------
local function read_mono_string_ptr(ptr)
  if type(ptr) ~= "number" or ptr < 0x10000 then return nil end
  local ok, n = pcall(readInteger, ptr + 16)
  if not ok or type(n) ~= "number" or n < 0 or n > 128 then return nil end
  if n == 0 then return "" end
  local ok2, s = pcall(readString, ptr + 20, n * 2, true)
  if ok2 and type(s) == "string" then return (s:gsub("%z+$", "")) end
  return nil
end

local function read_mono_string_at(addr)
  local ok, ptr = pcall(readPointer, addr)
  if not ok then return nil end
  return read_mono_string_ptr(ptr)
end

local function event_label_for(index, icon, key)
  local n = index + 1
  local circles = { "①", "②", "③", "④" }
  local base_zh = circles[n] and ("探索活动货币" .. circles[n]) or ("探索活动货币" .. n)
  local base_en = "Event Currency " .. n
  local detail = (icon and icon ~= "" and icon) or (key and key ~= "" and key) or nil
  if detail then
    return L(base_zh .. "（" .. detail .. "）", base_en .. " (" .. detail .. ")")
  end
  return L(base_zh, base_en)
end

-- 读取当前活动配置（带 3 秒节流）；失败/链路缺失时回退默认 2 种。
local function refresh_event_config(force)
  local now = os.time()
  local cur = state.eventInfo
  if not force and cur and (now - (cur.ts or 0)) < 3 then return cur end
  local result = { count = 2, name = "", labels = {}, keys = {}, source = "default", ts = now }
  local sym = state.symbols
  local cfg = sym and sym.event_cfg
  if state.ready and cfg then
    local ok = pcall(function()
      local inst = readPointer(cfg.lte_instance_addr)
      local ltd = 0
      if type(inst) == "number" and inst ~= 0 then
        ltd = readPointer(inst + cfg.loaded_data_off)
      end
      if type(ltd) ~= "number" or ltd == 0 then return end
      local raw = readInteger(ltd + cfg.currency_count_off)
      local count = (type(raw) == "number" and raw >= 1 and raw <= 4) and raw or 2
      local name = ""
      if cfg.lte_name_off then name = read_mono_string_at(ltd + cfg.lte_name_off) or "" end
      result.count = count
      result.name = name
      result.source = "LTEData"
      for i = 1, count do
        local icon = ""
        local coff = cfg.currency_offsets[i]
        if coff and cfg.sprite_get_name and cfg.sprite_get_name ~= 0 then
          local sprite = readPointer(ltd + coff)
          if type(sprite) == "number" and sprite ~= 0 then
            local rok, sptr = pcall(mono_invoke_method, 0, cfg.sprite_get_name, sprite, {})
            if rok and type(sptr) == "number" and sptr ~= 0 then
              icon = read_mono_string_ptr(sptr) or ""
            end
          end
        end
        local key = ""
        local koff = cfg.key_offsets[i]
        if koff then key = read_mono_string_at(ltd + koff) or "" end
        local iid = "event" .. i
        result.labels[iid] = event_label_for(i - 1, icon, key)
        result.keys[iid] = key
      end
    end)
    if not ok then
      result = { count = 2, name = "", labels = {}, keys = {}, source = "default", ts = now }
    end
  end
  for i = 1, result.count do
    local iid = "event" .. i
    if not result.labels[iid] then
      result.labels[iid] = L("探索活动货币" .. (i <= 4 and ({ "①", "②", "③", "④" })[i] or i),
                             "Event Currency " .. i)
    end
  end
  state.eventInfo = result
  eventLabels = result.labels
  return result
end

_G.CellToSingularityTrainerRefreshEvent = function(force)
  local info = refresh_event_config(force)
  if form then
    local ok, kind = pcall(scene_kind)
    if ok then pcall(apply_scene_layout, kind) end
  end
  return info
end

local function row_is_available(item, kind)
  if kind == "unknown" then return true end
  if COMMON_IDS[item.id] then return true end
  return (SCENE_VISIBLE_IDS[kind] and SCENE_VISIBLE_IDS[kind][item.id]) and true or false
end

-- 只显示当前场景可用货币（未连接 / 其他场景显示全部基础行与当前活动行）。
local function scene_row_visible(item, kind)
  if not row_shown_by_config(item) then return false end
  if kind == nil or kind == "unknown" or kind == "other" then return true end
  if COMMON_IDS[item.id] then return true end
  return (SCENE_VISIBLE_IDS[kind] and SCENE_VISIBLE_IDS[kind][item.id]) and true or false
end

-- 可见行从 rowStart 起连续排列，状态条 / 底部按钮 / 高级区控件跟随行数整体平移。
local function relayout_rows(kind)
  local key = tostring(kind) .. ":" .. tostring(active_event_count())
  if state.layoutKey == key and state.rowShown then return end
  state.layoutKey = key
  local shown = {}
  local pos = 0
  for i, item in ipairs(ITEMS) do
    local vis = scene_row_visible(item, kind)
    shown[i] = vis
    if vis then
      local y = rowStart + pos * rowStep
      pos = pos + 1
      if rowLabels[i] then pcall(function() rowLabels[i].Top = y end) end
      if valueLabels[i] then pcall(function() valueLabels[i].Top = y end) end
      if edits[i] then pcall(function() edits[i].Top = y end) end
      if actionButtons[i] then pcall(function() actionButtons[i].Top = y end) end
      if hotkeyButtons[i] then pcall(function() hotkeyButtons[i].Top = y end) end
      if rowHints[i] then pcall(function() rowHints[i].Top = y end) end
    end
  end
  state.rowShown = shown
  local extra = pos - 11 -- 基准布局为 11 行（9 基础行 + 2 活动行）
  state.rowExtra = extra
  local dy = extra * rowStep
  for _, rec in ipairs(belowRowControls) do
    pcall(function() rec.ctrl.Top = rec.baseTop + dy end)
  end
  if form then
    pcall(function()
      form.Height = (state.advanced and ADV_FORM_HEIGHT or BASE_FORM_HEIGHT) + dy
    end)
  end
end

update_row_states = function()
  local avail = state.rowAvailable or {}
  for i, item in ipairs(ITEMS) do
    local shown = (state.rowShown and state.rowShown[i]) and true
      or ((not state.rowShown) and row_shown_by_config(item)) or false
    local ok_row = shown and avail[i] ~= false
    local ed, btn, hb, hint = edits[i], actionButtons[i], hotkeyButtons[i], rowHints[i]
    if rowLabels[i] then pcall(function() rowLabels[i].Visible = shown end) end
    if valueLabels[i] then pcall(function() valueLabels[i].Visible = shown end) end
    if ok_row then
      if ed then pcall(function() ed.Visible = true; ed.Enabled = true end) end
      if btn then
        local set_blocked = (state.mode == "set") and (item.kind == "mutagen" or item.kind == "dark")
        pcall(function()
          btn.Visible = true
          btn.Caption = set_blocked and L("仅增加", "Add only")
            or ((state.mode == "set") and L("设为", "Set") or L("增加", "Add"))
          btn.Enabled = state.ready and not set_blocked
        end)
      end
      if hb then pcall(function() hb.Visible = true; hb.Enabled = true end) end
      if hint then pcall(function() hint.Visible = false end) end
      set_color(rowLabels[i], COLOR_NORMAL)
    elseif shown then
      if ed then pcall(function() ed.Visible = false; ed.Enabled = false end) end
      if btn then pcall(function() btn.Visible = false; btn.Enabled = false end) end
      if hb then pcall(function() hb.Visible = false; hb.Enabled = false end) end
      if hint then
        pcall(function()
          hint.Visible = true
          hint.Caption = row_hint_text(item.id)
        end)
      end
      set_color(rowLabels[i], COLOR_MUTED)
      set_color(valueLabels[i], COLOR_MUTED)
    else
      if ed then pcall(function() ed.Visible = false; ed.Enabled = false end) end
      if btn then pcall(function() btn.Visible = false; btn.Enabled = false end) end
      if hb then pcall(function() hb.Visible = false; hb.Enabled = false end) end
      if hint then pcall(function() hint.Visible = false end) end
    end
  end
  if btnSave then pcall(function() btnSave.Enabled = state.ready end) end
  if btnBackup then pcall(function() btnBackup.Enabled = state.ready end) end
end

apply_scene_layout = function(kind)
  if not form then return end
  local avail = {}
  for i, item in ipairs(ITEMS) do
    avail[i] = row_is_available(item, kind)
    if rowLabels[i] then
      if item.id == "entropy" and kind == "main" then
        rowLabels[i].Caption = L("熵", "Entropy")
      elseif item.id == "entropy" and kind == "beyond" then
        rowLabels[i].Caption = L("星尘", "Stardust")
      else
        rowLabels[i].Caption = item_label(item)
      end
    end
  end
  state.rowAvailable = avail
  relayout_rows(kind)
  if capturingIndex and (avail[capturingIndex] == false
      or (state.rowShown and not state.rowShown[capturingIndex])) then
    stop_capture(false, true)
  end
  update_row_states()
  pcall(function()
    form.Height = (state.advanced and ADV_FORM_HEIGHT or BASE_FORM_HEIGHT)
      + (state.rowExtra or 0) * rowStep
  end)

  if lastLayoutScene ~= kind then
    if lastLayoutScene ~= nil and kind ~= "unknown" then
      add_status(L("场景：", "Scene: ") .. scene_label(kind), "info")
    end
    lastLayoutScene = kind
  end
end

-- ---------- 语言切换：按语言调整列宽并刷新全部文案 ----------
local function apply_lang_layout()
  local en = (LANG == "en")
  local label_w = en and 112 or 64
  local value_x = 12 + label_w + 4
  local value_w = en and 74 or 76
  local edit_x = value_x + value_w + 4
  local edit_w = en and 124 or 158
  local btn_x = edit_x + edit_w + 4
  local btn_w = en and 62 or 72
  local hk_x = btn_x + btn_w + 4
  local hk_w = 580 - hk_x
  if headerLabels then
    local xs = { 12, value_x, edit_x, btn_x, hk_x }
    local ws = { label_w, value_w, edit_w, btn_w, hk_w }
    for k = 1, 5 do
      if headerLabels[k] then
        pcall(function() headerLabels[k].Left = xs[k]; headerLabels[k].Width = ws[k] end)
      end
    end
  end
  for i = 1, #ITEMS do
    pcall(function() rowLabels[i].Left = 12; rowLabels[i].Width = label_w end)
    pcall(function() valueLabels[i].Left = value_x; valueLabels[i].Width = value_w end)
    pcall(function() edits[i].Left = edit_x; edits[i].Width = edit_w end)
    pcall(function() actionButtons[i].Left = btn_x; actionButtons[i].Width = btn_w end)
    pcall(function() hotkeyButtons[i].Left = hk_x; hotkeyButtons[i].Width = hk_w end)
    pcall(function() rowHints[i].Left = edit_x; rowHints[i].Width = hk_x + hk_w - edit_x end)
  end
end

local function retranslate()
  for _, t in ipairs(translatable) do
    pcall(function() t.ctrl.Caption = L(t.zh, t.en) end)
  end
  pcall(function() form.Caption = L(TITLE, "Cell to Singularity Trainer") end)
  apply_lang_layout()
  update_mode_ui()
  set_advanced(state.advanced, true)
  apply_topmost()
  set_connection(state.ready and state.pid ~= 0, state.pid)
  pcall(function() refresh_event_config(true) end)
  pcall(function() apply_scene_layout(lastLayoutScene or "unknown") end)
  pcall(function() notesMemo.Lines.setText(notes_text()) end)
  if #probeHistory == 0 then
    pcall(function()
      probeMemo.Lines.setText(L("点击「探测一次」读取 8 个槽位（只读）。",
                                "Click \"Probe Now\" to read the 8 slots (read-only)."))
    end)
  end
end

local function toggle_language()
  LANG = (LANG == "en") and "zh" or "en"
  sset("lang", LANG)
  retranslate()
  add_status(L("界面语言：简体中文", "UI language: English"))
end
btnLang.OnClick = function(sender) toggle_language() end

for i = 1, #ITEMS do
  local idx = i
  local hb = hotkeyButtons[idx]
  hb.OnClick = function(sender) start_capture(idx) end
  if #hotkeyKeys[idx] > 0 then
    local ok, hk = pcall(createHotkeyEx,
      function() run_action(idx) end,
      function() end,
      unpack_fn(hotkeyKeys[idx]))
    if ok and hk then
      actionHotkeys[idx] = hk
      pcall(function() hk.DelayBetweenActivate = 200 end)
    else
      add_status(L("注册热键失败（", "Failed to register hotkey (") .. item_label(ITEMS[idx])
        .. L("）：", "): ") .. tostring(hk))
    end
  end
end

-- ---------- 存档安全 ----------
btnSave.OnClick = function(sender)
  local ok, msg = pcall(function()
    ensure_ready()
    local m = state.symbols.methods.save_file
    if not m then error(L("缺少 WriteSaveFile。", "Missing WriteSaveFile.")) end
    local r = invoke_static(m, {})
    if r == false or r == 0 then error(L("WriteSaveFile 返回失败。", "WriteSaveFile returned failure.")) end
  end)
  if ok then
    add_status(L("已保存。", "Saved."))
  else
    add_status(L("保存失败：", "Save failed: ") .. tostring(msg))
  end
end

btnBackup.OnClick = function(sender)
  local ok, msg = pcall(function()
    ensure_ready()
    local m = state.symbols.methods.deep_backup
    if not m then error(L("缺少 SaveDeepBackup。", "Missing SaveDeepBackup.")) end
    invoke_static(m, {})
  end)
  if ok then
    add_status(L("已深度备份。", "Deep backup done."))
  else
    add_status(L("深度备份失败：", "Deep backup failed: ") .. tostring(msg))
  end
end

-- ---------- 行内实时数值与顶栏状态 ----------
local function current_scene_text()
  return scene_label(scene_kind())
end

local function set_row_values(vals)
  for i, txt in ipairs(vals) do
    if valueLabels[i] then
      pcall(function() valueLabels[i].Caption = txt end)
    end
  end
end

local function clear_row_values()
  for i = 1, #ITEMS do
    if valueLabels[i] then
      pcall(function() valueLabels[i].Caption = "—" end)
    end
  end
end

local function refresh_monitor()
  if not form then return end
  if not state.ready or not state.symbols then
    clear_row_values()
    pcall(function() connDot.Font.Color = COLOR_DOT_OFF end)
    pcall(function() connText.Caption = L("未连接", "Not connected") end)
    pcall(function() sceneText.Caption = "" end)
    return
  end
  local ok = pcall(function()
    ensure_ready()
    local sym = state.symbols
    local kind = scene_kind()
    refresh_event_config(false)
    apply_scene_layout(kind)
    local off = sym.off
    local logits = read_static_double(sym.methods.get_logits)
    local darwinium = read_static_double(sym.methods.get_darwinium)
    local b = get_bank_address()
    local a_big = format_big(readDouble(b + off.a_m), read_int64(b + off.a_e))
    local b_big = format_big(readDouble(b + off.b_m), read_int64(b + off.b_e))
    local d_txt = format_number(readDouble(b + off.d))
    local e_txt = format_number(readDouble(b + off.e))
    local f_txt = format_number(readDouble(b + off.f))
    local g_txt = format_number(readDouble(b + off.g))
    local vals = {
      format_number(logits),
      format_number(darwinium),
      (kind == "main" or kind == "beyond") and a_big or "—",
      kind == "main" and b_big or "—",
      kind == "main" and d_txt or "—",
      kind == "dino" and e_txt or "—",
      kind == "beyond" and e_txt or "—",
      kind == "main" and g_txt or "—",
      kind == "dino" and f_txt or "—",
      kind == "event" and a_big or "—",
      kind == "event" and b_big or "—",
      kind == "event" and e_txt or "—",
      kind == "event" and f_txt or "—",
    }
    set_row_values(vals)
    pcall(function() connDot.Font.Color = COLOR_DOT_OK end)
    pcall(function() connText.Caption = L("已连接 · PID ", "Connected · PID ") .. tostring(state.pid) end)
    pcall(function() sceneText.Caption = scene_label(kind) end)
  end)
  if not ok then
    pcall(function()
      connDot.Font.Color = 0xB06000
      connText.Caption = L("读取失败，重试中…", "Read failed, retrying…")
    end)
  end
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
    local a_label, b_label, e_label, f_label, g_label = "—", "—", "—", "—", "—"
    if kind == "event" then
      local labels = (state.eventInfo and state.eventInfo.labels) or {}
      a_label = labels.event1 or L("活动货币①", "Event Currency 1")
      b_label = labels.event2 or L("活动货币②", "Event Currency 2")
      if active_event_count() >= 3 then
        e_label = labels.event3 or L("活动货币③", "Event Currency 3")
      else
        e_label = L("活动未启用", "Not active")
      end
      if active_event_count() >= 4 then
        f_label = labels.event4 or L("活动货币④", "Event Currency 4")
      else
        f_label = L("活动未启用", "Not active")
      end
    elseif kind == "dino" then
      e_label, f_label = L("诱变剂", "Mutagen"), L("化石", "Fossils")
    elseif kind == "beyond" then
      a_label = L("星尘", "Stardust")
      b_label = L("超越能量", "Beyond Energy")
      e_label = L("暗物质", "Dark Matter")
    elseif kind == "main" then
      a_label, b_label, g_label = L("熵", "Entropy"), L("想法", "Ideas"), L("知识", "Knowledge")
    end
    local slots = {
      { "0", "backingA", big_str(off.a_m, off.a_e), a_label },
      { "1", "backingB", big_str(off.b_m, off.b_e), b_label },
      { "2", "c",        dbl_str(off.c), L("达尔文元素", "Darwinium") },
      { "3", "d",        dbl_str(off.d), L("元比特", "Metabits") },
      { "4", "e",        dbl_str(off.e), e_label },
      { "5", "f",        dbl_str(off.f), f_label },
      { "6", "g",        dbl_str(off.g), g_label },
      { "7", "h",        dbl_str(off.h), "—" },
    }
    local ok_ts, ts = pcall(os.date, "%Y-%m-%d %H:%M:%S")
    if not ok_ts then ts = "" end
    local lines = { L("[" .. tostring(ts) .. "] 场景：" .. scene .. "  ｜  只读探测（未写入内存）",
                       "[" .. tostring(ts) .. "] Scene: " .. scene .. "  |  Read-only probe (no memory writes)") }
    lines[#lines + 1] = L("Logits：" .. format_number(read_static_double(sym.methods.get_logits)) ..
                          "  ｜  达尔文元素：" .. format_number(read_static_double(sym.methods.get_darwinium)),
                          "Logits: " .. format_number(read_static_double(sym.methods.get_logits)) ..
                          "  |  Darwinium: " .. format_number(read_static_double(sym.methods.get_darwinium)))
    local kn = read_item_double("stat_science")
    lines[#lines + 1] = L("累计诱变剂：", "Total mutagen: ")
      .. (kn and format_number(kn) or L("读取失败", "Read failed"))
    for _, s in ipairs(slots) do
      lines[#lines + 1] = L(string.format("槽位%s %-9s = %-16s  %s", s[1], s[2], s[3], s[4]),
                            string.format("Slot %s %-9s = %-16s  %s", s[1], s[2], s[3], s[4]))
    end
    return table.concat(lines, "\r\n")
  end)
  if not ok then
    result = L("探测失败：", "Probe failed: ") .. tostring(result)
  end
  probeHistory[#probeHistory + 1] = result
  while #probeHistory > 30 do table.remove(probeHistory, 1) end
  if probeMemo then
    pcall(function() probeMemo.Lines.setText(result) end)
  end
  if ok then
    add_status(L("探测完成。", "Probe complete."))
  else
    add_status(L("探测失败：", "Probe failed: ") .. tostring(result))
  end
end

local function export_probe_log()
  if #probeHistory == 0 then
    add_status(L("尚无记录。", "No records yet."))
    return
  end
  local f, err = io.open(PROBE_LOG_PATH, "a")
  if not f then
    add_status(L("导出失败：", "Export failed: ") .. tostring(err))
    return
  end
  local ok, werr = pcall(function()
    f:write(L("\r\n===== Cry 槽位探测记录 =====\r\n", "\r\n===== Cry Slot Probe Log =====\r\n"))
    for _, rec in ipairs(probeHistory) do
      f:write(rec .. "\r\n")
    end
  end)
  f:close()
  if ok then
    add_status(L("已导出 " .. #probeHistory .. " 条到 probe_log.txt",
      "Exported " .. #probeHistory .. " record(s) to probe_log.txt"))
  else
    add_status(L("导出失败：", "Export failed: ") .. tostring(werr))
  end
end

btnProbe.OnClick = function(sender) run_probe() end
btnExportProbe.OnClick = function(sender) export_probe_log() end

-- ---------- 面板显示/隐藏 ----------
local function save_window_state()
  pcall(function()
    sset("win_left", math.floor(form.Left))
    sset("win_top", math.floor(form.Top))
  end)
end

local function hide_panel()
  if capturingIndex then stop_capture(false, true) end
  save_window_state()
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
  save_window_state()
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

state.topmost = (tostring(sget("topmost", "0")) == "1")
apply_topmost()
update_mode_ui()
set_advanced(tostring(sget("advanced", "0")) == "1", true)
do
  local wl = tonumber(sget("win_left", ""))
  local wt = tonumber(sget("win_top", ""))
  if wl and wt then
    pcall(function()
      form.Left = math.floor(wl)
      form.Top = math.floor(wt)
      form.Position = "poDesigned"
    end)
  end
end
retranslate()
form.show()
add_status(L("正在连接游戏…", "Connecting to the game…"))
check_game_version()
createTimer(500, function()
  connect_game(false)
end)
