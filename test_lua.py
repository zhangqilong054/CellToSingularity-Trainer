import ctypes
import os
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent


def find_lua_dll():
    env = os.environ.get("CE_LUA_DLL")
    if env:
        return env
    roots = [ROOT, *ROOT.parents]
    for var in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA", "USERPROFILE"):
        if os.environ.get(var):
            roots.append(pathlib.Path(os.environ[var]))
    for root in roots:
        for pattern in ("lua53-64.dll", "Cheat Engine*/lua53-64.dll",
                        "Tools/Security/Cheat Engine*/lua53-64.dll"):
            hits = sorted(root.glob(pattern))
            if hits:
                return str(hits[-1])
    raise SystemExit("找不到 lua53-64.dll，请设置 CE_LUA_DLL=<Cheat Engine 目录>\\lua53-64.dll")


DLL = find_lua_dll()
TRAINER = str(ROOT / "trainer.lua")

lib = ctypes.WinDLL(DLL)
lib.luaL_newstate.restype = ctypes.c_void_p
lib.lua_close.argtypes = [ctypes.c_void_p]
lib.luaL_openlibs.argtypes = [ctypes.c_void_p]
lib.luaL_loadstring.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
lib.luaL_loadstring.restype = ctypes.c_int
lib.lua_pcallk.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p]
lib.lua_pcallk.restype = ctypes.c_int
lib.lua_tolstring.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.POINTER(ctypes.c_size_t)]
lib.lua_tolstring.restype = ctypes.c_char_p

