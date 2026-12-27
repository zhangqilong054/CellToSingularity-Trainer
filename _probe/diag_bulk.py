"""Timeout-guarded read-only probe of the bulk unlock invoke chain.

Connects to the ALREADY-injected pipe (never injects), and checks each
reflection step with a per-command timeout so a hanging invoke cannot
freeze this diagnostic process.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "standalone"))
from trainer_core import TrainerCore
from bridge_client import MonoBridge, k32, GENERIC_READ, GENERIC_WRITE, OPEN_EXISTING

PID = 21804
PIPE = rf"\\.\pipe\CST_MonoBridge_{PID}"
TIMEOUT = 2.0

k32.PeekNamedPipe.argtypes = [
    wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
    ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD),
    ctypes.POINTER(wintypes.DWORD),
]
k32.PeekNamedPipe.restype = wintypes.BOOL


class GuardedBridge(MonoBridge):
    """Override read_line with a bounded poll so a hung invoke cannot block forever."""

    def read_line(self):
        if not self.pipe:
            raise RuntimeError("no pipe")
        deadline = time.monotonic() + TIMEOUT
        while b"\n" not in self._rbuf:
            avail = wintypes.DWORD()
            ok = k32.PeekNamedPipe(self.pipe, None, 0, None, ctypes.byref(avail), None)
            if not ok:
                raise RuntimeError("PeekNamedPipe failed (pipe broken)")
            if avail.value > 0:
                buf = ctypes.create_string_buffer(65536)
                got = wintypes.DWORD()
                if not k32.ReadFile(self.pipe, buf, len(buf), ctypes.byref(got), None):
                    raise RuntimeError("ReadFile failed")
                self._rbuf += buf.raw[:got.value]
            else:
                if time.monotonic() > deadline:
                    raise TimeoutError(f"invoke produced no reply within {TIMEOUT}s")
                time.sleep(0.01)
        raw, self._rbuf = self._rbuf.split(b"\n", 1)
        line = raw.decode("utf-8", errors="replace").strip()
        parts = line.split(" ", 1)
        status = parts[0]
        rest = parts[1] if len(parts) > 1 else ""
        if status == "ERR":
            raise RuntimeError("ERR " + rest)
        return status, rest


def timed(label, fn):
    t0 = time.monotonic()
    try:
        r = fn()
        print(f"[OK {time.monotonic()-t0:.3f}s] {label}: {r}", flush=True)
        return r
    except Exception as e:
        print(f"[FAIL {time.monotonic()-t0:.3f}s] {label}: {type(e).__name__}: {e}", flush=True)
        return None


def main():
    b = GuardedBridge(PID, "unused")
    h = k32.CreateFileW(PIPE, GENERIC_READ | GENERIC_WRITE, 0, None, OPEN_EXISTING, 0, None)
    if not h or h == wintypes.HANDLE(-1).value:
        print("PIPE_NOT_FOUND", flush=True)
        return
    b.pipe = h
    print("PIPE_OPEN", flush=True)
    core = TrainerCore(b)
    timed("INIT", lambda: b.cmd("INIT"))
    timed("resolve_symbols", lambda: core.resolve_symbols())
    timed("scene_kind", lambda: core.scene_kind())
    m = (core.symbols or {}).get("methods", {})
    print("METHODS least_node=%x get_id=%x can_afford=%x buy_item=%x upgrade_card=%x" % (
        m.get("least_node", 0), m.get("item_get_id", 0), m.get("can_afford", 0),
        m.get("buy_item", 0), m.get("upgrade_card", 0)), flush=True)
    calc = timed("_calc_instance", lambda: core._calc_instance())
    node = timed("FindLeastExpensiveNewRelativeNode", lambda: b.invoke(m["least_node"]))
    if node and node[0] == "P" and node[1]:
        timed("GetId(node)", lambda: core._node_id(node[1]))
        if calc:
            timed("CanPlayerAffordItem(calc, node)", lambda: core._can_afford(calc, node[1]))
    k32.CloseHandle(h)


if __name__ == "__main__":
    main()
