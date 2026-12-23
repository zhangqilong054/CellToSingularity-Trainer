"""Protocol-level self-test for mono_bridge.dll (loads DLL into this test process)."""
from __future__ import annotations

import ctypes
import os
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bridge_client import MonoBridge, BridgeError

DLL = Path(__file__).resolve().parent / "mono_bridge.dll"
assert DLL.is_file(), f"missing {DLL}"
ctypes.WinDLL(str(DLL))

bridge = MonoBridge(os.getpid(), DLL)
bridge.pipe = bridge._open_pipe(3.0)
assert bridge.pipe, "bridge pipe not available"

assert bridge.ping(), "PING failed"
print("PING OK")

try:
    print("INIT:", bridge.cmd("INIT"))
except BridgeError as e:
    assert "mono" in str(e).lower(), f"unexpected INIT error: {e}"
    print("INIT EXPECTED ERR (no Mono in test process):", e)

# READ / WRITE round-trip on a ctypes buffer in this process
buf = ctypes.create_string_buffer(64)
addr = ctypes.addressof(buf)
bridge.write_double(addr, 12345.625)
assert abs(bridge.read_double(addr) - 12345.625) < 1e-9
bridge.write_int64(addr + 16, -9876543210)
assert bridge.read_int64(addr + 16) == -9876543210
bridge.write_byte(addr + 24, 7)
assert bridge.read(addr + 24, 1) == b"\x07"
print("READ/WRITE OK")

# Error handling
for bad in ["FOOBAR", "READ zz 8", "WRITE 0 X 1", "INVOKE 0 0 1 X:1"]:
    try:
        bridge.cmd(bad)
        raise AssertionError(f"expected ERR for {bad}")
    except BridgeError:
        pass
print("ERROR BRANCHES OK")

bridge.close()
print("BRIDGE_SELFTEST_OK")
os._exit(0)
