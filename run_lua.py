import ctypes
import os
import pathlib
import sys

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
path = sys.argv[1]

lib = ctypes.WinDLL(DLL)
lib.luaL_newstate.restype = ctypes.c_void_p
lib.lua_close.argtypes = [ctypes.c_void_p]
lib.luaL_openlibs.argtypes = [ctypes.c_void_p]
lib.luaL_loadfilex.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p]
lib.luaL_loadfilex.restype = ctypes.c_int
lib.lua_pcallk.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p]
lib.lua_pcallk.restype = ctypes.c_int
lib.lua_tolstring.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.POINTER(ctypes.c_size_t)]
lib.lua_tolstring.restype = ctypes.c_char_p

L = lib.luaL_newstate()
lib.luaL_openlibs(L)
rc = lib.luaL_loadfilex(L, path.encode("utf-8"), None)
if rc != 0:
    n = ctypes.c_size_t()
    msg = lib.lua_tolstring(L, -1, ctypes.byref(n))
    print("LOAD ERROR: " + (msg or b"").decode("utf-8", "replace"), file=sys.stderr)
    sys.exit(1)
rc = lib.lua_pcallk(L, 0, -1, 0, None, None)
if rc != 0:
    n = ctypes.c_size_t()
    msg = lib.lua_tolstring(L, -1, ctypes.byref(n))
    print("RUNTIME ERROR: " + (msg or b"").decode("utf-8", "replace"), file=sys.stderr)
    lib.lua_close(L)
    sys.exit(1)
lib.lua_close(L)
