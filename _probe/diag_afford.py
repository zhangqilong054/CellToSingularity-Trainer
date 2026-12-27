"""Read-only scan: which save candidate IDs report CanPlayerAffordItem=True?"""
from __future__ import annotations

import sys
import time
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
assert b.pipe, "no pipe"
core = TrainerCore(b)
core.resolve_symbols()
m = core.symbols["methods"]
calc = core._calc_instance()
print("scene", core.scene_kind(), "calc", calc, flush=True)

ids = save_item_ids()
print("candidates", len(ids), flush=True)
t0 = time.monotonic()
affordable = []
errors = 0
for sid in ids:
    try:
        code, obj = b.invoke(m["item_find"], 0, [("S", sid)])
        if code != "P" or not obj:
            continue
        rc, ok = b.invoke(m["can_afford"], calc, [("P", obj), ("I", 1)])
        if rc == "B" and ok:
            affordable.append(sid)
    except Exception:
        errors += 1
print(f"elapsed {time.monotonic()-t0:.2f}s errors={errors} affordable={len(affordable)}", flush=True)
print("sample:", affordable[:40], flush=True)
k32.CloseHandle(b.pipe)
