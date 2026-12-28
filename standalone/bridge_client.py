"""
bridge_client.py - Win32 process attach, bridge DLL injection and pipe protocol.

Only depends on Python's standard library.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
import threading
import time
from pathlib import Path

k32 = ctypes.WinDLL("kernel32", use_last_error=True)

GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
OPEN_EXISTING = 3
PROCESS_ALL_ACCESS = 0x1F0FFF
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
MEM_COMMIT = 0x1000
MEM_RESERVE = 0x2000
MEM_RELEASE = 0x8000
PAGE_READWRITE = 0x04
INFINITE = 0xFFFFFFFF
WAIT_OBJECT_0 = 0

k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
k32.OpenProcess.restype = wintypes.HANDLE
k32.CloseHandle.argtypes = [wintypes.HANDLE]
k32.CloseHandle.restype = wintypes.BOOL
k32.VirtualAllocEx.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_size_t,
                               wintypes.DWORD, wintypes.DWORD]
k32.VirtualAllocEx.restype = ctypes.c_void_p
k32.VirtualFreeEx.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_size_t, wintypes.DWORD]
k32.VirtualFreeEx.restype = wintypes.BOOL
k32.WriteProcessMemory.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p,
                                   ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
k32.WriteProcessMemory.restype = wintypes.BOOL
k32.CreateRemoteThread.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_size_t,
                                   ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD,
                                   ctypes.POINTER(wintypes.DWORD)]
k32.CreateRemoteThread.restype = wintypes.HANDLE
k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
k32.WaitForSingleObject.restype = wintypes.DWORD
k32.GetExitCodeThread.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
k32.GetExitCodeThread.restype = wintypes.BOOL
k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                            ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
k32.CreateFileW.restype = wintypes.HANDLE
k32.ReadFile.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
                         ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
k32.ReadFile.restype = wintypes.BOOL
k32.WriteFile.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
                          ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
k32.WriteFile.restype = wintypes.BOOL
k32.IsWow64Process.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL)]
k32.IsWow64Process.restype = wintypes.BOOL
k32.LoadLibraryW.argtypes = [wintypes.LPCWSTR]
k32.LoadLibraryW.restype = wintypes.HMODULE
k32.PeekNamedPipe.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
                              ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD),
                              ctypes.POINTER(wintypes.DWORD)]
k32.PeekNamedPipe.restype = wintypes.BOOL

DEFAULT_CMD_TIMEOUT = 8.0
RESPONSE_STATUSES = frozenset(("OK", "ERR", "PTR", "RET", "HEX", "FIELD", "END"))


class BridgeError(RuntimeError):
    pass


class BridgeTimeoutError(BridgeError):
    """A bridge command produced no reply within the allotted time."""


def find_process_id(exe_name: str) -> int | None:
    """Return the PID of the first running process matching exe_name (case-insensitive)."""
    import subprocess
    out = subprocess.check_output(
        ["tasklist", "/FI", f"IMAGENAME eq {exe_name}", "/FO", "CSV", "/NH"],
        text=True, errors="replace",
    )
    target = exe_name.lower()
    for line in out.splitlines():
        line = line.strip()
        if not line or "INFO:" in line:
            continue
        parts = [p.strip('"') for p in line.split('","')]
        if parts and parts[0].lower() == target and len(parts) >= 2:
            try:
                return int(parts[1])
            except ValueError:
                continue
    return None


class MonoBridge:
    def __init__(self, pid: int, dll_path: str | Path):
        self.pid = int(pid)
        self.dll_path = str(Path(dll_path).resolve())
        self.process = None
        self.pipe = None
        self.injected = False
        self._rbuf = b""
        self.timeout = DEFAULT_CMD_TIMEOUT
        # 单实例命名管道是一问一答协议：同一 MonoBridge 实例若被后台批量线程
        # 与界面监视线程并发调用，请求/响应会错位（表现为 fromhex 报错或把
        # HEX 响应当成 RET）。串行化所有写入与读取，保证命令与响应一一对应。
        self._io_lock = threading.RLock()

    @property
    def pipe_name(self) -> str:
        return rf"\\.\pipe\CST_MonoBridge_{self.pid}"

    def _open_pipe(self, timeout: float = 0.2):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            h = k32.CreateFileW(self.pipe_name, GENERIC_READ | GENERIC_WRITE,
                                0, None, OPEN_EXISTING, 0, None)
            if h != wintypes.HANDLE(-1).value and h:
                return h
            time.sleep(0.02)
        return None

    def _inject_dll(self):
        if not Path(self.dll_path).is_file():
            raise BridgeError(f"找不到桥接 DLL：{self.dll_path}")
        wow64 = wintypes.BOOL()
        if k32.IsWow64Process(self.process, ctypes.byref(wow64)) and wow64.value:
            raise BridgeError("游戏是 32 位进程，需要 32 位桥接 DLL 与 32 位 Python。")
        path_w = self.dll_path + "\0"
        data = path_w.encode("utf-16-le")
        remote = k32.VirtualAllocEx(self.process, None, len(data),
                                    MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE)
        if not remote:
            raise BridgeError("VirtualAllocEx 失败，可能是权限不足。")
        try:
            written = ctypes.c_size_t()
            if not k32.WriteProcessMemory(self.process, remote, data, len(data),
                                          ctypes.byref(written)):
                raise BridgeError("WriteProcessMemory 失败，可能是权限不足。")
            # 必须取 LoadLibraryW 的真实函数地址；直接把 ctypes 函数对象传给
            # WINFUNCTYPE(...) 会生成一个本进程内的回调桩，远程线程跳到该地址会崩溃。
            load_lib_addr = ctypes.cast(k32.LoadLibraryW, ctypes.c_void_p).value
            thread = k32.CreateRemoteThread(self.process, None, 0,
                                            ctypes.c_void_p(load_lib_addr),
                                            ctypes.c_void_p(remote), 0, None)
            if not thread:
                raise BridgeError(f"CreateRemoteThread 失败（GetLastError={ctypes.get_last_error()}）。")
            try:
                wait = k32.WaitForSingleObject(thread, 10000)
                if wait != WAIT_OBJECT_0:
                    raise BridgeError("注入线程等待超时，目标进程可能已无响应。")
                code = wintypes.DWORD()
                k32.GetExitCodeThread(thread, ctypes.byref(code))
                if code.value in (0, 259):  # 0 = LoadLibrary 返回 NULL，259 = 线程仍在运行
                    raise BridgeError("目标进程加载 mono_bridge.dll 失败。")
            finally:
                k32.CloseHandle(thread)
        finally:
            k32.VirtualFreeEx(self.process, ctypes.c_void_p(remote), 0, MEM_RELEASE)
        self.injected = True

    def connect(self, inject_timeout: float = 6.0) -> str:
        self.close()
        self.process = k32.OpenProcess(PROCESS_ALL_ACCESS, False, self.pid)
        if not self.process:
            raise BridgeError(f"无法附加到进程 PID {self.pid}。")
        self.pipe = self._open_pipe(0.3)
        if not self.pipe:
            self._inject_dll()
            self.pipe = self._open_pipe(inject_timeout)
            if not self.pipe:
                raise BridgeError("桥接 DLL 已注入但未建立管道连接。")
        status, value = self.cmd("INIT")
        if status != "OK":
            raise BridgeError(f"Mono 初始化失败：{value}")
        return value

    def read_line(self, timeout=None):
        with self._io_lock:
            return self._read_line_locked(timeout)

    def _read_line_locked(self, timeout=None):
        """Read one response line, return (status, rest). Raises BridgeError on ERR.

        Uses PeekNamedPipe polling with a deadline instead of a blocking ReadFile,
        so a hung in-game reflection call can never freeze the caller forever.
        """
        if not self.pipe:
            raise BridgeError("尚未连接到桥接管道。")
        limit = self.timeout if timeout is None else timeout
        deadline = time.monotonic() + limit
        # 管道以消息/字节流方式读取，可能一次读到多行或半行，按换行符重新分帧。
        while b"\n" not in self._rbuf:
            avail = wintypes.DWORD()
            if not k32.PeekNamedPipe(self.pipe, None, 0, None, ctypes.byref(avail), None):
                raise BridgeError("管道连接已断开。")
            if avail.value > 0:
                buf = ctypes.create_string_buffer(65536)
                got = wintypes.DWORD()
                if not k32.ReadFile(self.pipe, buf, len(buf), ctypes.byref(got), None):
                    raise BridgeError("管道读取失败。")
                if got.value == 0:
                    raise BridgeError("管道连接已断开。")
                self._rbuf += buf.raw[:got.value]
            else:
                if time.monotonic() >= deadline:
                    raise BridgeTimeoutError(
                        f"桥接命令超时（{limit:.0f}s 无响应，游戏可能正忙）")
                time.sleep(0.001)
        raw, self._rbuf = self._rbuf.split(b"\n", 1)
        line = raw.decode("utf-8", errors="replace").strip()
        parts = line.split(" ", 1)
        status = parts[0]
        rest = parts[1] if len(parts) > 1 else ""
        if status == "ERR":
            if "mono exception" in rest:
                self._drain_exception_tail_locked()
            raise BridgeError(rest or "桥接命令失败")
        return status, rest

    def _drain_exception_tail_locked(self):
        """Drop stack-trace continuation lines emitted by an older bridge DLL.

        Older mono_bridge.dll builds wrote .NET exception strings containing
        newlines into the line-oriented pipe. Those continuation lines have no
        protocol status tag and would otherwise be consumed as the response to
        the next command, shifting every later request/response by one line.
        Caller must hold _io_lock.
        """
        for _ in range(200):
            if b"\n" not in self._rbuf:
                avail = wintypes.DWORD()
                if not k32.PeekNamedPipe(self.pipe, None, 0, None, ctypes.byref(avail), None):
                    return
                if avail.value == 0:
                    return
                buf = ctypes.create_string_buffer(65536)
                got = wintypes.DWORD()
                if not k32.ReadFile(self.pipe, buf, len(buf), ctypes.byref(got), None):
                    return
                if got.value == 0:
                    return
                self._rbuf += buf.raw[:got.value]
            raw, tail = self._rbuf.split(b"\n", 1)
            line = raw.decode("utf-8", errors="replace").strip()
            if line.split(" ", 1)[0] in RESPONSE_STATUSES:
                return  # 下一条合法响应，留给对应命令读取
            self._rbuf = tail

    def _send_line(self, text: str):
        with self._io_lock:
            return self._send_line_locked(text)

    def _send_line_locked(self, text: str):
        if not self.pipe:
            raise BridgeError("尚未连接到桥接管道。")
        if "\n" in text or "\r" in text:
            raise BridgeError("非法命令（含换行）。")
        raw = (text + "\n").encode("utf-8")
        written = wintypes.DWORD()
        if not k32.WriteFile(self.pipe, raw, len(raw), ctypes.byref(written), None):
            raise BridgeError("管道写入失败。")

    def cmd(self, text: str):
        """Send one line, return (status, rest)."""
        with self._io_lock:
            self._send_line_locked(text)
            return self._read_line_locked()

    def ping(self) -> bool:
        return self.cmd("PING")[0] == "OK"

    def find_class(self, name: str) -> int:
        status, rest = self.cmd(f"FINDCLASS {name}")
        return int(rest, 16) if status == "PTR" else 0

    def class_parent(self, cls: int) -> int:
        status, rest = self.cmd(f"CLASSPARENT {cls:x}")
        return int(rest, 16) if status == "PTR" else 0

    def type_object(self, cls: int) -> int:
        """Return System.Type (MonoReflectionType*) for a MonoClass pointer."""
        status, rest = self.cmd(f"TYPEOBJ {cls:x}")
        return int(rest, 16) if status == "PTR" else 0

    def object_class(self, obj: int) -> int:
        """Return MonoClass pointer for a MonoObject pointer."""
        status, rest = self.cmd(f"OBJCLASS {obj:x}")
        return int(rest, 16) if status == "PTR" else 0

    def find_method(self, cls: int, name: str, param_count: int) -> int:
        try:
            status, rest = self.cmd(f"FINDMETHOD {cls:x} {name} {param_count}")
            return int(rest, 16) if status == "PTR" else 0
        except BridgeError:
            return 0

    def enum_fields(self, cls: int, static: bool = False, inherited: bool = False):
        with self._io_lock:
            return self._enum_fields_locked(cls, static, inherited)

    def _enum_fields_locked(self, cls: int, static: bool = False, inherited: bool = False):
        """Yield dicts: name, offset, static_addr, type_code, type_class."""
        flag_s = 1 if static else 0
        flag_i = 1 if inherited else 0
        self._send_line(f"ENUMFIELDS {cls:x} {flag_s} {flag_i}")
        fields = []
        while True:
            status, rest = self.read_line()
            if status == "END":
                break
            if status != "FIELD":
                raise BridgeError(f"Unexpected field response: {status} {rest}")
            p = rest.split()
            fields.append({
                "name": p[0],
                "offset": int(p[1], 16),
                "static_addr": int(p[2], 16),
                "type_code": int(p[3]),
                "type_class": int(p[4], 16),
            })
        return fields

    def _invoke_command(self, command: str, method: int, obj: int = 0, args=None):
        """args: list of ('D'|'B'|'I'|'P'|'S', value). Returns (code, value)."""
        args = args or []
        parts = [f"{command} {method:x} {obj:x} {len(args)}"]
        for tag, val in args:
            if tag == "D":
                parts.append(f"D:{float(val):.17g}")
            elif tag == "B":
                parts.append(f"B:{1 if val else 0}")
            elif tag == "I":
                parts.append(f"I:{int(val)}")
            elif tag == "P":
                parts.append(f"P:{int(val):x}")
            elif tag == "S":
                if " " in str(val) or "\t" in str(val):
                    raise BridgeError("字符串参数不能包含空白字符")
                parts.append(f"S:{val}")
            else:
                raise BridgeError(f"未知参数类型：{tag}")
        status, rest = self.cmd(" ".join(parts))
        if status != "RET":
            raise BridgeError(rest)
        p = rest.split(" ", 1)
        code = p[0]
        raw = p[1] if len(p) > 1 else "0"
        if code == "D":
            return "D", float(raw)
        if code == "B":
            return "B", raw == "1"
        if code == "I":
            return "I", int(raw)
        if code == "V":
            return "V", None
        return "P", int(raw, 16)

    def invoke(self, method: int, obj: int = 0, args=None):
        """Invoke on the bridge thread (fast; not safe for Unity UI APIs)."""
        return self._invoke_command("INVOKE", method, obj, args)

    def invoke_main(self, method: int, obj: int = 0, args=None):
        """Invoke on Unity's main thread (safe for UI/refresh APIs).

        Falls back to plain invoke() when running against an older DLL that
        does not support MINVOKE.
        """
        try:
            return self._invoke_command("MINVOKE", method, obj, args)
        except BridgeError as e:
            if "unknown command" in str(e):
                return self.invoke(method, obj, args)
            raise

    def read(self, addr: int, size: int) -> bytes:
        status, rest = self.cmd(f"READ {addr:x} {size}")
        if status != "HEX":
            raise BridgeError(f"unexpected READ response: {status} {rest[:60]}")
        return bytes.fromhex(rest.strip())

    def read_many(self, items):
        with self._io_lock:
            return self._read_many_locked(items)

    def _read_many_locked(self, items):
        """Batch-read [(addr, size), ...] in as few pipe round-trips as possible.

        Returns a list of bytes objects in the same order as items.
        """
        if not items:
            return []
        chunks, cur, total = [], [], 0
        for addr, size in items:
            if size <= 0 or size > 4096:
                raise BridgeError(f"invalid READS size: {size}")
            if cur and (len(cur) >= 512 or total + size > 12000):
                chunks.append(cur)
                cur, total = [], 0
            cur.append((addr, size))
            total += size
        if cur:
            chunks.append(cur)
        out = []
        for chunk in chunks:
            parts = [f"READS {len(chunk)}"]
            parts.extend(f"{addr:x} {size}" for addr, size in chunk)
            status, rest = self.cmd(" ".join(parts))
            if status != "HEX":
                raise BridgeError(f"unexpected READS response: {status} {rest[:60]}")
            raw = bytes.fromhex(rest.strip())
            pos = 0
            for _, size in chunk:
                out.append(raw[pos:pos + size])
                pos += size
        return out

    def read_double(self, addr: int) -> float:
        import struct
        return struct.unpack("<d", self.read(addr, 8))[0]

    def read_int64(self, addr: int) -> int:
        import struct
        return struct.unpack("<q", self.read(addr, 8))[0]

    def write_double(self, addr: int, value: float):
        self.cmd(f"WRITE {addr:x} D {float(value):.17g}")

    def write_int64(self, addr: int, value: int):
        self.cmd(f"WRITE {addr:x} I {int(value)}")

    def write_byte(self, addr: int, value: int):
        self.cmd(f"WRITE {addr:x} B {int(value)}")

    def close(self):
        if self.pipe:
            try:
                self.cmd("QUIT")
            except Exception:
                pass
            k32.CloseHandle(self.pipe)
            self.pipe = None
        self._rbuf = b""
        if self.process:
            k32.CloseHandle(self.process)
            self.process = None
