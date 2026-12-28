"""
trainer_core.py - Business logic for the standalone Cell to Singularity trainer.

Port of trainer.lua on top of MonoBridge. UI-independent and unit-testable with
a mock bridge.
"""
from __future__ import annotations

import math
import re
import struct
import time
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


def save_item_ids(path=None) -> list[str]:
    """从存档二进制中提取候选 ItemInfo ID（英文标识符）。

    存档为 BinaryFormatter 格式，键名以可打印 ASCII 字符串出现；
    这里只做候选提取，真实有效性由 ItemInfo.FindItem 判定。
    """
    p = Path(path) if path is not None else save_file_path()
    try:
        data = p.read_bytes()
    except OSError:
        return []
    found = set(re.findall(rb"\b[a-z][a-z0-9_]{2,}\b", data))
    return sorted(tok.decode("ascii", "ignore") for tok in found)


def rank_bulk_candidates(ids) -> list[str]:
    """把存档候选按「最可能是研究面板节点」优先排序。

    每次 ItemInfo.FindItem 都是一次跨进程反射调用（实机约 10~17ms），
    存档里 ~4000 个字符串含大量成就/统计/普通英文单词；按字母序扫描时，
    真正的研究节点（item_ / d_ / i_）排在很后面，用户会误以为功能卡死。
    排序只影响检查顺序，不改变「category 2/5 + 游戏原生购买力」的判定。
    """
    def rank(sid: str) -> int:
        if sid.startswith(("item_", "d_", "i_")):
            return 0
        if sid.startswith(("a_", "s_", "k_", "ac_", "ab_", "tech_", "constellation_")):
            return 1
        if sid.startswith("ach_"):
            return 3
        return 2
    return sorted(ids, key=lambda s: (rank(s), s))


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


BASE_ITEMS = (
    Item("logits",    "Logits（罗吉特）", "logits",    "1000", ("all",)),
    Item("darwinium", "达尔文元素",       "darwinium", "1000", ("all",)),
    Item("entropy",   "熵",               "entropy",   "1e6",  ("main",)),
    Item("ideas",     "想法",             "ideas",     "1e6",  ("main",)),
    Item("metabits",  "元比特",           "metabits",  "1e6",  ("main",)),
    Item("knowledge", "知识",             "knowledge", "1e6",  ("main",)),
    Item("mutagen",   "诱变剂",           "mutagen",   "1e6",  ("dino",)),
    Item("fossils",   "化石",             "fossils",   "1e6",  ("dino",)),
    Item("stardust",  "星尘",             "stardust",  "1e6",  ("beyond",)),
    Item("dark",      "暗物质",           "dark",      "1e6",  ("beyond",)),
)

# 探索活动货币由服务器下发的 LTEData.currencyCount 决定数量（1~4），
# 槽位固定为 Cry.a / Cry.b / Cry.e / Cry.f，其中后两者是普通 double。
EVENT_CURRENCY_MAX = 4
EVENT_SLOT_KEYS = ("a", "b", "e", "f")
EVENT_ITEM_TEMPLATES = (
    Item("event1", "探索活动货币①", "event1", "1e6", ("event",)),
    Item("event2", "探索活动货币②", "event2", "1e6", ("event",)),
    Item("event3", "探索活动货币③", "event3", "1e6", ("event",)),
    Item("event4", "探索活动货币④", "event4", "1e6", ("event",)),
)
EVENT_ITEM_BY_ID = {it.id: it for it in EVENT_ITEM_TEMPLATES}
# 默认（未连接/未读到活动配置）展示 2 个活动货币，保持旧版 12 行布局。
DEFAULT_EVENT_COUNT = 2
ITEMS = BASE_ITEMS + EVENT_ITEM_TEMPLATES[:DEFAULT_EVENT_COUNT]
ITEM_BY_ID = {it.id: it for it in ITEMS}
ITEM_INDEX = {it.id: i for i, it in enumerate(ITEMS)}
ALL_ITEM_BY_ID = {it.id: it for it in BASE_ITEMS + EVENT_ITEM_TEMPLATES}
ALL_ITEM_IDS = tuple(it.id for it in BASE_ITEMS + EVENT_ITEM_TEMPLATES)


def item_by_id(item_id: str):
    """按 id 取 Item（含尚未启用的 event3/event4 模板）。"""
    return ALL_ITEM_BY_ID.get(item_id)

# 当前场景不可用时的行内提示（与 CE 表一致）
ROW_HINTS = {
    "entropy": "仅主模拟可用",
    "ideas": "仅主模拟可用",
    "metabits": "仅主模拟可用",
    "knowledge": "仅主模拟可用",
    "mutagen": "仅中生代山谷可用",
    "fossils": "仅中生代山谷可用",
    "stardust": "仅超越可用",
    "dark": "仅超越可用",
    "event1": "仅探索活动场景可用",
    "event2": "仅探索活动场景可用",
    "event3": "仅探索活动场景可用",
    "event4": "仅探索活动场景可用",
}

ROW_HINTS_EN = {
    "entropy": "Main Simulation only",
    "ideas": "Main Simulation only",
    "metabits": "Main Simulation only",
    "knowledge": "Main Simulation only",
    "mutagen": "Mesozoic Valley only",
    "fossils": "Mesozoic Valley only",
    "stardust": "Beyond only",
    "dark": "Beyond only",
    "event1": "Exploration Event only",
    "event2": "Exploration Event only",
    "event3": "Exploration Event only",
    "event4": "Exploration Event only",
}

ITEM_LABELS_EN = {
    "logits": "Logits",
    "darwinium": "Darwinium",
    "entropy": "Entropy",
    "ideas": "Ideas",
    "metabits": "Metabits",
    "knowledge": "Knowledge",
    "mutagen": "Mutagen",
    "fossils": "Fossils",
    "stardust": "Stardust",
    "dark": "Dark Matter",
    "event1": "Event Currency 1",
    "event2": "Event Currency 2",
    "event3": "Event Currency 3",
    "event4": "Event Currency 4",
}


def row_hint(item_id: str) -> str:
    """当前场景不可用时的行内提示（本地化）。"""
    return tr(ROW_HINTS.get(item_id, "当前场景不可用"),
              ROW_HINTS_EN.get(item_id, "Unavailable in this scene"))


def item_label(item_id: str) -> str:
    """本地化的货币名称；中文下与 ITEMS 的 label 一致。"""
    it = ALL_ITEM_BY_ID.get(item_id)
    zh = it.label if it else str(item_id)
    return tr(zh, ITEM_LABELS_EN.get(item_id, zh))


