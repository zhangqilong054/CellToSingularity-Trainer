"""Read-only: profile affordable candidates (category / locked / purchased / cost)."""
from __future__ import annotations

import sys
import time
from collections import Counter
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

# category field offset via ENUMFIELDS
ic = b.find_class("ItemInfo")
flds = b.enum_fields(ic, static=False, inherited=True)
cat = next((f["offset"] for f in flds if f["name"] == "category"), None)
purchased_f = next((f["offset"] for f in flds if f["name"] == "purchased"), None)
locked_f = next((f["offset"] for f in flds if f["name"] == "locked"), None)
print("offsets category", cat, "purchased", purchased_f, "locked", locked_f, flush=True)

def read_int(addr):
    import struct
    return struct.unpack("<i", b.read(addr, 4))[0]

ids = [s for s in save_item_ids() if s.startswith("a_")]
print("a_ candidates", len(ids), flush=True)
cat_counter = Counter()
samples = []
affordable = 0
for sid in ids[:800]:
    try:
        code, obj = b.invoke(m["item_find"], 0, [("S", sid)])
        if code != "P" or not obj:
            continue
        rc, ok = b.invoke(m["can_afford"], calc, [("P", obj), ("I", 1)])
        if rc != "B" or not ok:
            continue
        affordable += 1
        c = read_int(obj + cat) if cat is not None else -1
        p = read_int(obj + purchased_f) if purchased_f is not None else -1
        l = read_int(obj + locked_f) if locked_f is not None else -1
        cat_counter[c] += 1
        if len(samples) < 25:
            samples.append((sid, c, p, l))
    except Exception:
        continue
print("affordable", affordable, "by category", cat_counter, flush=True)
for s in samples:
    print(" ", s, flush=True)
k32.CloseHandle(b.pipe)
