"""Unit tests for trainer_core.py using a mock MonoBridge (no game required)."""
from __future__ import annotations

import math
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import i18n
from trainer_core import (TrainerCore, TrainerError, ITEMS, ITEM_INDEX,
                          parse_amount, big_add, format_number, format_big,
                          item_label, scene_name, row_hint)


class MockBridge:
    def __init__(self):
        self.pid = 4242
        self.scene = "main"
        self.mem = {}          # addr -> bytes
        self.logits = 100.0
        self.darwinium = 100.0
        self.write_calls = []
        self.invoke_calls = []
        self.calls = []
        self.classes = {
            "DooberAndLogitsDebugMenuController": 0x1001,
            "DarwiniumDebugMenuController": 0x1002,
            "DebugController": 0x1003,
            "GameScene": 0x1004,
            "SaveSystem": 0x1005,
            "ItemInfo": 0x1006,
            "Calculator": 0x1007,
        }
        self.methods = {
            (0x1001, "ModifyLogits", 2): 0x2001,
            (0x1001, "GetLogitsCount", 0): 0x2002,
            (0x1002, "ModifyDarwiniumAmount", 2): 0x2003,
            (0x1002, "GetDarwiniumCount", 0): 0x2004,
            (0x1003, "GiveScience", 1): 0x2005,
            (0x1003, "GiveDarkmatter", 1): 0x2006,
            (0x1004, "IsMainSim", 0): 0x2007,
            (0x1004, "IsBeyond", 0): 0x2008,
            (0x1004, "IsDinosaurSim", 0): 0x2009,
            (0x1004, "IsEventScene", 0): 0x200A,
            (0x1005, "WriteSaveFile", 0): 0x200B,
            (0x1005, "SaveDeepBackup", 0): 0x200C,
            (0x1006, "FindItem", 1): 0x200D,
            (0x1006, "get_ownedDouble", 0): 0x200E,
            (0x1006, "set_ownedDouble", 1): 0x200F,
            (0x1007, "get_instance", 0): 0x2010,
        }
        self.calc_fields = [
            {"name": "_instance", "offset": 0, "static_addr": 0x9000, "type_code": 0x12, "type_class": 0x1007},
            {"name": "_bank", "offset": 0x40, "static_addr": 0, "type_code": 0x12, "type_class": 0x3000},
        ]
        # Matches the verified CT layout (base = Cry._a.offset == 0)
        self.cry_fields = [
            {"name": "_a",       "offset": 0x00, "static_addr": 0, "type_code": 0x0d, "type_class": 0},
            {"name": "backingA", "offset": 0x08, "static_addr": 0, "type_code": 0x11, "type_class": 0x4000},
            {"name": "_b",       "offset": 0x18, "static_addr": 0, "type_code": 0x0d, "type_class": 0},
            {"name": "backingB", "offset": 0x20, "static_addr": 0, "type_code": 0x11, "type_class": 0x4000},
            {"name": "c",        "offset": 0x30, "static_addr": 0, "type_code": 0x0d, "type_class": 0},
            {"name": "d",        "offset": 0x38, "static_addr": 0, "type_code": 0x0d, "type_class": 0},
            {"name": "e",        "offset": 0x40, "static_addr": 0, "type_code": 0x0d, "type_class": 0},
            {"name": "f",        "offset": 0x48, "static_addr": 0, "type_code": 0x0d, "type_class": 0},
            {"name": "g",        "offset": 0x50, "static_addr": 0, "type_code": 0x0d, "type_class": 0},
            {"name": "h",        "offset": 0x58, "static_addr": 0, "type_code": 0x0d, "type_class": 0},
        ]
        self.bd_fields = [
            {"name": "mantissa", "offset": 0x00, "static_addr": 0, "type_code": 0x0d, "type_class": 0},
            {"name": "exponent", "offset": 0x08, "static_addr": 0, "type_code": 0x0a, "type_class": 0},
        ]
        self.bank = 0x50000
        self.saved = []
        self.item_science = 0.0
        self.set_mem(self.bank + 0x00, 0.0)   # _a cache
        self.set_mem(self.bank + 0x08, 1.0)   # backingA.mantissa
        self.set_mem(self.bank + 0x10, 6, 8)  # backingA.exponent
        self.set_mem(self.bank + 0x18, 0.0)   # _b cache
        self.set_mem(self.bank + 0x20, 2.0)   # backingB.mantissa
        self.set_mem(self.bank + 0x28, 6, 8)  # backingB.exponent
        self.set_mem(self.bank + 0x30, 5.0)
        self.set_mem(self.bank + 0x38, 1e6)
        self.set_mem(self.bank + 0x40, 100.0)
        self.set_mem(self.bank + 0x48, 200.0)
        self.set_mem(self.bank + 0x50, 1e6)
        self.set_mem(self.bank + 0x58, 0.0)
        self.set_mem(0x9000, self.bank - 0x40, 8)

    def set_mem(self, addr, value, size=8):
        if isinstance(value, float):
            self.mem[addr] = struct.pack("<d", value)
        else:
            self.mem[addr] = int(value).to_bytes(size, "little", signed=True)

    def read(self, addr, size):
        return self.mem.get(addr, b"\x00" * size)

    def read_double(self, addr):
        return struct.unpack("<d", self.read(addr, 8))[0]

    def read_int64(self, addr):
        return struct.unpack("<q", self.read(addr, 8))[0]

    def write_double(self, addr, value):
        self.write_calls.append(("D", addr, value))
        self.set_mem(addr, value)

    def write_int64(self, addr, value):
        self.write_calls.append(("I", addr, value))
        self.set_mem(addr, value, 8)

    def write_byte(self, addr, value):
        self.write_calls.append(("B", addr, value))

    def connect(self):
        self.calls.append("connect")
        return "OK 1"

    def close(self):
        self.calls.append("close")

    def find_class(self, name):
        return self.classes.get(name, 0)

    def class_parent(self, cls):
        return 0

    def find_method(self, cls, name, pcount):
        return self.methods.get((cls, name, pcount), 0)

    def enum_fields(self, cls, static=False, inherited=False):
        if cls == 0x1007:
            return [f for f in self.calc_fields if bool(f["static_addr"]) == static]
        if cls == 0x3000:
            return self.cry_fields
        if cls == 0x4000:
            return self.bd_fields
        return []

    def invoke(self, method, obj=0, args=None):
        args = args or []
        self.invoke_calls.append((method, obj, args))
        if method == 0x2001:  # ModifyLogits
            d, bset = args[0][1], args[1][1]
            self.logits = d if bset else self.logits + d
            return ("V", None)
        if method == 0x2003:  # ModifyDarwiniumAmount
            d, bset = args[0][1], args[1][1]
            self.darwinium = d if bset else self.darwinium + d
            return ("V", None)
        if method == 0x2002:
            return ("D", self.logits)
        if method == 0x2004:
            return ("D", self.darwinium)
        if method == 0x2005:
            self.set_mem(self.bank + 0x40, self.read_double(self.bank + 0x40) + args[0][1])
            return ("V", None)
        if method == 0x2006:
            return ("V", None)
        if method == 0x2007:
            return ("B", self.scene == "main")
        if method == 0x2008:
            return ("B", self.scene == "beyond")
        if method == 0x2009:
            return ("B", self.scene == "dino")
        if method == 0x200A:
            return ("B", self.scene == "event")
        if method == 0x200B:
            self.saved.append("save")
            return ("V", None)
        if method == 0x200C:
            self.saved.append("backup")
            return ("V", None)
        if method == 0x200D:
            return ("P", 0x7777 if args[0][1] == "stat_science" else 0)
        if method == 0x200E:
            return ("D", self.item_science)
        if method == 0x200F:
            self.item_science = args[0][1]
            return ("V", None)
        if method == 0x2010:
            return ("P", self.bank - 0x40)
        raise AssertionError(f"unexpected method {method:x}")


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


