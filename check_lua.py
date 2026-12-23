import ctypes
import sys

DLL = r"E:\Tools\Security\Cheat Engine\lua53-64.dll"
path = sys.argv[1] if len(sys.argv) > 1 else r"E:\MOD\CellToSingularity-Trainer\trainer.lua"

lib = ctypes.WinDLL(DLL)
lib.luaL_newstate.restype = ctypes.c_void_p
lib.lua_close.argtypes = [ctypes.c_void_p]
lib.luaL_openlibs.argtypes = [ctypes.c_void_p]
lib.luaL_loadfilex.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p]
lib.luaL_loadfilex.restype = ctypes.c_int
lib.lua_tolstring.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.POINTER(ctypes.c_size_t)]
lib.lua_tolstring.restype = ctypes.c_char_p

L = lib.luaL_newstate()
lib.luaL_openlibs(L)
rc = lib.luaL_loadfilex(L, path.encode("utf-8"), None)
if rc != 0:
    n = ctypes.c_size_t()
    msg = lib.lua_tolstring(L, -1, ctypes.byref(n))
    print("SYNTAX ERROR: " + (msg or b"").decode("utf-8", "replace"), file=sys.stderr)
    sys.exit(1)
print("SYNTAX OK: " + path)
lib.lua_close(L)
