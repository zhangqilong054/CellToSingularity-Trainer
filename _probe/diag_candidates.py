"""Read-only: verify category=6 + CanPlayerAffordItem nodes match unbought research nodes."""
from __future__ import annotations

import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "standalone"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import diag_bulk as d
from bridge_client import k32, GENERIC_READ, GENERIC_WRITE, OPEN_EXISTING
from ctypes import wintypes
from trainer_core import TrainerCore, save_item_ids

b = d.GuardedBridge(21804, "unused")
b.pipe = k32.CreateFileW(d.PIPE, GENERIC_READ | GENERIC_WRITE, 0, None, OPEN_EXISTING, 0, None)
if not b.pipe or b.pipe == wintypes.HANDLE(-1).value:
    b.pipe = b._open_pipe(3.0)
assert b.pipe
core = TrainerCore(b)
core.resolve_symbols()
m = core.symbols["methods"]
calc = core._calc_instance()
ic = b.find_class("ItemInfo")
flds = b.enum_fields(ic, static=False, inherited=True)
cat = next(f["offset"] for f in flds if f["name"] == "category")

def read_int(addr):
    return struct.unpack("<i", b.read(addr, 4))[0]

affordable = []
for sid in [s for s in save_item_ids() if s.startswith("a_")]:
    try:
        code, obj = b.invoke(m["item_find"], 0, [("S", sid)])
        if code != "P" or not obj or read_int(obj + cat) != 6:
            continue
        rc, ok = b.invoke(m["can_afford"], calc, [("P", obj), ("I", 1)])
        if rc == "B" and ok:
            rc2, purchased = b.invoke(m["item_purchased"], obj)
            affordable.append((sid, purchased if rc2 == "I" else "?"))
    except Exception:
        continue
print("affordable cat6 a_ nodes:", len(affordable), flush=True)
for sid, p in affordable[:40]:
    print(f"  {sid} purchased={p}", flush=True)
k32.CloseHandle(b.pipe)