def item_available(item_id: str, scene: str) -> bool:
    """Return whether an item can be used in the given scene.

    Unknown/other scenes keep every row available (conservative: let the game
    call decide); known scenes restrict items to their scenes tuple.
    """
    item = ALL_ITEM_BY_ID.get(item_id)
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
    s = f"{v:.5g}"
    if "e" in s:
        mant, exp = s.split("e")
        sign = "-" if exp.startswith("-") else ""
        digits = exp.lstrip("+-").lstrip("0") or "0"
        s = f"{mant}e{sign}{digits}"
    return s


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
        self._event_info = None
        self._event_cfg_ts = 0.0
        self._upgrade_skip_ids: set[str] = set()
        self._card_cache: dict = {}

    # ---------- 连接与符号解析 ----------
    def connect(self):
        self.ready = False
        self.symbols = None
        self._upgrade_skip_ids.clear()
        self._card_cache.clear()
        self.bridge.connect()
        self.pid = self.bridge.pid
        self.resolve_symbols()
        self.ready = True
        return self.pid

    def disconnect(self):
        self.ready = False
        self.symbols = None
        self._event_info = None
        self._event_cfg_ts = 0.0
        self._card_cache.clear()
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
            "save_queue":       self._find_method("SaveSystem", "QueueSave", 0, True),
            "after_buy":        self._find_method("Calculator", "AfterBuy", 0, True),
            "dashboard_refresh": self._find_method("DashboardUI", "RefreshStore", 0, True),
            "item_find":        self._find_method("ItemInfo", "FindItem", 1, True),
            "item_all":         self._find_method("ItemInfo", "get_items", 0, True),
            "item_get_owned":   self._find_method("ItemInfo", "get_ownedDouble", 0, True),
            "item_set_owned":   self._find_method("ItemInfo", "set_ownedDouble", 1, True),
            # Bulk "act like clicking purchase/upgrade" helpers (game-native gating).
            "least_node":       self._find_method("ItemInfo", "FindLeastExpensiveNewRelativeNode", 0, True),
            "item_get_id":      self._find_method("ItemInfo", "GetId", 0, True),
            "item_purchased":   self._find_method("ItemInfo", "get_purchased", 0, True),
            "item_locked":      self._find_method("ItemInfo", "get_locked", 0, True),
            "item_owns_any":    self._find_method("ItemInfo", "get_OwnsAnyAmountOf", 0, True),
            "item_needs_mission": self._find_method("ItemInfo", "NeedsMissionUnlock", 0, True),
            "item_met_dino":    self._find_method("ItemInfo", "MetDinoRankRequirement", 0, True),
            "item_met_beyond":  self._find_method("ItemInfo", "MetBeyondRankRequirement", 0, True),
            "item_met_simscore": self._find_method("ItemInfo", "MetSimScoreRequirement", 0, True),
            "ui_prevent_future": self._find_method("UIItem", "PreventFutureGateUnlock", 0, True),
            "research_get_count": self._find_method("ResearchStore", "GetCount", 0, True),
            "item_ready_rank":  self._find_method("ItemInfo", "IsReadyToRankUp", 0, True),
            "can_afford":       self._find_method("Calculator", "CanPlayerAffordItem", 2, True),
            "buy_item":         self._find_method("Calculator", "BuyItemWithoutCacheRefresh", 2, True),
            "buy_item_bg":      self._find_method("Calculator", "BuyItemBackground", 3, True),
            "upgrade_card":     self._find_method("Calculator", "UpgradeCard", 1, True),
            # 时光流动（Time Flux / Time Warp）：游戏内免费产出跃迁入口。
            # InstantTimeFlux 是 DailyRewards 的静态方法，内部在主线程自行
            # FindObjectOfType<RowTimeWarpBoost>() 并调用 FreeClaim()；方法体不使用
            # 两个参数，不扣费、不查冷却。必须 MINVOKE（Unity 主线程）执行：
            # 从桥接线程直接调用任何 UnityEngine.Object 查找 API 都会使游戏崩溃。
            "time_flux_instant": self._find_method("DailyRewards", "InstantTimeFlux", 2, True),
            "global_boosts":    self._find_method("UpgradeStatsManager", "get_globalBoosts", 0, True),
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
        # ItemInfo.category: 研究面板节点为 2（进化）/ 5（技术），
        # 与 BuyItemBackground 内 UpdateResearchLevel 的判定一致。
        # 同一批实例字段还用于卡片升级的只读预筛（与 IsReadyToRankUp IL 同源）：
        # haveOwnedDouble ? _ownedDouble : Downcast(_bigOwned)，_progress >= cardsNeeded[(int)owned]。
        category_offset = None
        card_offsets: dict[str, int] = {}
        item_cls = self._find_class("ItemInfo")
        if item_cls:
            item_fields = {f["name"]: f for f in b.enum_fields(item_cls, static=False, inherited=True)}
            cat_field = item_fields.get("category")
            if cat_field:
                category_offset = cat_field["offset"]
            for fname in ("_progress", "_ownedDouble", "haveOwnedDouble", "_bigOwned"):
                if fname in item_fields:
                    card_offsets[fname] = item_fields[fname]["offset"]
        # Calculator 静态价格表：cardsNeeded（IsReadyToRankUp 门槛）、science / darkMatter（UpgradeCard 价格）。
        price_tables = {}
        for fname, key in (("cardsNeeded", "cards_needed"),
                           ("science", "science"), ("darkMatter", "dark_matter")):
            pf = next((f for f in calc_fields if f["name"] == fname and f.get("static_addr")), None)
            if pf:
                price_tables[key] = pf["static_addr"]

        # 研究面板 UI 显示列表链路（与 ResearchStore.GetCount / UIEvolutionItem.UpdateView 一致）：
        # GameController.instance -> GameController._researchStore
        #   (等价于 DashboardUI.ResearchStore) -> BaseStore.allItems (List<UIItem>)
        # -> UIItem.itemInfo (ItemInfo)。
        def field_of(cls_name, fname, static=False):
            cls = self.bridge.find_class(cls_name)
            if not cls:
                return None
            return next((f for f in b.enum_fields(cls, static=static, inherited=True)
                         if f["name"] == fname), None)

        calc_cls_for_event = self._find_class("Calculator")
        on_bought_field = (next((f for f in b.enum_fields(calc_cls_for_event, static=True,
                                                         inherited=True)
                                 if f["name"] == "OnItemBought"), None)
                           if calc_cls_for_event else None)
        gc_inst = field_of("GameController", "instance", static=True)
        gc_ui = field_of("GameController", "UI", static=True)
        gc_rs = field_of("GameController", "_researchStore")
        ui_hud = field_of("UIManager", "hud")
        hud_dash = field_of("HudBase", "<Dashboard>k__BackingField")
        dash_rs = field_of("DashboardUI", "<ResearchStore>k__BackingField")
        all_items = field_of("BaseStore", "allItems")
        ui_item_info = field_of("UIItem", "itemInfo")
        ui_can_afford = field_of("UIItem", "canAfford")
        ui_hide_if_owned = field_of("UIItem", "hideIfOwned")
        ui_mission_tab = field_of("UIItem", "inMissionTab")
        unlocked_cached = field_of("ItemInfo", "unlocked_cached")
        display = {
            "gc_instance": gc_inst["static_addr"] if gc_inst else 0,
            "gc_ui": gc_ui["static_addr"] if gc_ui else 0,
            "on_item_bought": on_bought_field["static_addr"] if on_bought_field else 0,
            "gc_research_store": gc_rs["offset"] if gc_rs else None,
            "ui_hud": ui_hud["offset"] if ui_hud else None,
            "hud_dashboard": hud_dash["offset"] if hud_dash else None,
            "dashboard_research_store": dash_rs["offset"] if dash_rs else None,
            "all_items": all_items["offset"] if all_items else None,
            "item_info": ui_item_info["offset"] if ui_item_info else None,
            "can_afford": ui_can_afford["offset"] if ui_can_afford else None,
            "hide_if_owned": ui_hide_if_owned["offset"] if ui_hide_if_owned else None,
            "in_mission_tab": ui_mission_tab["offset"] if ui_mission_tab else None,
            "unlocked_cached": unlocked_cached["offset"] if unlocked_cached else None,
        }

        # 时光流动（Time Flux / Time Warp）：只读静态 bool 锁 timeWarpInProgress，
        # 以及游戏原生时长缓存 UpgradeStatsGlobalBoosts.cachedFluxTimeMultiplier。
        # 不解析也不在桥接线程调用 FindObjectOfType / FreeClaim 等 Unity API；
        # 触发统一走 MINVOKE DailyRewards::InstantTimeFlux（由 Unity 主线程完成
        # FindObjectOfType<RowTimeWarpBoost>() + FreeClaim()），自定义时长通过
        # 临时改写原生缓存并恢复实现。
        flux = {"lock_addr": 0, "cache_off": None, "stamp_off": None}
        row_cls = b.find_class("RowTimeWarpBoost")
        if row_cls:
            for f in b.enum_fields(row_cls, static=True, inherited=True):
                if f["name"] == "timeWarpInProgress":
                    flux["lock_addr"] = f["static_addr"]
                    break
        boosts_cls = b.find_class("UpgradeStatsGlobalBoosts")
        if boosts_cls:
            bfields = {f["name"]: f["offset"] for f in b.enum_fields(boosts_cls, static=False, inherited=True)}
            flux["cache_off"] = bfields.get("cachedFluxTimeMultiplier")
            flux["stamp_off"] = bfields.get("lastUpdateTime_FluxTimeMultiplier")
        self.symbols = {
            "methods": methods,
            "instance_addr": static_addr or None,
            "instance_getter": instance_getter,
            "bank_offset": bank_field["offset"],
            "category_offset": category_offset,
            "card_offsets": card_offsets,
            "price_tables": price_tables,
            "display": display,
            "time_flux": flux,
            "off": off,
            "event_cfg": self._resolve_event_config(),
        }
        self._event_info = None
        self._event_cfg_ts = 0.0

    # ---------- 探索活动货币配置（LTEData） ----------
    def _resolve_event_config(self):
        """解析活动货币配置读取链路：LteServer 单例 -> loadedData -> LTEData。

        链路任一环缺失都返回 None（回退为默认 2 种活动货币），不影响主流程。
        """
        b = self.bridge
        try:
            lte_cls = b.find_class("LteServer")
            if not lte_cls:
                return None
            # LteServer 继承自泛型单例基类，`_instance` 静态字段在父类上。
            inst_addr = 0
            cur, guard = lte_cls, 0
            while cur and guard < 8 and not inst_addr:
                for f in b.enum_fields(cur, static=True, inherited=False):
                    if f["name"] in ("_instance", "instance") and f.get("static_addr"):
                        inst_addr = f["static_addr"]
                        break
                cur = b.class_parent(cur)
                guard += 1
            if not inst_addr:
                return None
            loaded = next((f for f in b.enum_fields(lte_cls, static=False, inherited=True)
                           if f["name"] == "loadedData"), None)
            if not loaded:
                return None
            ltd_cls = loaded.get("type_class") or b.find_class("LTEData")
            if not ltd_cls:
                return None
            ltd_fields = {f["name"]: f for f in b.enum_fields(ltd_cls, static=False, inherited=True)}
            if "currencyCount" not in ltd_fields:
                return None
            currency_offsets = []
            key_offsets = []
            for suffix in ("One", "Two", "Three", "Four"):
                cf = ltd_fields.get("currency" + suffix)
                currency_offsets.append(cf["offset"] if cf else None)
                kf = ltd_fields.get("currency" + suffix + "Key")
                key_offsets.append(kf["offset"] if kf else None)
            sprite_cls = next((ltd_fields["currency" + s].get("type_class")
                               for s in ("One", "Two", "Three", "Four")
                               if "currency" + s in ltd_fields
                               and ltd_fields["currency" + s].get("type_class")), 0)
            get_name = b.find_method(sprite_cls, "get_name", 0) if sprite_cls else 0
            name_field = ltd_fields.get("LTE_Name")
            return {
                "lte_instance_addr": inst_addr,
                "loaded_data_off": loaded["offset"],
                "currency_count_off": ltd_fields["currencyCount"]["offset"],
                "currency_offsets": currency_offsets,
                "key_offsets": key_offsets,
                "lte_name_off": name_field["offset"] if name_field else None,
                "sprite_get_name": get_name or 0,
            }
        except Exception:
            return None

    def _read_mono_string_ptr(self, ptr: int) -> str | None:
        """读取 MonoString*（长度在 +16，UTF-16 在 +20）；无效指针返回 None。"""
        if not ptr or ptr < 0x10000:
            return None
        try:
            head = self.bridge.read(ptr + 16, 4)
            n = struct.unpack("<i", head)[0]
            if n < 0 or n > 128:
                return None
            if n == 0:
                return ""
            raw = self.bridge.read(ptr + 20, n * 2)
            return raw.decode("utf-16-le", errors="replace")
        except Exception:
            return None

    def _read_mono_string_at(self, addr: int) -> str | None:
        try:
            ptr = struct.unpack("<Q", self.bridge.read(addr, 8))[0]
        except Exception:
            return None
        return self._read_mono_string_ptr(ptr)

    def _event_item_label(self, index: int, icon: str, key: str) -> str:
        """生成活动货币显示名：探索活动货币①（EmojiTwo_4）。"""
        n = index + 1
        base_zh = f"探索活动货币{'①②③④'[n - 1]}" if 1 <= n <= 4 else f"探索活动货币{n}"
        base_en = f"Event Currency {n}"
        detail = icon or key
        if detail:
            return tr(f"{base_zh}（{detail}）", f"{base_en} ({detail})")
        return tr(base_zh, base_en)

    def refresh_event_config(self, force: bool = False, min_interval: float = 3.0) -> dict:
        """读取当前活动的货币数量/名称/键（只读、带节流）。

        返回 {"name", "count", "labels", "keys", "source"}；失败时回退默认 2 种。
        """
        import time as _time
        now = _time.monotonic()
        if not force and self._event_info is not None and (now - self._event_cfg_ts) < min_interval:
            return self._event_info
        self._event_cfg_ts = now
        default = {
            "name": "",
            "count": DEFAULT_EVENT_COUNT,
            "labels": {f"event{i + 1}": item_label(f"event{i + 1}")
                       for i in range(DEFAULT_EVENT_COUNT)},
            "keys": {},
            "source": "default",
        }
        cfg = self.symbols.get("event_cfg") if self.symbols else None
        if not self.ready or not cfg or not cfg.get("lte_instance_addr"):
            self._event_info = default
            return default
        try:
            inst = struct.unpack("<Q", self.bridge.read(cfg["lte_instance_addr"], 8))[0]
            ltd = 0
            if inst:
                ltd = struct.unpack("<Q", self.bridge.read(inst + cfg["loaded_data_off"], 8))[0]
            if not ltd:
                self._event_info = default
                return default
            raw_count = struct.unpack("<i", self.bridge.read(ltd + cfg["currency_count_off"], 4))[0]
            count = raw_count if 1 <= raw_count <= EVENT_CURRENCY_MAX else DEFAULT_EVENT_COUNT
            name = (self._read_mono_string_at(ltd + cfg["lte_name_off"])
                    if cfg.get("lte_name_off") is not None else "") or ""
            labels, keys = {}, {}
            get_name = cfg.get("sprite_get_name") or 0
            for i in range(count):
                icon = ""
                coff = cfg["currency_offsets"][i] if i < len(cfg["currency_offsets"]) else None
                if coff is not None and get_name:
                    try:
                        sprite = struct.unpack("<Q", self.bridge.read(ltd + coff, 8))[0]
                        if sprite:
                            code, sptr = self._invoke(get_name, sprite)
                            if code == "P" and sptr:
                                icon = self._read_mono_string_ptr(sptr) or ""
                    except Exception:
                        icon = ""
                key = ""
                koff = cfg["key_offsets"][i] if i < len(cfg["key_offsets"]) else None
                if koff is not None:
                    key = self._read_mono_string_at(ltd + koff) or ""
                iid = f"event{i + 1}"
                labels[iid] = self._event_item_label(i, icon, key)
                keys[iid] = key
            info = {"name": name, "count": count, "labels": labels, "keys": keys, "source": "LTEData"}
        except Exception:
            info = default
        self._event_info = info
        return info

    def event_info(self) -> dict:
        if self._event_info is None:
            return self.refresh_event_config(force=True)
        return self._event_info

    def event_count(self) -> int:
        return int(self.event_info().get("count") or DEFAULT_EVENT_COUNT)

    def active_items(self) -> list[Item]:
        """当前应展示的货币行：基础 10 行 + 按活动配置动态生成的 1~4 个活动货币行。"""
        n = self.event_count()
        return list(BASE_ITEMS) + list(EVENT_ITEM_TEMPLATES[:n])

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
        item = ALL_ITEM_BY_ID.get(item_id)
        if not item:
            raise TrainerError(tr("未知项目。", "Unknown item."))
        m, E, d = parse_amount(text)
        kind = item.kind
        uses_double = kind in ("logits", "darwinium", "mutagen", "dark", "metabits",
                               "knowledge", "fossils", "event3", "event4")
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
        if kind in ("entropy", "stardust"):
            # 熵（主模拟）与星尘（超越）底层同为 Cry.backingA，按场景分别接入。
            want = "main" if kind == "entropy" else "beyond"
            if scene != want:
                if kind == "entropy":
                    raise TrainerError(tr("熵仅在主模拟使用。", "Entropy is only used in the Main Simulation."))
                raise TrainerError(tr("星尘仅在超越场景使用。", "Stardust is only used in Beyond."))
            self._update_big(get_bank(), off["a_m"], off["a_e"], off["a_cache"], m, E, is_set)
            if kind == "entropy":
                return tr("【熵】已{verb} {amount}（主模拟）。", "[Entropy] {verb} {amount} (Main Simulation).",
                               verb=verb, amount=amount)
            return tr("【星尘】已{verb} {amount}（超越）。", "[Stardust] {verb} {amount} (Beyond).",
                           verb=verb, amount=amount)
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
        if kind in ("event1", "event2", "event3", "event4"):
            if scene != "event":
                raise TrainerError(tr("只能在探索活动场景使用。", "Can only be used in the Exploration Event scene."))
            if kind not in {it.id for it in self.active_items()}:
                raise TrainerError(tr("当前活动未启用该货币（共 {n} 种活动货币）。",
                                      "This event currency is not active (event has {n} currencies).",
                                      n=self.event_count()))
            label = self.label_for(item, scene)
            if kind == "event1":
                self._update_big(get_bank(), off["a_m"], off["a_e"], off["a_cache"], m, E, is_set)
            elif kind == "event2":
                self._update_big(get_bank(), off["b_m"], off["b_e"], off["b_cache"], m, E, is_set)
            elif kind == "event3":
                # 活动第 3 种货币：BankGroupUI 事件分支直接显示 Cry.e（double）。
                self._update_double(get_bank(), off["e"], d, is_set)
            else:
                # 活动第 4 种货币：BankGroupUI 事件分支直接显示 Cry.f（double）。
                self._update_double(get_bank(), off["f"], d, is_set)
            return tr("【{label}】已{verb} {amount}。", "[{label}] {verb} {amount}.",
                      label=label, verb=verb, amount=amount)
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

    # ---------- 批量「代替点击」购买 / 升级 ----------
    # 全部依赖游戏原生购买力检查（CanPlayerAffordItem / BuyPrice），
    # 不自行计算价格、不写裸内存。买不起即停，保证总花费 <= 当前货币。

    def _calc_instance(self) -> int:
        """Calculator 单例对象地址（不含 bank 偏移）。"""
        sym = self.symbols
        if not sym:
            raise TrainerError(tr("尚未解析游戏数据，请先连接游戏。", "Game data not resolved; connect first."))
        inst = 0
        if sym["instance_getter"]:
            try:
                code, val = self._invoke(sym["instance_getter"])
                if code == "P" and val:
                    inst = val
            except Exception:
                pass
        if not inst and sym["instance_addr"]:
            import struct
            inst = struct.unpack("<Q", self.bridge.read(sym["instance_addr"], 8))[0]
        if not inst:
            raise TrainerError(tr("获取 Calculator 单例失败。", "Failed to get Calculator singleton."))
        return inst

    def _node_id(self, obj: int) -> str | None:
        """读取 ItemInfo.GetId() 返回的 MonoString（长度在 +16，UTF-16 在 +20）。"""
        m = self.symbols["methods"]["item_get_id"]
        if not m:
            return None
        try:
            code, ptr = self._invoke(m, obj)
            if code != "P" or not ptr:
                return None
            import struct
            raw = self.bridge.read(ptr, 440)
            n = struct.unpack("<i", raw[16:20])[0]
            if 0 < n < 200:
                return raw[20:20 + n * 2].decode("utf-16-le", errors="replace")
        except Exception:
            return None
        return None

    def _can_afford(self, calc: int, obj: int) -> bool:
        """CanPlayerAffordItem(calc, ItemInfo, int amount) — 第三参为 int 数量。"""
        m = self.symbols["methods"]["can_afford"]
        if not m:
            return False
        try:
            code, val = self._invoke(m, calc, [("P", obj), ("I", 1)])
            return code == "B" and bool(val)
        except Exception:
            return False

    def _item_category(self, obj: int) -> int | None:
        """读取 ItemInfo.category（玩家语言无关的分类 id）。"""
        cat_off = self.symbols.get("category_offset") if self.symbols else None
        if cat_off is None or not obj:
            return None
        try:
            return struct.unpack("<i", self.bridge.read(obj + cat_off, 4))[0]
        except Exception:
            return None

    def _enumerate_item_objects(self, categories=(2, 5)) -> dict[str, int]:
        """一次调用 ItemInfo.get_items() 并解析 _items 字典，直接得到研究节点 {id: ItemInfo}。

        这正是研究面板 GameController::PreloadResearchStore 遍历的原始数据源
        （实机约 700~1200 项），无需从存档提取约 4000 个字符串再逐个 FindItem。
        布局（x64 Mono Dictionary<string, ItemInfo>）：字典 +0x18 为 entries
        数组；数组 +0x18 为容量，元素自 +0x20 起，每 24 字节一项
        (hash:int, next:int, key:MonoString*, value:ItemInfo*)。
        先用 1 次 READ 读 category，只对目标分类读 key 字符串，避免无谓开销。
        任何解析异常都返回 {}，由调用方回退到存档候选路径。
        """
        m = (self.symbols or {}).get("methods", {}).get("item_all")
        if not m:
            return {}
        try:
            code, dp = self._invoke(m)
            if code != "P" or not dp:
                return {}
            entries = struct.unpack("<Q", self.bridge.read(dp + 0x18, 8))[0]
            cap = struct.unpack("<i", self.bridge.read(entries + 0x18, 4))[0]
            if not (0 < cap < 20000):
                return {}
            result: dict[str, int] = {}
            batch = 160  # 桥接 READ 单次上限 4096 字节；160*24=3840
            for start in range(0, cap, batch):
                n = min(batch, cap - start)
                raw = self.bridge.read(entries + 0x20 + start * 24, n * 24)
                for i in range(n):
                    _, _, kp, vp = struct.unpack_from("<iiQQ", raw, i * 24)
                    if not (0x100000 < kp < 0x7FFFFFFFFFFF) or not (0x1000 < vp < 0x7FFFFFFFFFFF):
                        continue
                    cat = self._item_category(vp)
                    if cat not in categories:
                        continue
                    slen = struct.unpack("<i", self.bridge.read(kp + 16, 4))[0]
                    if not (0 < slen < 200):
                        continue
                    sid = self.bridge.read(kp + 20, slen * 2).decode("utf-16-le", errors="replace")
                    if sid and sid.isascii() and sid[0].islower():
                        result[sid] = vp
            return result
        except Exception:
            return {}

    def _read_int_array(self, addr: int) -> list[int]:
        """读取 Mono int[]（+0x18 长度，+0x20 起连续 int32），失败返回空列表。"""
        if not addr or not self._ptr_ok(addr):
            return []
        try:
            ptr = struct.unpack("<Q", self.bridge.read(addr, 8))[0]
            length = struct.unpack("<i", self.bridge.read(ptr + 0x18, 4))[0]
            if not (0 < length < 256):
                return []
            return list(struct.unpack(f"<{length}i", self.bridge.read(ptr + 0x20, length * 4)))
        except Exception:
            return []

    def _scan_ready_cards(self) -> dict[str, int] | None:
        """快速只读扫描「已集齐且当前买得起」的卡片，返回 {item_id: ItemInfo*}。

        与 ItemInfo.IsReadyToRankUp + Calculator.UpgradeCard 的 IL 同源，但用
        一次 get_items() 调用 + 批读内存替代 4000 个存档字符串的逐个 FindItem：
          ready = haveOwnedDouble ? _ownedDouble : Downcast(_bigOwned)
                  < cardsNeeded.Length && _progress >= cardsNeeded[(int)ready]
          price = (LteBeyond 场景 ? darkMatter : science)[(int)ready]
                  通过 Calculator.bank.e（Cry.e）扣款
        只读预筛后对少量候选再用原生 IsReadyToRankUp 复核；主模拟限定 category
        2/5，超越不限制分类（原生升级链路同样不区分分类）；价格不足时直接跳过，
        避免自动待命反复触发游戏内「科学不足」弹窗。真正的升级仍由原生
        UpgradeCard 执行。
        缺少所需字段/符号时返回 None，调用方回退到存档候选路径。
        """
        sym = self.symbols or {}
        offs = sym.get("card_offsets") or {}
        tables = sym.get("price_tables") or {}
        m = sym.get("methods") or {}
        if not (m.get("item_all") and m.get("item_ready_rank")
                and all(k in offs for k in ("_progress", "_ownedDouble", "haveOwnedDouble"))
                and tables.get("cards_needed")):
            return None
        try:
            b = self.bridge
            code, dp = self._invoke(m["item_all"])
            if code != "P" or not self._ptr_ok(dp):
                return None
            entries = struct.unpack("<Q", b.read(dp + 0x18, 8))[0]
            cap = struct.unpack("<i", b.read(entries + 0x18, 4))[0]
            if not (0 < cap < 20000):
                return None
            # 字典 entries 是连续的 24B 结构，按 3840B 分块用一次 READS 批读
            # （自动按 12000B 上限拆成约 3 次管道往返，优于逐块 8 次 READ）。
            chunks = [(entries + 0x20 + start * 24, min(160, cap - start) * 24)
                      for start in range(0, cap, 160)]
            pairs: list[tuple[int, int]] = []
            for raw in b.read_many(chunks):
                for i in range(len(raw) // 24):
                    _, _, kp, vp = struct.unpack_from("<iiQQ", raw, i * 24)
                    if self._ptr_ok(kp) and self._ptr_ok(vp):
                        pairs.append((kp, vp))
            if not pairs:
                return {}
            scene = self.scene_kind()
            # 超越场景的原生 IsReadyToRankUp / UpgradeCard 均不按 category 过滤：
            # 实机「系列 I 加强」s_* 卡片为 category 1，beyond_dispatch_* 为 12，
            # 且统一以 darkMatter[owned] 对 Calculator.bank 扣款。故超越不做分类
            # 限制，只靠进度预筛 + 原生复核 + 价格预筛；主模拟仍限定 2/5，避免
            # 误用 science 购买其他类型物品。
            allowed_cats = None if scene == "beyond" else (2, 5)
            price_addr = tables.get("dark_matter") if scene in ("beyond", "event") else tables.get("science")
            price_addr = price_addr or tables.get("science") or tables.get("dark_matter")
            # 静态价格表与需求表在一次连接内不会变化，缓存避免每轮重复读取。
            cache_key = (scene, tables.get("cards_needed"), price_addr)
            cached = self._card_cache
            if cached.get("key") == cache_key:
                cards_needed, prices = cached["needed"], cached["prices"]
            else:
                cards_needed = self._read_int_array(tables["cards_needed"])
                prices = self._read_int_array(price_addr) if price_addr else []
                if cards_needed:
                    self._card_cache = {"key": cache_key, "needed": cards_needed, "prices": prices}
            if not cards_needed:
                return None

            # 第一层：只读 _progress 筛出活跃卡片。实机 1216 个 ItemInfo 中仅约
            # 100 个 progress > 0，避免对其余 90% 的卡片读取名字与 4 个字段。
            progs_all = b.read_many([(vp + offs["_progress"], 8) for _, vp in pairs])
            active: list[tuple[int, int, float]] = []
            for (kp, vp), pb in zip(pairs, progs_all):
                prog = struct.unpack("<d", pb)[0]
                if math.isfinite(prog) and prog > 0:
                    active.append((kp, vp, prog))
            if not active:
                return {}

            # 第二层：只对活跃卡片读名字与所需字段。
            slens = b.read_many([(kp + 16, 4) for kp, _, _ in active])
            lens = [struct.unpack("<i", s)[0] for s in slens]
            name_raws = b.read_many([(kp + 20, l * 2) if 0 < l < 200 else (kp + 20, 2)
                                     for (kp, _, _), l in zip(active, lens)])
            ids = [raw.decode("utf-16-le", errors="replace") if 0 < l < 200 else ""
                   for raw, l in zip(name_raws, lens)]
            vps = [vp for _, vp, _ in active]
            n = len(vps)
            cat_off = sym.get("category_offset")
            read_cat = cat_off is not None and allowed_cats is not None
            reqs = [(vp + offs["_ownedDouble"], 8) for vp in vps]
            reqs += [(vp + offs["haveOwnedDouble"], 1) for vp in vps]
            if read_cat:
                reqs += [(vp + cat_off, 4) for vp in vps]
            blobs = b.read_many(reqs)
            owns, haves = blobs[:n], blobs[n:2*n]
            cats = blobs[2*n:] if read_cat else None
            try:
                bank_e = b.read_double(self._bank_address() + sym["off"]["e"])
                if not math.isfinite(bank_e):
                    bank_e = None
            except Exception:
                bank_e = None

            candidates: list[tuple[str, int]] = []
            uncached: list[tuple[str, int]] = []
            for i, (sid, vp, progress) in enumerate(zip(ids, vps, (a[2] for a in active))):
                if not sid or not sid.isascii() or not sid[0].islower():
                    continue
                if cats is not None and allowed_cats is not None:
                    cat = struct.unpack("<i", cats[i])[0]
                    if cat not in allowed_cats:
                        continue
                if not haves[i][0]:
                    # _ownedDouble 未缓存时交给原生 IsReadyToRankUp 复核
                    if len(uncached) < 128:
                        uncached.append((sid, vp))
                    continue
                owned = struct.unpack("<d", owns[i])[0]
                if not math.isfinite(owned) or owned != int(owned):
                    continue
                need = int(owned)
                if not (0 <= need < len(cards_needed)) or progress < cards_needed[need]:
                    continue
                if bank_e is not None and need < len(prices) and bank_e < prices[need]:
                    continue
                candidates.append((sid, vp))
            candidates.extend(uncached)
            out: dict[str, int] = {}
            for sid, vp in candidates:
                try:
                    rc, ready = self._invoke(m["item_ready_rank"], vp)
                    if rc == "B" and ready:
                        out[sid] = vp
                except Exception:
                    continue
            return out
        except Exception:
            return None

    @staticmethod
    def _ptr_ok(p: int) -> bool:
        return 0x100000 < p < 0x7FFFFFFFFFFF

    @staticmethod
    def _pause(seconds: float, should_stop=None) -> bool:
        """给 Unity 主线程留出刷新帧；返回是否已被用户请求停止。"""
        import time
        end = time.monotonic() + seconds
        while True:
            if should_stop is not None and should_stop():
                return True
            now = time.monotonic()
            if now >= end:
                return False
            time.sleep(min(0.02, end - now))

    def _research_store_address(self) -> int:
        """定位当前 ResearchStore 实例（其 allItems 即研究面板的 UI 显示列表）。"""
        d = (self.symbols or {}).get("display") or {}
        gc = 0
        if d.get("gc_instance"):
            try:
                gc = struct.unpack("<Q", self.bridge.read(d["gc_instance"], 8))[0]
            except Exception:
                gc = 0
        if self._ptr_ok(gc) and d.get("gc_research_store") is not None:
            try:
                rs = struct.unpack("<Q", self.bridge.read(gc + d["gc_research_store"], 8))[0]
                if self._ptr_ok(rs):
                    return rs
            except Exception:
                pass
        # 备用路径：GameController.UI -> UIManager.hud -> HudBase.Dashboard -> DashboardUI.ResearchStore
        if d.get("gc_ui"):
            try:
                ui = struct.unpack("<Q", self.bridge.read(d["gc_ui"], 8))[0]
                if self._ptr_ok(ui) and all(d.get(k) is not None for k in
                                            ("ui_hud", "hud_dashboard", "dashboard_research_store")):
                    hud = struct.unpack("<Q", self.bridge.read(ui + d["ui_hud"], 8))[0]
                    dash = struct.unpack("<Q", self.bridge.read(hud + d["hud_dashboard"], 8))[0]
                    rs = struct.unpack("<Q", self.bridge.read(dash + d["dashboard_research_store"], 8))[0]
                    if self._ptr_ok(rs):
                        return rs
            except Exception:
                pass
        return 0

    def _read_many_safe(self, pairs):
        """优先使用桥接层批量 READS；老DLL不支持时逐条回退。"""
        batch = getattr(self, "_batch_reads", None)
        if batch is None:
            batch = bool(hasattr(self.bridge, "read_many"))
            self._batch_reads = batch
        if batch:
            try:
                return self.bridge.read_many(pairs)
            except Exception:
                self._batch_reads = False  # 老 DLL 无 READS 命令
        return [self.bridge.read(addr, size) for addr, size in pairs]

    def _displayed_research_items(self) -> list[dict]:
        """读取 ResearchStore.allItems（当前研究面板的真实 UI 列表）。

        返回 [{"ui", "item", "can_afford", "hide_if_owned", "in_mission_tab"}]，
        已用 ItemInfo.unlocked_cached 预筛出未锁定节点；无法读取时返回 []。
        通过桥接层批量 READS 把上千次管道往返压到数次。
        """
        d = (self.symbols or {}).get("display") or {}
        if d.get("all_items") is None or d.get("item_info") is None:
            return []
        store = self._research_store_address()
        if not store:
            return []
        try:
            # Mono List<T>：+0x10 _items 数组，+0x18 _size；MonoArray：+0x18 length，+0x20 起元素
            lst = struct.unpack("<Q", self.bridge.read(store + d["all_items"], 8))[0]
            size = struct.unpack("<i", self.bridge.read(lst + 0x18, 4))[0]
            arr = struct.unpack("<Q", self.bridge.read(lst + 0x10, 8))[0]
            cap = struct.unpack("<i", self.bridge.read(arr + 0x18, 4))[0]
            n = min(size, cap)
            if not (0 < n < 20000):
                return []
            ptrs = []
            batch = 400  # 400*8=3200 < 桥接 READ 上限 4096
            for start in range(0, n, batch):
                k = min(batch, n - start)
                ptrs.extend(struct.unpack("<%dQ" % k,
                                          self.bridge.read(arr + 0x20 + start * 8, k * 8)))
            ptrs = [p for p in ptrs if self._ptr_ok(p)]
            if not ptrs:
                return []
            item_blobs = self._read_many_safe([(ui + d["item_info"], 8) for ui in ptrs])
            iis = [struct.unpack("<Q", blob)[0] if len(blob) == 8 else 0
                   for blob in item_blobs]
            pairs = [(ui, item) for ui, item in zip(ptrs, iis) if self._ptr_ok(item)]
            if d.get("unlocked_cached") is not None and pairs:
                ublobs = self._read_many_safe(
                    [(item + d["unlocked_cached"], 1) for _, item in pairs])
                pairs = [(ui, item) for (ui, item), blob in zip(pairs, ublobs)
                         if blob and blob[0]]
            if not pairs:
                return []
            need_flags = all(d.get(k) is not None for k in
                             ("can_afford", "hide_if_owned", "in_mission_tab"))
            fblobs = (self._read_many_safe([(ui + d["can_afford"], 3) for ui, _ in pairs])
                      if need_flags else [b"\x00\x00\x00"] * len(pairs))
            rows = []
            for (ui, item), flag in zip(pairs, fblobs):
                ca, ho, mt = (flag[0], flag[1], flag[2]) if len(flag) == 3 else (0, 0, 0)
                rows.append({"ui": ui, "item": item,
                             "can_afford": bool(ca), "hide_if_owned": bool(ho),
                             "in_mission_tab": bool(mt)})
            return rows
        except Exception:
            return []

    def research_unlockable_count(self):
        """ResearchStore.GetCount()：当前可购买研究节点数；不可用时返回 None。

        自动解锁用它做轻量探针，避免在没有可买节点时反复扫描整个显示列表。
        """
        methods = (self.symbols or {}).get("methods") or {}
        m = methods.get("research_get_count")
        if not m:
            return None
        store = self._research_store_address()
        if not store:
            return None
        try:
            rc, val = self._invoke(m, store)
            if rc in ("I", "B", "D"):
                return int(val)
        except Exception:
            pass
        return None

    def _dashboard_ui_address(self) -> int:
        """定位 DashboardUI 实例（OnItemBought 委托不可用时作为刷新入口）。"""
        d = (self.symbols or {}).get("display") or {}
        if not d.get("gc_ui") or any(d.get(k) is None for k in
                                     ("ui_hud", "hud_dashboard")):
            return 0
        try:
            ui = struct.unpack("<Q", self.bridge.read(d["gc_ui"], 8))[0]
            if not self._ptr_ok(ui):
                return 0
            hud = struct.unpack("<Q", self.bridge.read(ui + d["ui_hud"], 8))[0]
            if not self._ptr_ok(hud):
                return 0
            dash = struct.unpack("<Q", self.bridge.read(hud + d["hud_dashboard"], 8))[0]
            return dash if self._ptr_ok(dash) else 0
        except Exception:
            return 0

    def _main_thread_refresh(self, bought_items, calc=0) -> bool:
        """在 Unity 主线程触发购买后的原生刷新链路。

        BuyItemWithoutCacheRefresh 跳过 Calculator.OnItemBought，以免管道线程
        创建 Unity UI/Mesh 导致崩溃；但 LifeStore 等列表没有 Update，只在
        OnItemBought -> DashboardUI.RefreshStore 时刷新。这里把原生事件委托
        与 Calculator.AfterBuy 投递到 Unity 主线程执行，使科技树与列表同步。
        """
        b = self.bridge
        methods = (self.symbols or {}).get("methods") or {}
        d = (self.symbols or {}).get("display") or {}
        if not hasattr(b, "invoke_main") or not bought_items:
            return False
        ok = False
        delegate_addr = d.get("on_item_bought") or 0
        if delegate_addr:
            try:
                delegate = struct.unpack("<Q", b.read(delegate_addr, 8))[0]
                if self._ptr_ok(delegate):
                    dcls = b.object_class(delegate)
                    invoke_m = b.find_method(dcls, "Invoke", 1) if dcls else 0
                    if invoke_m:
                        # 列表刷新是整体的；大量购买时只投递有限次，避免重复全量重绘。
                        targets = bought_items[:16] if len(bought_items) <= 16 else [bought_items[-1]]
                        for item in targets:
                            b.invoke_main(invoke_m, delegate, [("P", item)])
                        ok = True
            except Exception:
                pass
        if not ok and methods.get("dashboard_refresh"):
            dash = self._dashboard_ui_address()
            if dash:
                try:
                    b.invoke_main(methods["dashboard_refresh"], dash)
                    ok = True
                except Exception:
                    pass
        if methods.get("after_buy") and calc:
            try:
                b.invoke_main(methods["after_buy"], calc)
                ok = True
            except Exception:
                pass
        return ok

    def bulk_unlock(self, candidate_ids=None, limit: int = 200,
                    should_stop=None, on_progress=None) -> dict:
        """自动解锁：只操作当前研究面板（ResearchStore.allItems）中显示且可买的节点。

        每轮重新读取运行时显示列表，并在购买后刷新游戏面板，因此买下前置
        节点后新解锁出来的节点会自动进入下一轮继续购买，无需再次点击；
        直到没有可买节点、达到上限或被手动停止。直接读取运行时 UI 显示
        列表，不再扫描存档候选，也不再遍历全量 ItemInfo._items（后者包含
        大量隐藏/非面板节点，且批量触发 UI 刷新会在 Unity 中导致崩溃）。
        门控与 UIEvolutionItem.UpdateView / ResearchStore.GetCount 一致：
        未锁定、未拥有、无任务/等级/分数门槛、CanPlayerAffordItem 通过。
        购买使用 BuyItemWithoutCacheRefresh（refresh=false），避免在桥接
        线程触发 Unity UI 创建；每轮购买后通过桥接层 MINVOKE 在 Unity 主
        线程重放 OnItemBought / AfterBuy，让 LifeStore 等列表与科技树同步。
        返回 {"count", "names", "reason"}；should_stop / on_progress 为可选
        的协作式取消与进度回调，供界面在后台线程调用。
        """
        methods = self.symbols["methods"] if self.symbols else {}
        buy = methods.get("buy_item")
        if not (buy and methods.get("item_find") and methods.get("can_afford")):
            raise TrainerError(tr("当前游戏版本不支持自动解锁所需方法。",
                                  "This game version lacks the methods required for auto unlock."))
        if self.scene_kind() != "main":
            return {"count": 0, "names": [], "reason": "wrong_scene"}
        calc = self._calc_instance()
        names: list[str] = []
        reason = "done"
        cap = max(1, min(int(limit), 1000))
        # 稳定门控（已拥有/任务/等级/分数、ID）在同一轮操作内不会因购买而改变，
        # 只在首次检查；locked / CanPlayerAffordItem / PreventFutureGateUnlock 每轮复查。
        stable_cache: dict[int, tuple[bool, str]] = {}
        done: set[int] = set()
        first_read = True
        empty_retries = 0
        while len(names) < cap:
            if should_stop is not None and should_stop():
                reason = "stopped"
                break
            rows = self._displayed_research_items()
            if not rows:
                if first_read:
                    return {"count": 0, "names": [], "reason": "no_display"}
                # 购买后游戏主线程可能正在重建面板列表，稍等重试。
                empty_retries += 1
                if empty_retries > 5:
                    reason = "done"
                    break
                if self._pause(0.15, should_stop):
                    reason = "stopped"
                    break
                continue
            first_read = False
            empty_retries = 0
            round_bought: list[int] = []
            eligible = 0
            for row in rows:
                if should_stop is not None and should_stop():
                    reason = "stopped"
                    break
                if len(names) >= cap:
                    reason = "limit"
                    break
                item, ui = row["item"], row["ui"]
                if item in done:
                    continue
                if methods.get("item_locked"):
                    try:
                        lc, locked = self._invoke(methods["item_locked"], item)
                        if lc == "B" and locked and not row["in_mission_tab"]:
                            continue
                    except Exception:
                        continue
                cached = stable_cache.get(item)
                if cached is None:
                    ok = True
                    for key in ("item_purchased", "item_owns_any", "item_needs_mission"):
                        m = methods.get(key)
                        if not m:
                            continue
                        try:
                            rc, val = self._invoke(m, item)
                            if rc == "B" and val:
                                ok = False
                                break
                        except Exception:
                            ok = False
                            break
                    if ok:
                        for key in ("item_met_dino", "item_met_beyond", "item_met_simscore"):
                            m = methods.get(key)
                            if not m:
                                continue
                            try:
                                rc, val = self._invoke(m, item)
                                if rc == "B" and not val:
                                    ok = False
                                    break
                            except Exception:
                                ok = False
                                break
                    sid = (self._node_id(item) or "") if ok else ""
                    cached = (ok, sid)
                    stable_cache[item] = cached
                ok, sid = cached
                if not ok or sid == "item_exploration_hub":
                    continue
                if methods.get("ui_prevent_future"):
                    try:
                        fc, prevent = self._invoke(methods["ui_prevent_future"], ui)
                        if fc == "B" and prevent:
                            continue
                    except Exception:
                        continue
                eligible += 1
                if not self._can_afford(calc, item):
                    continue
                try:
                    self._invoke(buy, calc, [("P", item), ("I", 1)])
                except Exception:
                    continue
                done.add(item)
                names.append(sid)
                round_bought.append(item)
                if on_progress is not None:
                    on_progress(len(names))
                if self._pause(0.02, should_stop):
                    reason = "stopped"
                    break
            if round_bought:
                # 在主线程重放购买事件，让面板刷新并解锁后续节点。
                self._main_thread_refresh(round_bought, calc)
            if reason in ("stopped", "limit"):
                break
            if not round_bought:
                reason = "cannot_afford" if eligible > 0 else "done"
                break
            # 给 Unity 主线程留出刷新时间，下一轮重新读取显示列表，
            # 新解锁出来的节点会自动进入候选，无需再次点击。
            if self._pause(0.12, should_stop):
                reason = "stopped"
                break
        if names and methods.get("save_queue"):
            # 与 Calculator.AfterBuy 一致：把购买入队，等待游戏主线程安全落盘。
            try:
                self._invoke(methods["save_queue"])
            except Exception:
                pass
        return {"count": len(names), "names": names, "reason": reason}

    def bulk_upgrade(self, candidate_ids=None, limit: int = 200, should_stop=None, on_progress=None) -> dict:
        """自动升级卡片：按游戏原生按钮同样的链路调用 ItemInfo.IsReadyToRankUp + Calculator.UpgradeCard。

        candidate_ids 为空/None 时走 _scan_ready_cards() 快速只读路径（一次 get_items
        调用 + 批读内存，避免逐个 FindItem 扫描 4000 个存档字符串）；字段缺失或
        显式传入 candidate_ids 时回退到存档候选 + FindItem 路径。
        注意：卡片升级价格来自 Calculator.science / darkMatter 表，由 UpgradeCard
        内部构造 Cry 并调用 Calculator.BuyPrice（CanPlayerAffordPrice）判定与扣款，
        与研究节点的 Calculator.CanPlayerAffordItem 完全无关；故不能用 _can_afford
        预判，否则会把买得起的卡片误报为「货币不足」。
        UpgradeCard 成功/失败会触发 OnItemBought、音效及「科学不足」UI 弹窗，
        必须通过 Unity 主线程调用（invoke_main），与游戏内点击升级按钮一致。
        返回 {"count", "names", "reason"}。should_stop / on_progress 为可选的
        协作式取消与进度回调，供界面在后台线程调用。
        """
        methods = self.symbols["methods"] if self.symbols else {}
        if not (methods.get("item_find") and methods.get("item_ready_rank")
                and methods.get("upgrade_card")):
            raise TrainerError(tr("当前游戏版本不支持一键升级所需方法。",
                                  "This game version lacks the methods required for bulk upgrade."))
        calc = self._calc_instance()
        b = self.bridge
        invoke_upgrade = getattr(b, "invoke_main", b.invoke)
        fast = self._scan_ready_cards() if not candidate_ids else None
        if fast is not None:
            pairs: list[tuple[str, int]] = sorted(fast.items())
        else:
            def _find_pairs():
                for sid in (candidate_ids or rank_bulk_candidates(save_item_ids())):
                    try:
                        code, obj = self._invoke(methods["item_find"], 0, [("S", sid)])
                    except Exception:
                        continue
                    if code == "P" and obj:
                        yield sid, obj
            pairs = _find_pairs()
        names: list[str] = []
        skipped: list[str] = []
        reason = "no_ready"
        error = ""
        for sid, obj in pairs:
            if sid in self._upgrade_skip_ids:
                continue
            if should_stop is not None and should_stop():
                reason = "stopped"
                break
            if len(names) >= max(1, min(int(limit), 1000)):
                reason = "limit"
                break
            if fast is None:
                try:
                    rc, ready = self._invoke(methods["item_ready_rank"], obj)
                except Exception:
                    continue
                if rc != "B" or not ready:
                    continue
            try:
                uc, upgraded = invoke_upgrade(methods["upgrade_card"], calc, [("P", obj)])
            except Exception as e:
                # 连接级故障必须中止；单张卡片的 Mono 异常则跳过继续处理其他卡片，
                # 既不伪装成「货币不足」，也不让一张异常卡阻断整批升级。
                msg = str(e)
                if any(k in msg for k in ("管道", "超时", "main thread hook unavailable",
                                          "main thread invoke timeout")):
                    reason = "error"
                    error = msg
                    break
                skipped.append(f"{sid}: {msg}")
                # 单张卡片触发 Mono 异常（如 effects 数组为空）通常是游戏数据问题；
                # 本次连接内不再反复尝试，避免自动升级每轮重复抛异常。
                self._upgrade_skip_ids.add(sid)
                continue
            if uc != "B":
                reason = "error"
                error = f"Unexpected UpgradeCard response: {uc}"
                break
            if not upgraded:
                reason = "cannot_afford"
                break
            names.append(sid)
            if on_progress is not None:
                on_progress(len(names))
        if reason == "no_ready" and names:
            reason = "done"
        out = {"count": len(names), "names": names, "reason": reason}
        if skipped:
            out["skipped"] = skipped
            # 单卡 Mono 异常（如 effects 数组为空）是游戏数据问题，已加入本次连接的
            # 跳过集合；不应把整轮改判为 error，否则自动升级会误报「执行失败」
            # 而实际只是这张坏卡不可用。详情通过 skipped/error 交给界面展示。
            if not names and reason == "no_ready":
                error = skipped[0] + (f" (skipped {len(skipped)} items)" if len(skipped) > 1 else "")
        if error:
            out["error"] = error
        return out

    def card_upgradeable_count(self) -> int:
        """轻量只读探针：当前已集齐且买得起、且未被跳过的卡片数量（供自动升级待命）。

        返回 -1 表示快速只读路径不可用，界面仍可启动 bulk_upgrade 走存档回退。
        """
        found = self._scan_ready_cards()
        if found is None:
            return -1
        return sum(1 for sid in found if sid not in self._upgrade_skip_ids)

    # ---------- 时光流动（Time Flux / Time Warp）----------
    def time_flux_in_progress(self) -> bool:
        """只读查询 RowTimeWarpBoost.timeWarpInProgress 静态锁。"""
        tf = self.symbols.get("time_flux") if self.symbols else None
        addr = tf.get("lock_addr") if tf else 0
        if not addr or not self._ptr_ok(addr):
            return False
        try:
            return bool(self.bridge.read(addr, 1)[0])
        except Exception:
            return False

    def time_flux_supported(self) -> bool:
        methods = self.symbols["methods"] if self.symbols else {}
        return bool(methods.get("time_flux_instant"))

    def _flux_hours_context(self, hours: float):
        """临时把原生 FluxTimeMultiplier 缓存设为 hours，返回恢复闭包；不可用返回 None。

        RowTimeWarpBoost.UpdateView 在 FixedUpdate 中把 warpTime 设为
        UpgradeStatsGlobalBoosts.FluxTimeMultiplier，InstantTimeFlux 的 FreeClaim()
        用该 warpTime 计算产出时长。因此只需临时改写这个纯 C# 缓存字段并冻结
        0.25s 重算窗口，等一帧刷新后再触发原生入口，最后恢复原值。
        """
        methods = self.symbols["methods"] if self.symbols else {}
        tf = self.symbols["time_flux"] if self.symbols else {}
        gb_method = methods.get("global_boosts")
        cache_off, stamp_off = tf.get("cache_off"), tf.get("stamp_off")
        if not (gb_method and cache_off is not None and stamp_off is not None):
            return None
        try:
            code, gb = self._invoke(gb_method)
            if code != "P" or not self._ptr_ok(gb):
                return None
            orig_cache = struct.unpack("<d", self.bridge.read(gb + cache_off, 8))[0]
            # stamp 是 float，后 4 字节属于下一个字段；读-改-写 8 字节保持高 4 字节不变。
            orig_stamp8 = self.bridge.read(gb + stamp_off, 8)
            patched = struct.pack("<f", 1e9) + orig_stamp8[4:]
            self.bridge.write_double(gb + cache_off, float(hours))
            self.bridge.cmd(f"WRITE {gb + stamp_off:x} I "
                            f"{int.from_bytes(patched, 'little', signed=True)}")
        except Exception:
            return None

        def restore():
            try:
                self.bridge.write_double(gb + cache_off, orig_cache)
                self.bridge.cmd(f"WRITE {gb + stamp_off:x} I "
                                f"{int.from_bytes(orig_stamp8, 'little', signed=True)}")
            except Exception:
                pass
        return restore

    def trigger_time_flux(self, hours: float = 1.0, wait_timeout: float = 0.5,
                          should_stop=None) -> dict:
        """触发一次游戏内「时光流动」产出跃迁（免冷却、免达尔文ium扣费）。

        hours 为模拟时长（小时，0.1~24，默认 1.0），通过临时改写原生
        UpgradeStatsGlobalBoosts.cachedFluxTimeMultiplier 并等一帧刷新实现；
        触发统一走 MINVOKE DailyRewards::InstantTimeFlux(I:0, P:0)：游戏自己的
        免费奖励入口在 Unity 主线程完成 FindObjectOfType<RowTimeWarpBoost>() +
        FreeClaim()，绝不从桥接线程调用 UnityEngine.Object 查找 API（会卡死/崩溃游戏）。
        方法体不使用两个参数（传占位 I:0 / P:0），会切到 Dashboard 的 Boost 面板，
        并置 timeWarpInProgress、锁 UI 输入/方向；本方法在触发前等待锁清除，避免
        协程重入。超越场景原版隐藏了该入口，强行启用会让原生 PayoutCR 锁住 UI 输入，
        因此明确返回 beyond_unsupported，不触发。
        返回 {"ok", "path", "hours", "reason", "error"}。
        """
        methods = self.symbols["methods"] if self.symbols else {}
        instant = methods.get("time_flux_instant")
        if not instant:
            return {"ok": False, "path": "", "reason": "unsupported"}
        try:
            hours = min(24.0, max(0.1, float(hours)))
        except (TypeError, ValueError):
            hours = 1.0
        end = time.monotonic() + max(0.0, wait_timeout)
        while self.time_flux_in_progress():
            if should_stop is not None and should_stop():
                return {"ok": False, "path": "", "reason": "stopped"}
            if time.monotonic() >= end:
                return {"ok": False, "path": "", "reason": "busy"}
            self._pause(0.15, should_stop)
        if self.scene_kind() == "beyond":
            # 超越场景原版隐藏了时光流动入口；强行激活其 UI 容器会让原生 PayoutCR
            # 在超越场景锁住 UI 输入 / 卡在动画上，因此这里明确拒绝触发。
            return {"ok": False, "path": "", "reason": "beyond_unsupported"}
        restore = None
        hours_applied = False
        if abs(hours - 1.0) > 1e-6:
            restore = self._flux_hours_context(hours)
            if restore is not None:
                self._pause(0.06, should_stop)
                hours_applied = not (should_stop is not None and should_stop())
                if not hours_applied:
                    restore()
                    return {"ok": False, "path": "", "reason": "stopped"}
        invoke_main = getattr(self.bridge, "invoke_main", self.bridge.invoke)
        try:
            code, _ = invoke_main(instant, 0, [("I", 0), ("P", 0)])
            if code in ("V", "P", "B", "I", "D"):
                if self.time_flux_in_progress():
                    out = {"ok": True, "path": "instant",
                           "hours": hours if hours_applied else 1.0,
                           "reason": "started"}
                else:
                    out = {"ok": False, "path": "instant",
                           "hours": hours if hours_applied else 1.0,
                           "reason": "no_effect"}
                if not hours_applied and abs(hours - 1.0) > 1e-6:
                    out["hours_unsupported"] = True
                return out
        except Exception as e:
            msg = str(e)
            if any(k in msg for k in ("管道", "超时", "main thread hook unavailable",
                                      "main thread invoke timeout")):
                raise
            return {"ok": False, "path": "instant", "hours": hours if hours_applied else 1.0,
                    "reason": "error", "error": msg}
        finally:
            if restore is not None:
                restore()
        return {"ok": False, "path": "", "reason": "unsupported"}

    def time_flux_wait_clear(self, timeout: float = 8.0, should_stop=None) -> bool:
        """等待时光流动协程结束并释放 timeWarpInProgress 锁；超时返回 False。"""
        end = time.monotonic() + max(0.0, timeout)
        while self.time_flux_in_progress():
            if should_stop is not None and should_stop():
                return True
            if time.monotonic() >= end:
                return False
            self._pause(0.2, should_stop)
        return True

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
        items = self.active_items()
        event_count = sum(1 for it in items if it.id.startswith("event"))
        values = {it.id: "—" for it in items}
        values["logits"] = format_number(self._read_static_double(methods["get_logits"]))
        values["darwinium"] = format_number(self._read_static_double(methods["get_darwinium"]))
        b = self._bank_address()
        a_big = format_big(self.bridge.read_double(b + off["a_m"]),
                           self.bridge.read_int64(b + off["a_e"]))
        b_big = format_big(self.bridge.read_double(b + off["b_m"]),
                           self.bridge.read_int64(b + off["b_e"]))
        if kind == "event":
            values["event1"] = a_big
            if event_count >= 2:
                values["event2"] = b_big
            if event_count >= 3:
                values["event3"] = format_number(self.bridge.read_double(b + off["e"]))
            if event_count >= 4:
                values["event4"] = format_number(self.bridge.read_double(b + off["f"]))
        elif kind == "dino":
            values["mutagen"] = format_number(self.bridge.read_double(b + off["e"]))
            values["fossils"] = format_number(self.bridge.read_double(b + off["f"]))
        elif kind == "beyond":
            values["stardust"] = a_big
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
            ev = self.event_info()
            labels = ev.get("labels", {})
            count = ev.get("count", DEFAULT_EVENT_COUNT)
            a_label = labels.get("event1") or tr("活动货币①（Cry.a）", "Event Currency 1 (Cry.a)")
            b_label = labels.get("event2") or tr("活动货币②（Cry.b）", "Event Currency 2 (Cry.b)")
            e_label = (labels.get("event3") if count >= 3
                       else tr("活动货币③（当前活动未启用）", "Event Currency 3 (inactive)"))
            f_label = (labels.get("event4") if count >= 4
                       else tr("活动货币④（当前活动未启用）", "Event Currency 4 (inactive)"))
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
            ev = self.event_info()
            labels = ev.get("labels", {})
            count = ev.get("count", DEFAULT_EVENT_COUNT)
            parts = []
            for idx in range(count):
                iid = f"event{idx + 1}"
                lbl = labels.get(iid) or item_label(iid)
                if idx == 0:
                    val = a_big
                elif idx == 1:
                    val = b_big
                elif idx == 2:
                    val = format_number(self.bridge.read_double(b + off["e"]))
                else:
                    val = format_number(self.bridge.read_double(b + off["f"]))
                parts.append(f"{lbl}：{val}")
            line2 = "  ｜  ".join(parts)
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
        # 熵与星尘已拆分为独立行，各行的名称固定；活动货币名随 LTEData 动态变化。
        if item.id.startswith("event"):
            info = self.event_info()
            label = info.get("labels", {}).get(item.id)
            if label:
                return label
        return item_label(item.id)

    def visible_items(self, scene: str):
        items = self.active_items()
        if scene in ("unknown", "other"):
            return items
        return [it for it in items if "all" in it.scenes or scene in it.scenes]
