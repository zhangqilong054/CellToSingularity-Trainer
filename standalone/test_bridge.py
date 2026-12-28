"""Protocol-level self-test for mono_bridge.dll (loads DLL into this test process)."""
from __future__ import annotations

import ctypes
import os
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bridge_client import MonoBridge, BridgeError, k32, PROCESS_ALL_ACCESS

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
vals = bridge.read_many([(addr, 8), (addr + 16, 8), (addr + 24, 1), (addr + 8, 8)])
assert vals[0] == struct.pack("<d", 12345.625)
assert vals[1] == struct.pack("<q", -9876543210)
assert vals[2] == b"\x07"
assert len(vals[3]) == 8
print("READ/WRITE/READS OK")

# Error handling
for bad in ["FOOBAR", "READ zz 8", "WRITE 0 X 1", "INVOKE 0 0 1 X:1",
            "MINVOKE 0 0 1 X:1", "OBJCLASS 0"]:
    try:
        bridge.cmd(bad)
        raise AssertionError(f"expected ERR for {bad}")
    except BridgeError:
        pass
print("ERROR BRANCHES OK")

# 错位响应防护：READ 收到非 HEX 响应时须报出实际状态，不得把 RET B 1 当 hex 解析
bridge._rbuf = b"RET B 1\n"
try:
    bridge.read(addr, 8)
    raise AssertionError("expected BridgeError for mismatched READ response")
except BridgeError as e:
    assert "unexpected READ response: RET" in str(e), f"unexpected error: {e}"
print("MISMATCHED READ RESPONSE OK")

bridge.close()
print("BRIDGE_SELFTEST_OK")

# 远程注入：向另一个进程注入 DLL 并连接管道（覆盖 CreateRemoteThread 路径）
import subprocess
import time

child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
try:
    time.sleep(0.5)
    remote = MonoBridge(child.pid, DLL)
    remote.process = k32.OpenProcess(PROCESS_ALL_ACCESS, False, child.pid)
    assert remote.process, "OpenProcess failed"
    remote._inject_dll()
    remote.pipe = remote._open_pipe(3.0)
    assert remote.pipe, "remote pipe not available"
    assert remote.ping(), "remote PING failed"
    assert child.poll() is None, "target process crashed after injection"
    remote.close()
    print("REMOTE INJECT OK")
finally:
    child.terminate()
    try:
        child.wait(timeout=3)
    except Exception:
        child.kill()

sys.stdout.flush()
os._exit(0)
