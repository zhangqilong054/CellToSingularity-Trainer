"""
trainer_core.py - Business logic for the standalone Cell to Singularity trainer.

Port of trainer.lua on top of MonoBridge. UI-independent and unit-testable with
a mock bridge.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path

from bridge_client import BridgeError
from i18n import tr

EXE_NAME = "CellToSingularity.exe"
MAX_BIG_EXP = 1002
MAX_DOUBLE = 1.7976931348623157e308

# 适配的游戏版本（存档 savedGames.gd 中的 saveVersion）。
GAME_VERSION = "52_46"
SAVE_RELATIVE_PATH = ("AppData", "LocalLow", "Computer Lunch", "Cell to Singularity", "savedGames.gd")


def save_file_path() -> Path:
    """游戏存档 savedGames.gd 的默认路径。"""
    return Path.home().joinpath(*SAVE_RELATIVE_PATH)


def read_save_version(path=None) -> str | None:
    """从存档读取 saveVersion；文件缺失或解析失败返回 None。

    存档为二进制格式，键与值之间隔着若干控制字节：
    ``... saveVersion \\x06\\x15\\x07\\x00\\x00\\x05 52_46 ...``
    """
    p = Path(path) if path is not None else save_file_path()
    try:
        data = p.read_bytes()
    except OSError:
        return None
    m = re.search(rb"saveVersion[^ -~]+([ -~]+)", data)
    if not m:
        return None
    ver = m.group(1).decode("ascii", "ignore").strip()
    return ver or None


def check_save_version(path=None) -> dict:
    """比对存档 saveVersion 与适配版本，返回 {"path","version","expected","found","ok"}。"""
    p = Path(path) if path is not None else save_file_path()
    ver = read_save_version(p)
    return {
        "path": str(p),
        "version": ver,
        "expected": GAME_VERSION,
        "found": ver is not None,
        "ok": ver == GAME_VERSION,
    }

SCENE_NAMES = {
    "main": "主模拟",
    "beyond": "超越",
    "dino": "中生代山谷",
    "event": "探索活动场景",
    "other": "其他场景",
    "unknown": "未连接",
}

SCENE_NAMES_EN = {
    "main": "Main Simulation",
    "beyond": "Beyond",
    "dino": "Mesozoic Valley",
    "event": "Exploration Event",
    "other": "Other Scene",
    "unknown": "Not Connected",
}


def scene_name(kind: str) -> str:
    """本地化的场景名。"""
    if kind in SCENE_NAMES:
        return tr(SCENE_NAMES[kind], SCENE_NAMES_EN[kind])
    return str(kind)


@dataclass(frozen=True)
class Item:
    id: str
    label: str
    kind: str
    default: str
    scenes: tuple[str, ...]  # "all" means any scene


ITEMS = (
    Item("logits",    "Logits（罗吉特）", "logits",    "1000", ("all",)),
    Item("darwinium", "达尔文元素",       "darwinium", "1000", ("all",)),
    Item("entropy",   "熵 / 星尘",        "astral",    "1e6",  ("main", "beyond")),
    Item("ideas",     "想法",             "ideas",     "1e6",  ("main",)),
    Item("metabits",  "元比特",           "metabits",  "1e6",  ("main",)),
    Item("knowledge", "知识",             "knowledge", "1e6",  ("main",)),
    Item("mutagen",   "诱变剂",           "mutagen",   "1e6",  ("dino",)),
    Item("fossils",   "化石",             "fossils",   "1e6",  ("dino",)),
    Item("dark",      "暗物质",           "dark",      "1e6",  ("beyond",)),
    Item("event1",    "探索活动货币①",    "event1",    "1e6",  ("event",)),
    Item("event2",    "探索活动货币②",    "event2",    "1e6",  ("event",)),
)
ITEM_BY_ID = {it.id: it for it in ITEMS}
ITEM_INDEX = {it.id: i for i, it in enumerate(ITEMS)}

# 当前场景不可用时的行内提示（与 CE 表一致）
ROW_HINTS = {
    "entropy": "仅主模拟 / 超越可用",
    "ideas": "仅主模拟可用",
    "metabits": "仅主模拟可用",
    "knowledge": "仅主模拟可用",
    "mutagen": "仅中生代山谷可用",
    "fossils": "仅中生代山谷可用",
    "dark": "仅超越可用",
    "event1": "仅探索活动场景可用",
    "event2": "仅探索活动场景可用",
}

ROW_HINTS_EN = {
    "entropy": "Main Simulation / Beyond only",
    "ideas": "Main Simulation only",
    "metabits": "Main Simulation only",
    "knowledge": "Main Simulation only",
    "mutagen": "Mesozoic Valley only",
    "fossils": "Mesozoic Valley only",
    "dark": "Beyond only",
    "event1": "Exploration Event only",
    "event2": "Exploration Event only",
}

ITEM_LABELS_EN = {
    "logits": "Logits",
    "darwinium": "Darwinium",
    "entropy": "Entropy / Stardust",
    "ideas": "Ideas",
    "metabits": "Metabits",
    "knowledge": "Knowledge",
    "mutagen": "Mutagen",
    "fossils": "Fossils",
    "dark": "Dark Matter",
    "event1": "Event Currency 1",
    "event2": "Event Currency 2",
}


def row_hint(item_id: str) -> str:
    """当前场景不可用时的行内提示（本地化）。"""
    return tr(ROW_HINTS.get(item_id, "当前场景不可用"),
              ROW_HINTS_EN.get(item_id, "Unavailable in this scene"))


def item_label(item_id: str) -> str:
    """本地化的货币名称；中文下与 ITEMS 的 label 一致。"""
    it = ITEM_BY_ID.get(item_id)
    zh = it.label if it else str(item_id)
    return tr(zh, ITEM_LABELS_EN.get(item_id, zh))


def item_available(item_id: str, scene: str) -> bool:
    """Return whether an item can be used in the given scene.

    Unknown/other scenes keep every row available (conservative: let the game
    call decide); known scenes restrict items to their scenes tuple.
    """
    item = ITEM_BY_ID.get(item_id)
    if not item:
        return False
    if scene in ("unknown", "other"):
        return True
    return "all" in item.scenes or scene in item.scenes


def parse_amount(text: str):
    """Parse a positive number in decimal or scientific notation.

    Returns (mantissa, exponent, double_value) or raises ValueError.
    """
    s = str(text or "").strip()
    if s.startswith("+"):
        s = s[1:]
    if not s:
        raise ValueError(tr("请输入要增加的数值。", "Enter a value to add."))
    if s.startswith("-"):
        raise ValueError(tr("只能增加，不支持负数。", "Only positive additions are supported."))
    if not re.fullmatch(r"[0-9.eE+-]+", s):
        raise ValueError(tr("数字格式无效，请输入如 1000、1e6、2.5e15 的正数。",
                           "Invalid number; enter a positive value such as 1000, 1e6 or 2.5e15."))
    m = re.fullmatch(r"([0-9.]+)[eE]([+-]?[0-9]+)", s)
    if m:
        mant, exp_str = m.group(1), m.group(2)
    else:
        if "e" in s or "E" in s:
            raise ValueError(tr("科学计数法格式无效，请输入如 1e6 或 2.5e15。",
                           "Invalid scientific notation; e.g. 1e6 or 2.5e15."))
        mant, exp_str = s, "0"
    im = re.fullmatch(r"([0-9]*)\.?([0-9]*)", mant)
    if not im:
        raise ValueError(tr("数字格式无效，请输入如 1000、1e6、2.5e15 的正数。",
                           "Invalid number; enter a positive value such as 1000, 1e6 or 2.5e15."))
    intpart, fracpart = im.group(1), im.group(2)
    digits = intpart + fracpart
    if not any(c.isdigit() for c in digits):
        raise ValueError(tr("数字格式无效，请输入如 1000、1e6、2.5e15 的正数。",
                           "Invalid number; enter a positive value such as 1000, 1e6 or 2.5e15."))
    first = next((i for i, c in enumerate(digits) if c != "0"), None)
    if first is None:
        raise ValueError(tr("数值必须大于 0。", "Value must be greater than 0."))
    try:
        e0 = int(exp_str)
    except ValueError:
        raise ValueError(tr("指数格式无效。", "Invalid exponent."))
    if e0 > 100000 or e0 < -100000:
        raise ValueError(tr("数值过大或过小，无法写入。", "Value too large or too small to write."))
    E = e0 + len(intpart) - first - 1  # first is 0-based; Lua's string.find is 1-based
    rest = digits[first + 1:]
    mantissa = float(digits[first] + ("." + rest if rest else ""))
    try:
        d = float(s)
    except ValueError:
        d = float("nan")
    return mantissa, E, d


def big_add(m1: float, E1: int, m2: float, E2: int):
    if m1 == 0:
        return m2, E2
    if m2 == 0:
        return m1, E1
    if E1 < E2:
        m1, m2 = m2, m1
        E1, E2 = E2, E1
    diff = E1 - E2
    if diff > 11:
        return m1, E1
    m = m1 + m2 / (10 ** diff)
    E = E1
    if m >= 10:
        m /= 10
        E += 1
    return m, E


def format_number(v) -> str:
    if not isinstance(v, (int, float)):
        return "—"
    if math.isnan(v) or math.isinf(v):
        return tr("异常", "invalid")
    if v == 0:
        return "0"
    return f"{v:.5g}"


def format_big(m, E) -> str:
    if not isinstance(m, (int, float)) or not isinstance(E, (int, float)):
        return "—"
    if math.isnan(m) or math.isinf(m) or math.isnan(E):
        return tr("异常", "invalid")
    if m == 0:
        return "0"
    return f"{m:.5g}e{E}"


class TrainerError(RuntimeError):
    pass


class TrainerCore:
    def __init__(self, bridge):
        self.bridge = bridge
        self.ready = False
        self.pid = 0
        self.symbols = None

    # ---------- 连接与符号解析 ----------
    def connect(self):
        self.ready = False
        self.symbols = None
        self.bridge.connect()
        self.pid = self.bridge.pid
        self.resolve_symbols()
        self.ready = True
        return self.pid

    def disconnect(self):
        self.ready = False
        self.symbols = None
        try:
            self.bridge.close()
        except Exception:
            pass

    def _find_class(self, name: str) -> int:
        cls = self.bridge.find_class(name)
        if not cls:
            raise TrainerError(tr("找不到 Mono 类：{name}（游戏可能已更新，或尚未加载完成）",
                                  "Mono class not found: {name} (the game may have updated or is still loading)",
                                  name=name))
        return cls

    def _find_method(self, classname: str, methodname: str, pcount: int, optional: bool = False):
        cls = self.bridge.find_class(classname)
        if cls:
            m = self.bridge.find_method(cls, methodname, pcount)
            if m:
                return m
        if optional:
            return None
        raise TrainerError(tr("找不到 Mono 方法：{cls}.{method}（{n} 参数）",
                                  "Mono method not found: {cls}.{method} ({n} params)",
                                  cls=classname, method=methodname, n=pcount))

    def resolve_symbols(self):
        b = self.bridge
        methods = {
            "modify_logits":    self._find_method("DooberAndLogitsDebugMenuController", "ModifyLogits", 2),
            "get_logits":       self._find_method("DooberAndLogitsDebugMenuController", "GetLogitsCount", 0, True),
            "modify_darwinium": self._find_method("DarwiniumDebugMenuController", "ModifyDarwiniumAmount", 2),
            "get_darwinium":    self._find_method("DarwiniumDebugMenuController", "GetDarwiniumCount", 0, True),
            "give_science":     self._find_method("DebugController", "GiveScience", 1),
            "give_darkmatter":  self._find_method("DebugController", "GiveDarkmatter", 1),
            "is_main":          self._find_method("GameScene", "IsMainSim", 0),
            "is_beyond":        self._find_method("GameScene", "IsBeyond", 0),
            "is_dino":          self._find_method("GameScene", "IsDinosaurSim", 0),
            "is_event":         self._find_method("GameScene", "IsEventScene", 0, True),
            "save_file":        self._find_method("SaveSystem", "WriteSaveFile", 0, True),
            "deep_backup":      self._find_method("SaveSystem", "SaveDeepBackup", 0, True),
            "item_find":        self._find_method("ItemInfo", "FindItem", 1, True),
            "item_get_owned":   self._find_method("ItemInfo", "get_ownedDouble", 0, True),
            "item_set_owned":   self._find_method("ItemInfo", "set_ownedDouble", 1, True),
        }

        calc_cls = self._find_class("Calculator")
        calc_fields = b.enum_fields(calc_cls, static=True, inherited=True)
        inst_field = next((f for f in calc_fields if f["name"] in ("_instance", "instance")), None)
        bank_field = next((f for f in b.enum_fields(calc_cls, static=False, inherited=True)
                           if f["name"] == "_bank"), None)
        if not bank_field:
            raise TrainerError(tr("找不到 Calculator._bank 字段（游戏可能已更新）。",
                              "Calculator._bank field not found (the game may have updated)."))

        static_addr = inst_field["static_addr"] if inst_field else 0
        instance_getter = None
        if not static_addr:
            cur, guard = calc_cls, 0
            while cur and guard < 64 and not instance_getter:
                for name in ("get_instance", "GetInstance", "get_Instance"):
                    instance_getter = b.find_method(cur, name, 0)
                    if instance_getter:
                        break
                cur = b.class_parent(cur)
                guard += 1
        if not static_addr and not instance_getter:
            raise TrainerError(tr("找不到 Calculator 单例入口（_instance 静态字段或 get_instance 方法）。",
                              "Calculator singleton entry not found (_instance static field or get_instance method)."))

        cry_cls = bank_field["type_class"]
        if not cry_cls:
            raise TrainerError(tr("无法获取 Cry 类型。", "Failed to resolve Cry type."))
        cry_fields = {f["name"]: f for f in b.enum_fields(cry_cls, static=False, inherited=False)}
        if "_a" not in cry_fields:
            raise TrainerError(tr("找不到 Cry._a 字段。", "Cry._a field not found."))
        base = cry_fields["_a"]["offset"]

        def rel(name):
            if name not in cry_fields:
                raise TrainerError(tr("找不到 Cry 字段：{name}（游戏可能已更新）",
                                          "Cry field not found: {name} (the game may have updated)", name=name))
            return cry_fields[name]["offset"] - base

        def big_part(prefix):
            parent = cry_fields.get(prefix)
            if not parent:
                raise TrainerError(tr("找不到 Cry 字段：{prefix}", "Cry field not found: {prefix}", prefix=prefix))
            bd_cls = parent["type_class"]
            if bd_cls:
                sub = {f["name"]: f for f in b.enum_fields(bd_cls, static=False, inherited=False)}
                if "mantissa" in sub and "exponent" in sub:
                    sub_base = sub["mantissa"]["offset"]
                    return (parent["offset"] - base + sub["mantissa"]["offset"] - sub_base,
                            parent["offset"] - base + sub["exponent"]["offset"] - sub_base)
            mf, ef = cry_fields.get(prefix + ".mantissa"), cry_fields.get(prefix + ".exponent")
            if mf and ef:
                return mf["offset"] - base, ef["offset"] - base
            raise TrainerError(tr("找不到 BigDouble 的 mantissa/exponent 字段。",
                                  "BigDouble mantissa/exponent fields not found."))

        a_m, a_e = big_part("backingA")
        b_m, b_e = big_part("backingB")
        off = {
            "a_m": a_m, "a_e": a_e, "b_m": b_m, "b_e": b_e,
            "a_cache": rel("_a"), "b_cache": rel("_b"),
            "c": rel("c"), "d": rel("d"), "e": rel("e"),
            "f": rel("f"), "g": rel("g"), "h": rel("h"),
        }
        self.symbols = {
            "methods": methods,
            "instance_addr": static_addr or None,
            "instance_getter": instance_getter,
            "bank_offset": bank_field["offset"],
            "off": off,
        }

    # ---------- 基础 Mono 调用 ----------
    def _invoke(self, method, obj=0, args=None):
        if not method:
            raise TrainerError(tr("内部错误：方法句柄为空。", "Internal error: empty method handle."))
        return self.bridge.invoke(method, obj, args or [])

    def _scene_flag(self, method) -> bool:
        if not method:
            return False
        code, val = self._invoke(method)
        return bool(val) if code in ("B", "I", "D") else False

    def scene_kind(self) -> str:
        if not self.symbols:
            return "unknown"
        m = self.symbols["methods"]
        if m["is_event"] and self._scene_flag(m["is_event"]):
            return "event"
        if self._scene_flag(m["is_dino"]):
            return "dino"
        if self._scene_flag(m["is_beyond"]):
            return "beyond"
        if self._scene_flag(m["is_main"]):
            return "main"
        return "other"

    def scene_text(self) -> str:
        return SCENE_NAMES.get(self.scene_kind(), "其他场景")

    def _read_static_double(self, method):
        if not method:
            return None
        try:
            code, val = self._invoke(method)
            return float(val) if code in ("D", "I") else None
        except Exception:
            return None

    def _read_item_double(self, item_id: str):
        m = self.symbols["methods"]
        if not (m["item_find"] and m["item_get_owned"]):
            return None
        try:
            code, obj = self._invoke(m["item_find"], 0, [("S", item_id)])
            if code != "P" or not obj:
                return None
            vcode, val = self._invoke(m["item_get_owned"], obj)
            return float(val) if vcode in ("D", "I") else None
        except Exception:
            return None

    def _bank_address(self) -> int:
        sym = self.symbols
        if not sym:
            raise TrainerError(tr("尚未解析游戏数据，请先连接游戏。", "Game data not resolved; connect to the game first."))
        inst = 0
        getter_err = None
        if sym["instance_getter"]:
            try:
                code, val = self._invoke(sym["instance_getter"])
                if code == "P" and val:
                    inst = val
            except Exception as e:
                getter_err = e
        if not inst and sym["instance_addr"]:
            import struct
            raw = self.bridge.read(sym["instance_addr"], 8)
            inst = struct.unpack("<Q", raw)[0]
        if not inst:
            raise TrainerError(tr("获取 Calculator 单例失败：{err}", "Failed to get Calculator singleton: {err}",
                                   err=getter_err) if getter_err
                               else tr("游戏中的 Calculator 单例尚未创建（可能还在加载）。",
                                       "Calculator singleton not created yet (the game may still be loading)."))
        return inst + sym["bank_offset"]

    # ---------- 写入逻辑 ----------
    def _update_big(self, b, moff, eoff, cacheoff, m, E, is_set):
        cur_m = self.bridge.read_double(b + moff)
        cur_E = self.bridge.read_int64(b + eoff)
        if math.isnan(cur_m) or math.isinf(cur_m) or cur_m < 0 or not math.isfinite(cur_E):
            raise TrainerError(tr("当前值异常（NaN/∞/负数），未写入。",
                                  "Current value is invalid (NaN/inf/negative); not written."))
        if is_set or cur_m == 0:
            nm, nE = m, E
        else:
            nm, nE = big_add(cur_m, cur_E, m, E)
        if nE > MAX_BIG_EXP:
            raise TrainerError(tr("结果超过本面板上限（约 1e{limit}），未写入。",
                                  "Result exceeds the panel limit (about 1e{limit}); not written.",
                                  limit=MAX_BIG_EXP + 1))
        self.bridge.write_double(b + moff, nm)
        self.bridge.write_int64(b + eoff, nE)
        self.bridge.write_double(b + cacheoff, float("-inf"))
        if (self.bridge.read_int64(b + eoff) != nE or
                self.bridge.read_double(b + moff) != nm):
            raise TrainerError(tr("写入后校验失败。", "Post-write verification failed."))

    def _update_double(self, b, foff, value, is_set):
        cur = self.bridge.read_double(b + foff)
        if math.isnan(cur) or math.isinf(cur):
            raise TrainerError(tr("当前值异常（NaN/∞），未写入。",
                                  "Current value is invalid (NaN/inf); not written."))
        nv = value if is_set else cur + value
        if math.isnan(nv) or math.isinf(nv):
            raise TrainerError(tr("结果超过 double 上限（约 1.8e308），未写入。",
                                  "Result exceeds the double limit (about 1.8e308); not written."))
        self.bridge.write_double(b + foff, nv)
        if self.bridge.read_double(b + foff) != nv:
            raise TrainerError(tr("写入后校验失败。", "Post-write verification failed."))

    def _check_double_room(self, method, value, is_set):
        cur = self._read_static_double(method)
        if cur is not None:
            if math.isnan(cur) or math.isinf(cur) or cur < 0:
                raise TrainerError(tr("当前值异常（NaN/∞/负数），未写入。",
                                  "Current value is invalid (NaN/inf/negative); not written."))
            if not is_set and math.isinf(cur + value):
                raise TrainerError(tr("增加后会超过 double 上限（约 1.8e308），未写入。",
                                  "Adding this would exceed the double limit (about 1.8e308); not written."))

    def execute(self, item_id: str, text: str, is_set: bool = False) -> str:
        if not self.ready or not self.symbols:
            raise TrainerError(tr("尚未连接游戏，请先点「连接 / 重连」。",
                                  "Not connected; click \"Connect / Reconnect\" first."))
        item = ITEM_BY_ID.get(item_id)
        if not item:
            raise TrainerError(tr("未知项目。", "Unknown item."))
        m, E, d = parse_amount(text)
        kind = item.kind
        uses_double = kind in ("logits", "darwinium", "mutagen", "dark", "metabits", "knowledge", "fossils")
        if uses_double:
            if math.isnan(d) or math.isinf(d) or d <= 0 or d > MAX_DOUBLE:
                raise TrainerError(tr("数值超过 double 范围（约 1.8e308）或过小，无法写入。",
                                      "Value is out of double range (about 1.8e308) or too small; not written."))
        else:
            if E > MAX_BIG_EXP:
                raise TrainerError(tr("数值过大：本面板上限约为 1e{limit}（指数最多 {exp}）。",
                                      "Value too large: panel limit is about 1e{limit} (max exponent {exp}).",
                                      limit=MAX_BIG_EXP + 1, exp=MAX_BIG_EXP))
        if is_set and kind in ("mutagen", "dark"):
            raise TrainerError(tr("诱变剂 / 暗物质只支持「增加」，不支持「设为」。",
                                      "Mutagen / Dark Matter only support \"Add\", not \"Set\"."))

        sym = self.symbols
        methods, off = sym["methods"], sym["off"]
        scene = self.scene_kind()
        amount = str(text).strip()
        verb = tr("设为", "Set to") if is_set else tr("增加", "Added")
        bank = None

        def get_bank():
            nonlocal bank
            if bank is None:
                bank = self._bank_address()
            return bank

        if kind == "logits":
            self._check_double_room(methods["get_logits"], d, is_set)
            self._invoke(methods["modify_logits"], 0, [("D", d), ("B", 1 if is_set else 0)])
            return tr("【{label}】已{verb} {amount}。", "[{label}] {verb} {amount}.",
                      label=item_label(item.id), verb=verb, amount=amount)
        if kind == "darwinium":
            self._check_double_room(methods["get_darwinium"], d, is_set)
            self._invoke(methods["modify_darwinium"], 0, [("D", d), ("B", 1 if is_set else 0)])
            return tr("【{label}】已{verb} {amount}。", "[{label}] {verb} {amount}.",
                      label=item_label(item.id), verb=verb, amount=amount)
        if kind == "mutagen":
            if scene != "dino":
                raise TrainerError(tr("诱变剂仅在中生代山谷使用。", "Mutagen can only be used in Mesozoic Valley."))
            self._invoke(methods["give_science"], 0, [("D", d)])
            return tr("【{label}】已增加 {amount}。", "[{label}] Added {amount}.",
                           label=item_label(item.id), amount=amount)
        if kind == "dark":
            if scene != "beyond":
                raise TrainerError(tr("暗物质仅在超越场景使用。", "Dark Matter can only be used in Beyond."))
            self._invoke(methods["give_darkmatter"], 0, [("D", d)])
            return tr("【{label}】已增加 {amount}。", "[{label}] Added {amount}.",
                           label=item_label(item.id), amount=amount)
        if kind == "astral":
            if scene == "main":
                self._update_big(get_bank(), off["a_m"], off["a_e"], off["a_cache"], m, E, is_set)
                return tr("【熵】已{verb} {amount}（主模拟）。", "[Entropy] {verb} {amount} (Main Simulation).",
                               verb=verb, amount=amount)
            if scene == "beyond":
                self._update_big(get_bank(), off["a_m"], off["a_e"], off["a_cache"], m, E, is_set)
                return tr("【星尘】已{verb} {amount}（超越）。", "[Stardust] {verb} {amount} (Beyond).",
                               verb=verb, amount=amount)
            if scene == "event":
                raise TrainerError(tr("探索活动与主模拟共用 Cry.a/b，请改用【探索活动货币①】。",
                                      "Exploration Event shares Cry.a/b with the Main Simulation; use [Event Currency 1] instead."))
            raise TrainerError(tr("熵 / 星尘只能在主模拟或超越界面使用。",
                                      "Entropy / Stardust can only be used in the Main Simulation or Beyond."))
        if kind == "ideas":
            if scene != "main":
                raise TrainerError(tr("想法只在主模拟使用（探索活动请改用【探索活动货币②】）。",
                                      "Ideas are only used in the Main Simulation (use [Event Currency 2] in the Event scene)."))
            self._update_big(get_bank(), off["b_m"], off["b_e"], off["b_cache"], m, E, is_set)
            return tr("【想法】已{verb} {amount}（主模拟）。", "[Ideas] {verb} {amount} (Main Simulation).",
                               verb=verb, amount=amount)
        if kind == "metabits":
            if scene != "main":
                raise TrainerError(tr("元比特只在主模拟使用。", "Metabits are only used in the Main Simulation."))
            self._update_double(get_bank(), off["d"], d, is_set)
            return tr("【元比特】已{verb} {amount}。", "[Metabits] {verb} {amount}.",
                               verb=verb, amount=amount)
        if kind == "knowledge":
            if scene != "main":
                raise TrainerError(tr("知识只在主模拟使用（想法 → 知识）。",
                                      "Knowledge is only used in the Main Simulation (Ideas -> Knowledge)."))
            self._update_double(get_bank(), off["g"], d, is_set)
            return tr("【知识】已{verb} {amount}（bank_g）。", "[Knowledge] {verb} {amount} (bank_g).",
                               verb=verb, amount=amount)
        if kind == "fossils":
            if scene != "dino":
                raise TrainerError(tr("化石仅在中生代山谷使用。", "Fossils can only be used in Mesozoic Valley."))
            self._update_double(get_bank(), off["f"], d, is_set)
            return tr("【化石】已{verb} {amount}。", "[Fossils] {verb} {amount}.",
                               verb=verb, amount=amount)
        if kind in ("event1", "event2"):
            if scene != "event":
                raise TrainerError(tr("只能在探索活动场景使用。", "Can only be used in the Exploration Event scene."))
            if kind == "event1":
                self._update_big(get_bank(), off["a_m"], off["a_e"], off["a_cache"], m, E, is_set)
                return tr("【探索活动货币①】已{verb} {amount}。", "[Event Currency 1] {verb} {amount}.",
                               verb=verb, amount=amount)
            self._update_big(get_bank(), off["b_m"], off["b_e"], off["b_cache"], m, E, is_set)
            return tr("【探索活动货币②】已{verb} {amount}。", "[Event Currency 2] {verb} {amount}.",
                               verb=verb, amount=amount)
        raise TrainerError(tr("未知项目。", "Unknown item."))

    def save_game(self, deep: bool = False) -> str:
        if not self.ready or not self.symbols:
            raise TrainerError(tr("尚未连接游戏。", "Not connected to the game."))
        method = self.symbols["methods"]["deep_backup" if deep else "save_file"]
        if not method:
            raise TrainerError(tr("找不到 SaveSystem 对应方法。", "SaveSystem method not found."))
        self._invoke(method)
        return (tr("已执行深度备份（SaveDeepBackup）。", "Deep backup done (SaveDeepBackup).") if deep
                else tr("已请求立即保存（WriteSaveFile）。", "Save requested (WriteSaveFile)."))

    # ---------- 监视与探测 ----------
    def row_values(self) -> dict[str, str]:
        """Structured current values for the main table (item_id -> text).

        Unavailable items are returned as "—". Returns {} when not connected.
        """
        if not self.ready or not self.symbols:
            return {}
        sym = self.symbols
        methods, off = sym["methods"], sym["off"]
        kind = self.scene_kind()
        values = {it.id: "—" for it in ITEMS}
        values["logits"] = format_number(self._read_static_double(methods["get_logits"]))
        values["darwinium"] = format_number(self._read_static_double(methods["get_darwinium"]))
        b = self._bank_address()
        a_big = format_big(self.bridge.read_double(b + off["a_m"]),
                           self.bridge.read_int64(b + off["a_e"]))
        b_big = format_big(self.bridge.read_double(b + off["b_m"]),
                           self.bridge.read_int64(b + off["b_e"]))
        if kind == "event":
            values["event1"] = a_big
            values["event2"] = b_big
        elif kind == "dino":
            values["mutagen"] = format_number(self.bridge.read_double(b + off["e"]))
            values["fossils"] = format_number(self.bridge.read_double(b + off["f"]))
        elif kind == "beyond":
            values["entropy"] = a_big
            values["dark"] = format_number(self.bridge.read_double(b + off["e"]))
        elif kind == "main":
            values["entropy"] = a_big
            values["ideas"] = b_big
            values["metabits"] = format_number(self.bridge.read_double(b + off["d"]))
            values["knowledge"] = format_number(self.bridge.read_double(b + off["g"]))
        return values

    def probe_data(self) -> dict | None:
        """Structured read-only probe result for the diagnostics table."""
        if not self.ready or not self.symbols:
            return None
        sym = self.symbols
        methods, off = sym["methods"], sym["off"]
        kind = self.scene_kind()
        scene = scene_name(kind)
        a_label = b_label = e_label = tr("场景相关", "Scene-dependent")
        f_label = g_label = tr("未确认", "Unconfirmed")
        if kind == "event":
            a_label, b_label = (tr("活动货币①（stat_currency_event）", "Event Currency 1 (stat_currency_event)"),
                                tr("活动货币②（stat_currency_event_2）", "Event Currency 2 (stat_currency_event_2)"))
        elif kind == "dino":
            a_label, b_label = tr("恐龙场景不更新", "Not updated in Dino scene"), tr("想法（仅主模拟）", "Ideas (Main only)")
            e_label, f_label = (tr("诱变剂结算缓冲（Cry.e）", "Mutagen settlement buffer (Cry.e)"),
                                tr("化石（stat_currency）", "Fossils (stat_currency)"))
        elif kind == "beyond":
            a_label, b_label, e_label = (tr("星尘（stat_stardust）", "Stardust (stat_stardust)"),
                                         tr("超越能量（stat_energy）", "Beyond Energy (stat_energy)"),
                                         tr("暗物质（stat_dark_matter）", "Dark Matter (stat_dark_matter)"))
        elif kind == "main":
            a_label, b_label, e_label, g_label = (tr("熵（stat_entropy）", "Entropy (stat_entropy)"),
                                                  tr("想法（Cry.b）", "Ideas (Cry.b)"),
                                                  tr("知识结算缓冲（非 UI 余额）", "Knowledge settlement buffer (not UI balance)"),
                                                  tr("知识（bank_g）", "Knowledge (bank_g)"))

        def big_str(moff, eoff):
            return format_big(self.bridge.read_double(moff), self.bridge.read_int64(eoff))

        b = self._bank_address()
        slots = [
            {"slot": "0", "name": "backingA", "value": big_str(b + off["a_m"], b + off["a_e"]), "note": a_label},
            {"slot": "1", "name": "backingB", "value": big_str(b + off["b_m"], b + off["b_e"]), "note": b_label},
            {"slot": "2", "name": "c", "value": format_number(self.bridge.read_double(b + off["c"])),
             "note": tr("达尔文元素（推断）", "Darwinium (inferred)")},
            {"slot": "3", "name": "d", "value": format_number(self.bridge.read_double(b + off["d"])),
             "note": tr("元比特（主模拟）", "Metabits (Main)")},
            {"slot": "4", "name": "e", "value": format_number(self.bridge.read_double(b + off["e"])),
             "note": e_label},
            {"slot": "5", "name": "f", "value": format_number(self.bridge.read_double(b + off["f"])),
             "note": f_label},
            {"slot": "6", "name": "g", "value": format_number(self.bridge.read_double(b + off["g"])),
             "note": g_label},
            {"slot": "7", "name": "h", "value": format_number(self.bridge.read_double(b + off["h"])),
             "note": tr("未确认", "Unconfirmed")},
        ]
        kn = self._read_item_double("stat_science")
        import datetime
        ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        return {
            "time": ts,
            "scene": kind,
            "scene_text": scene,
            "logits": format_number(self._read_static_double(methods["get_logits"])),
            "darwinium": format_number(self._read_static_double(methods["get_darwinium"])),
            "science": format_number(kn) if kn is not None else tr("读取失败", "Read failed"),
            "slots": slots,
        }

    def monitor_text(self) -> str:
        if not self.ready or not self.symbols:
            return tr("未连接", "Not connected")
        sym = self.symbols
        methods, off = sym["methods"], sym["off"]
        kind = self.scene_kind()
        scene = scene_name(kind)
        logits = self._read_static_double(methods["get_logits"])
        darwinium = self._read_static_double(methods["get_darwinium"])
        line1 = tr("场景：{scene}  ｜  Logits：{logits}  ｜  达尔文元素：{darwinium}",
                   "Scene: {scene}  |  Logits: {logits}  |  Darwinium: {darwinium}",
                   scene=scene, logits=format_number(logits), darwinium=format_number(darwinium))
        b = self._bank_address()
        a_big = format_big(self.bridge.read_double(b + off["a_m"]), self.bridge.read_int64(b + off["a_e"]))
        b_big = format_big(self.bridge.read_double(b + off["b_m"]), self.bridge.read_int64(b + off["b_e"]))
        if kind == "event":
            line2 = tr("活动货币①：{a}  ｜  活动货币②：{b}", "Event Currency 1: {a}  |  Event Currency 2: {b}",
                       a=a_big, b=b_big)
            line3 = tr("熵 / 想法项已禁用（与主模拟共用 Cry.a/b）",
                       "Entropy / Ideas rows disabled (Cry.a/b shared with the Main Simulation)")
        elif kind == "dino":
            line2 = tr("化石：{f}  ｜  诱变剂缓冲 Cry.e：{e}", "Fossils: {f}  |  Mutagen buffer Cry.e: {e}",
                       f=format_number(self.bridge.read_double(b + off["f"])),
                       e=format_number(self.bridge.read_double(b + off["e"])))
            line3 = ""
        elif kind == "beyond":
            line2 = tr("星尘：{a}  ｜  暗物质：{d}", "Stardust: {a}  |  Dark Matter: {d}",
                       a=a_big, d=format_number(self.bridge.read_double(b + off["e"])))
            line3 = ""
        else:
            line2 = tr("熵：{a}  ｜  想法：{b}  ｜  元比特：{m}", "Entropy: {a}  |  Ideas: {b}  |  Metabits: {m}",
                       a=a_big, b=b_big, m=format_number(self.bridge.read_double(b + off["d"])))
            line3 = tr("知识（bank_g）：{g}", "Knowledge (bank_g): {g}",
                       g=format_number(self.bridge.read_double(b + off["g"])))
        return "\r\n".join([x for x in (line1, line2, line3) if x])

    def probe_lines(self) -> list[str]:
        data = self.probe_data()
        if data is None:
            return [tr("尚未连接游戏。", "Not connected to the game.")]
        lines = [
            tr("[{time}] 场景：{scene}  ｜  只读探测（未写入内存）",
               "[{time}] Scene: {scene}  |  Read-only probe (no memory writes)",
               time=data["time"], scene=data["scene_text"]),
            tr("Logits：{l}  ｜  达尔文元素：{d}", "Logits: {l}  |  Darwinium: {d}",
               l=data["logits"], d=data["darwinium"]),
            tr("ItemInfo[stat_science].owned（累计诱变剂，非知识）：{s}",
               "ItemInfo[stat_science].owned (total mutagen, not knowledge): {s}", s=data["science"]),
        ]
        for row in data["slots"]:
            lines.append(tr("槽位{slot} {name} = {value}  — {note}",
                            "Slot {slot} {name} = {value}  — {note}",
                            slot=row["slot"], name=row["name"], value=row["value"], note=row["note"]))
        return lines

    def is_available(self, item_id: str, scene: str | None = None) -> bool:
        return item_available(item_id, self.scene_kind() if scene is None else scene)

    def label_for(self, item: Item, scene: str) -> str:
        if item.id == "entropy":
            if scene == "beyond":
                return tr("星尘", "Stardust")
            if scene == "event":
                return tr("探索活动货币①", "Event Currency 1")
            return tr("熵", "Entropy")
        return item_label(item.id)

    def visible_items(self, scene: str):
        if scene in ("unknown", "other"):
            return list(ITEMS)
        return [it for it in ITEMS if "all" in it.scenes or scene in it.scenes]