# --- parse_amount / big_add / format ---
for s, exp in [("1000", (1.0, 3, 1000.0)), ("1e6", (1.0, 6, 1e6)),
               ("2.5e15", (2.5, 15, 2.5e15)), ("00012.34", (1.234, 1, 12.34))]:
    got = parse_amount(s)
    check(abs(got[0] - exp[0]) < 1e-9 and got[1] == exp[1] and abs(got[2] - exp[2]) < 1e-6,
          f"parse_amount({s}) = {got}, expected {exp}")
for bad in ["", "-5", "abc", "1e", "1e999999", "0", "0.0", "1 000", "1,000"]:
    try:
        parse_amount(bad)
        raise AssertionError(f"parse_amount({bad}) should fail")
    except ValueError:
        pass
m, E = big_add(9.5, 6, 8.0, 5)
check(abs(m - 1.03) < 1e-9 and E == 7, f"big_add wrong: {m}e{E}")
check(format_number(float("nan")) == "异常" and format_big(1.5, 6) == "1.5e6", "format wrong")
print("PARSE/FORMAT OK")

b = MockBridge()
t = TrainerCore(b)
t.connect()
check(t.ready and b.calls == ["connect"], "connect failed")
check(t.symbols["off"] == {"a_m": 8, "a_e": 0x10, "b_m": 0x20, "b_e": 0x28,
                           "a_cache": 0, "b_cache": 0x18, "c": 0x30, "d": 0x38,
                           "e": 0x40, "f": 0x48, "g": 0x50, "h": 0x58},
      f"unexpected offsets: {t.symbols['off']}")
