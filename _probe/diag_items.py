"""Timeout-guarded READ-ONLY enumeration of ItemInfo._items dictionary keys.

The hardened mono_bridge.dll rejects bad READ addresses (returns ERR instead of
crashing the host), so probing candidate pointers is safe. We never WRITE or INVOKE
any purchase method here.
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "standalone"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import diag_bulk as d
from bridge_client import k32, GENERIC_READ, GENERIC_WRITE, OPEN_EXISTING
from ctypes import wintypes
from trainer_core import TrainerCore

b = d.GuardedBridge(21804, "unused")
b.pipe = b._open_pipe(5.0)
assert b.pipe, "no pipe"
core = TrainerCore(b)
core.resolve_symbols()
m = core.symbols["methods"]
calc = core._calc_instance()

def rd(addr, size):
    return b.read(addr, size)

def rd64(addr):
    return struct.unpack("<Q", rd(addr, 8))[0]

def rd32(addr):
    return struct.unpack("<i", rd(addr, 4))[0]

def mono_str(ptr):
    """This game's Mono string: length at +16, utf-16 chars at +20."""
    if not ptr or ptr < 0x10000:
        return None
    try:
        n = rd32(ptr + 16)
        if not (0 < n < 200):
            return None
        raw = rd(ptr + 20, n * 2)
        return raw.decode("utf-16-le", errors="replace")
    except Exception:
        return None

# _items static field
ic = b.find_class("ItemInfo")
stat = [f for f in b.enum_fields(ic, static=True, inherited=True) if f["name"] == "_items"]
print("_items fields:", stat, flush=True)
if not stat:
    k32.CloseHandle(b.pipe); sys.exit(0)
items_addr = stat[0]["static_addr"]
dict_ptr = rd64(items_addr)
print("dictionary ptr", hex(dict_ptr), flush=True)

dict_cls = stat[0]["type_class"]
dflds = b.enum_fields(dict_cls, static=False, inherited=False)
print("dict fields:", [(f["name"], hex(f["offset"])) for f in dflds], flush=True)
fo = {f["name"]: f["offset"] for f in dflds}

count = rd32(dict_ptr + fo["count"])
entries = rd64(dict_ptr + fo["entries"])
print("count", count, "entries", hex(entries), flush=True)
# Entry size: hashCode(4)+next(4)+key(8)+value(8) = 24 on x64
ENTRY = 24
DATA = 16  # Mono array data offset on x64
keys = []
for i in range(min(count, 20000)):
    base = entries + DATA + i * ENTRY
    try:
        kptr = rd64(base + 8)
    except Exception:
        continue
    s = mono_str(kptr)
    if s and s.isascii() and s[0].islower():
        keys.append(s)
print("keys found", len(keys), flush=True)
print("sample", keys[:30], flush=True)

# Now check afford + display-ish info for node-like keys
m_find = m["item_find"]
m_afford = m["can_afford"]
affordable = []
for sid in keys:
    if not sid.startswith("a_"):
        continue
    try:
        code, obj = b.invoke(m_find, 0, [("S", sid)])
        if code != "P" or not obj:
            continue
        rc, ok = b.invoke(m_afford, calc, [("P", obj), ("I", 1)])
        if rc == "B" and ok:
            affordable.append(sid)
    except Exception:
        continue
print("a_ affordable from FULL dict:", len(affordable), flush=True)
print("sample", affordable[:30], flush=True)
k32.CloseHandle(b.pipe)