path = TRAINER.replace("\\", "/")
script = f"""
CSTS_TRAINER_TEST = true
local f, err = loadfile([[{path}]])
if not f then
  io.stderr:write("SYNTAX ERROR: " .. tostring(err) .. "\\n")
  os.exit(1)
end
local ok, runerr = pcall(f)
if not ok then
  io.stderr:write("LOAD ERROR: " .. tostring(runerr) .. "\\n")
  os.exit(1)
end
local T = CSTS_TRAINER_EXPORT
local function approx(a, b, eps)
  eps = eps or 1e-12
  return math.abs(a - b) <= eps * math.max(1, math.abs(a), math.abs(b))
end

local parse_cases = {{
  {{"1000", 1, 3, 1000}},
  {{"1e6", 1, 6, 1e6}},
  {{"2.5e15", 2.5, 15, 2.5e15}},
  {{"0.001", 1, -3, 0.001}},
  {{".5", 5, -1, 0.5}},
  {{"1.", 1, 0, 1}},
  {{"123.45", 1.2345, 2, 123.45}},
  {{"0.00012", 1.2, -4, 0.00012}},
  {{"1.0e6", 1, 6, 1e6}},
  {{"+1e6", 1, 6, 1e6}},
}}
for _, c in ipairs(parse_cases) do
  local v, perr = T.parse_amount(c[1])
  if not v then
    io.stderr:write("FAIL parse " .. c[1] .. ": " .. tostring(perr) .. "\\n")
    os.exit(1)
  end
  if not approx(v.m, c[2]) or v.E ~= c[3] or not approx(v.d, c[4]) then
    io.stderr:write(string.format("FAIL parse %s: got m=%s E=%s d=%s\\n", c[1], tostring(v.m), tostring(v.E), tostring(v.d)))
    os.exit(1)
  end
end

for _, bad in ipairs({{"", "-1", "0", "0e5", "abc", "1e", "1.2.3", "1e+", "1+2", "1e999999"}}) do
  local v, perr = T.parse_amount(bad)
  if v then
    io.stderr:write("FAIL expected reject: [" .. bad .. "]\\n")
    os.exit(1)
  end
end

local vinf, ierr = T.parse_amount("1e400")
if not vinf then
  io.stderr:write("FAIL 1e400 should parse for BigDouble: " .. tostring(ierr) .. "\\n")
  os.exit(1)
end
if vinf.d ~= math.huge and vinf.d ~= nil then
  io.stderr:write("FAIL 1e400 double should be inf/nil, got " .. tostring(vinf.d) .. "\\n")
  os.exit(1)
end

local m1, e1 = T.big_add(1, 100, 2, 100)
if not approx(m1, 3) or e1 ~= 100 then
  io.stderr:write("FAIL big_add simple\\n")
  os.exit(1)
end
local m2, e2 = T.big_add(9.5, 100, 6, 99)
if not approx(m2, 1.01) or e2 ~= 101 then
  io.stderr:write(string.format("FAIL big_add normalize: %s %s\\n", tostring(m2), tostring(e2)))
  os.exit(1)
end
local m3, e3 = T.big_add(1.23, 100, 4.5, 88)
if not approx(m3, 1.23) or e3 ~= 100 then
  io.stderr:write("FAIL big_add ignore small\\n")
  os.exit(1)
end
local function check_fmt(actual, expected, label)
  if actual ~= expected then
    io.stderr:write(string.format("FAIL %s: got [%s] expected [%s]\\n", label, tostring(actual), tostring(expected)))
    os.exit(1)
  end
end
check_fmt(T.format_number(0), "0", "format_number 0")
check_fmt(T.format_number(1234.5), "1234.5", "format_number 1234.5")
check_fmt(T.format_number(1001000), "1.001e+06", "format_number 1e6")
check_fmt(T.format_number(0 / 0), "异常", "format_number NaN")
check_fmt(T.format_number(math.huge), "异常", "format_number inf")
check_fmt(T.format_number(nil), "—", "format_number nil")
check_fmt(T.format_big(1.0001, 6), "1.0001e6", "format_big 1.0001e6")
check_fmt(T.format_big(2.5, 7), "2.5e7", "format_big 2.5e7")
check_fmt(T.format_big(0, 0), "0", "format_big 0")
check_fmt(T.format_big(0 / 0, 3), "异常", "format_big NaN")
check_fmt(T.format_big(nil, 3), "—", "format_big nil")

-- 存档版本解析
check_fmt(T.GAME_VERSION, "52_46", "GAME_VERSION")
local vpath = (os.getenv("TEMP") or ".") .. "/csts_test_version.gd"
local function write_bytes(s)
  local f = assert(io.open(vpath, "wb"))
  f:write(s)
  f:close()
end
write_bytes(string.char(1, 11) .. "saveVersion" .. string.char(6, 21, 7, 0, 0, 5) .. "52_46" .. string.char(1) .. "rest")
check_fmt(T.read_save_version(vpath), "52_46", "read_save_version match")
write_bytes(string.char(11) .. "saveVersion" .. string.char(6, 21, 7, 0, 0, 4) .. "53_1" .. string.char(1))
check_fmt(T.read_save_version(vpath), "53_1", "read_save_version other")
write_bytes("no version marker here")
if T.read_save_version(vpath) ~= nil then
  io.stderr:write("FAIL read_save_version should be nil without marker\\n")
  os.exit(1)
end
if T.read_save_version(vpath .. ".missing") ~= nil then
  io.stderr:write("FAIL read_save_version should be nil for missing file\\n")
  os.exit(1)
end
os.remove(vpath)

print("ALL_TESTS_PASSED")
"""

L = lib.luaL_newstate()
if not L:
    raise SystemExit("luaL_newstate failed")
lib.luaL_openlibs(L)
rc = lib.luaL_loadstring(L, script.encode("utf-8"))
if rc != 0:
    n = ctypes.c_size_t()
    msg = lib.lua_tolstring(L, -1, ctypes.byref(n))
    raise SystemExit("Lua loadstring error: " + (msg or b"").decode("utf-8", "replace"))
rc = lib.lua_pcallk(L, 0, -1, 0, None, None)
if rc != 0:
    n = ctypes.c_size_t()
    msg = lib.lua_tolstring(L, -1, ctypes.byref(n))
    raise SystemExit("Lua runtime error: " + (msg or b"").decode("utf-8", "replace"))
lib.lua_close(L)