check(t.scene_kind() == "main", "scene should be main")
print("SYMBOL RESOLUTION OK")

# --- 主模拟：8 项写入 ---
before = len(b.write_calls)
main_items = ["darwinium", "entropy", "ideas", "metabits", "knowledge"]
for item_id in main_items:
    t.execute(item_id, "1000")
check(t.execute("logits", "1000").find("已增加") > 0, "logits msg")
check(abs(b.logits - 1100.0) < 1e-9, f"logits wrong: {b.logits}")
check(abs(b.read_double(b.bank + 0x38) - 1001000.0) < 1e-3, "metabits wrong")
check(abs(b.read_double(b.bank + 0x50) - 1001000.0) < 1e-3, "knowledge bank.g wrong")
check(abs(b.read_double(b.bank + 0x08) - 1.001) < 1e-6 and b.read_int64(b.bank + 0x10) == 6,
      f"entropy bigdouble wrong: {b.read_double(b.bank + 0x08)}e{b.read_int64(b.bank + 0x10)}")
check(b.read_double(b.bank + 0x00) == float("-inf"), "a_cache not invalidated")
check(len(b.write_calls) > before, "no writes recorded")
for item_id in ["mutagen", "fossils", "dark", "event1", "event2"]:
    try:
        t.execute(item_id, "1")
        raise AssertionError(f"{item_id} should reject in main scene")
    except TrainerError:
        pass
check(t.save_game(False) == "已请求立即保存（WriteSaveFile）。" and b.saved == ["save"], "save failed")
check(t.save_game(True).find("深度备份") > 0 and b.saved == ["save", "backup"], "backup failed")
print("MAIN SCENE OK")

# --- 设为模式 ---
check("已设为" in t.execute("knowledge", "42", True), "set knowledge msg")
check(abs(b.read_double(b.bank + 0x50) - 42.0) < 1e-9, "set knowledge bank.g wrong")
check("已设为" in t.execute("entropy", "2e8", True), "set entropy msg")
check(abs(b.read_double(b.bank + 0x08) - 2.0) < 1e-9 and b.read_int64(b.bank + 0x10) == 8,
      "set entropy wrong")
for item_id in ["mutagen", "dark"]:
    try:
        t.execute(item_id, "1", True)
        raise AssertionError(f"{item_id} should reject set mode")
    except TrainerError as e:
        check("只支持" in str(e), f"unexpected set rejection: {e}")
print("SET MODE OK")

# --- 场景隔离 + 只读探测 ---
for scene, expect_visible, write_ids in [
    ("dino",    {"logits", "darwinium", "mutagen", "fossils"}, ["mutagen", "fossils"]),
    ("beyond",  {"logits", "darwinium", "stardust", "dark"},   ["stardust", "dark"]),
    ("event",   {"logits", "darwinium", "event1", "event2"},   ["event1", "event2"]),
]:
    b.scene = scene
    check(t.scene_kind() == scene, f"scene_kind should be {scene}")
    vis = {it.id for it in t.visible_items(scene)}
    check(vis == expect_visible, f"visible_items({scene}) = {vis}")
    snap = dict(b.mem)
    lines = t.probe_lines()
    check(len(lines) == 11, f"probe lines = {len(lines)} in {scene}")
    check(snap == b.mem, f"probe modified memory in {scene}")
    mon = t.monitor_text()
    check(f"场景：{t.scene_text()}" in mon, f"monitor scene wrong in {scene}")
    for item_id in write_ids:
        t.execute(item_id, "10")
    for item_id in [it.id for it in ITEMS]:
        if item_id not in write_ids and item_id not in ("logits", "darwinium"):
            try:
                t.execute(item_id, "1")
                raise AssertionError(f"{item_id} should reject in {scene}")
            except TrainerError:
                pass
print("SCENE ISOLATION & PROBE OK")

# --- 结构化接口：行当前值 / 探测数据 / 场景可用性 ---
from trainer_core import item_available, ROW_HINTS
check(item_available("entropy", "main") and not item_available("entropy", "beyond"), "entropy scenes")
check(item_available("stardust", "beyond") and not item_available("stardust", "main"), "stardust scenes")
check(not item_available("entropy", "dino") and not item_available("ideas", "event"), "scene rejection")
check(item_available("logits", "dino") and item_available("logits", "unknown"), "all/unknown scenes")
check(set(ROW_HINTS) == {"entropy", "ideas", "metabits", "knowledge", "mutagen",
                         "fossils", "stardust", "dark", "event1", "event2"}, "row hints keys")

b.scene = "main"
vals = t.row_values()
check(set(vals) == {it.id for it in ITEMS}, "row_values keys")
for iid in ("logits", "darwinium", "entropy", "ideas", "metabits", "knowledge"):
    check(vals[iid] not in ("—", ""), f"main value missing for {iid}: {vals[iid]}")
for iid in ("mutagen", "fossils", "stardust", "dark", "event1", "event2"):
    check(vals[iid] == "—", f"{iid} should be — in main: {vals[iid]}")

b.scene = "dino"
vals = t.row_values()
for iid in ("mutagen", "fossils"):
    check(vals[iid] not in ("—", ""), f"dino value missing for {iid}")
for iid in ("entropy", "ideas", "metabits", "knowledge", "stardust", "dark", "event1", "event2"):
    check(vals[iid] == "—", f"{iid} should be — in dino: {vals[iid]}")

b.scene = "beyond"
vals = t.row_values()
for iid in ("stardust", "dark"):
    check(vals[iid] not in ("—", ""), f"beyond value missing for {iid}")
check(vals["entropy"] == "—", "entropy should be — in beyond")
check(vals["ideas"] == "—", "ideas should be — in beyond")

b.scene = "event"
vals = t.row_values()
for iid in ("event1", "event2"):
    check(vals[iid] not in ("—", ""), f"event value missing for {iid}")
check(vals["entropy"] == "—", "entropy should be — in event")
check(vals["stardust"] == "—", "stardust should be — in event")

data = t.probe_data()
check(data is not None and data["scene"] == "event", "probe_data scene")
check(len(data["slots"]) == 8, "probe_data slots")
check([row["slot"] for row in data["slots"]] == [str(i) for i in range(8)], "probe slot ids")
check(all(set(row) == {"slot", "name", "value", "note"} for row in data["slots"]), "probe row keys")
check(t.probe_lines()[0].startswith("[") and len(t.probe_lines()) == 11, "probe_lines compat")
print("STRUCTURED API OK")


# --- 上限保护 ---
b.scene = "main"
for item_id, val in [("logits", "1e400"), ("knowledge", "1e400"), ("entropy", "1e1005")]:
    try:
        t.execute(item_id, val)
        raise AssertionError(f"{item_id} should reject {val}")
    except (TrainerError, ValueError):
        pass
print("LIMITS OK")

# --- 存档版本校验 ---
import tempfile
from trainer_core import (GAME_VERSION, read_save_version, check_save_version,
                          save_file_path)

check(GAME_VERSION == "52_46", "game version constant")
check(save_file_path().parts[-2:] == ("Cell to Singularity", "savedGames.gd"),
      f"save path suffix: {save_file_path()}")
tmp = Path(tempfile.mkdtemp()) / "savedGames.gd"
tmp.write_bytes(b"\x01\x0bsaveVersion\x06\x15\x07\x00\x00\x0552_46\x01rest")
check(read_save_version(tmp) == "52_46", "read_save_version match")
info = check_save_version(tmp)
check(info["found"] and info["ok"] and info["version"] == "52_46"
      and info["expected"] == "52_46", f"check_save_version ok: {info}")
tmp.write_bytes(b"\x0bsaveVersion\x06\x15\x07\x00\x00\x0453_1\x01")
info = check_save_version(tmp)
check(info["found"] and not info["ok"] and info["version"] == "53_1",
      f"check_save_version mismatch: {info}")
tmp.write_bytes(b"no version marker here")
check(read_save_version(tmp) is None, "read_save_version missing marker")
check(not check_save_version(tmp)["found"], "check_save_version missing marker")
check(read_save_version(tmp.parent / "missing.gd") is None, "read_save_version missing file")
print("SAVE VERSION OK")

# --- 多语言（English） ---
i18n.set_language("en")
check(item_label("knowledge") == "Knowledge", "en item label")
check(scene_name("beyond") == "Beyond", "en scene name")
check(row_hint("dark") == "Beyond only", "en row hint")
check(t.label_for(ITEMS[ITEM_INDEX["stardust"]], "beyond") == "Stardust", "en stardust label")
b.scene = "main"
check(t.execute("knowledge", "10") == "[Knowledge] Added 10 (bank_g).", "en execute message")
try:
    parse_amount("abc")
    raise AssertionError("abc should be rejected")
except ValueError as e:
    check("Invalid number" in str(e), f"en parse error: {e}")
b.scene = "beyond"
try:
    t.execute("ideas", "10")
    raise AssertionError("ideas should be rejected in beyond")
except TrainerError as e:
    check("Main Simulation" in str(e), f"en scene error: {e}")
check(t.monitor_text().startswith("Scene: Beyond"), t.monitor_text())
check(t.probe_lines()[1].startswith("Logits:"), t.probe_lines()[1])
check(i18n.language_name() == "English", "en button label")
i18n.set_language("zh")
check(i18n.language_name() == "简体中文", "zh button label")
check(t.label_for(ITEMS[ITEM_INDEX["stardust"]], "beyond") == "星尘", "zh stardust label restored")
print("I18N OK")
print("ALL_CORE_TESTS_PASSED")
