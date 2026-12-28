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
                          item_label, scene_name, row_hint, save_item_ids,
                          rank_bulk_candidates)


class MockBridge:
    def __init__(self):
        self.pid = 4242
        self.scene = "main"
        self.mem = {}          # addr -> bytes
        self.logits = 100.0
        self.darwinium = 100.0
        self.write_calls = []
        self.invoke_calls = []
        self.main_invokes = []
        self.calls = []
        self.classes = {
            "DooberAndLogitsDebugMenuController": 0x1001,
            "DarwiniumDebugMenuController": 0x1002,
            "DebugController": 0x1003,
            "GameScene": 0x1004,
            "SaveSystem": 0x1005,
            "ItemInfo": 0x1006,
            "Calculator": 0x1007,
            "GameController": 0x1008,
            "UIManager": 0x1009,
            "HudBase": 0x100A,
            "DashboardUI": 0x100B,
            "ResearchStore": 0x100C,
            "BaseStore": 0x100D,
            "UIItem": 0x100E,
            "OnItemBoughtDelegate": 0x100F,
            "DailyRewards": 0x1050,
            "RowTimeWarpBoost": 0x1051,
            "GameObject": 0x1052,
            "UnityEngine.Object": 0x1053,
            "UpgradeStatsManager": 0x1054,
            "UpgradeStatsGlobalBoosts": 0x1055,
            "BoostStore": 0x1056,
            "Transform": 0x1057,
            "AbstractDashboard": 0x1058,
        }
        self.parents = {0x1052: 0x1053}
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
            (0x1006, "FindLeastExpensiveNewRelativeNode", 0): 0x2011,
            (0x1006, "GetId", 0): 0x2012,
            (0x1006, "get_purchased", 0): 0x2013,
            (0x1006, "get_locked", 0): 0x2014,
            (0x1006, "IsReadyToRankUp", 0): 0x2015,
            (0x1007, "CanPlayerAffordItem", 2): 0x2016,
            (0x1007, "BuyItemWithoutCacheRefresh", 2): 0x2017,
            (0x1007, "UpgradeCard", 1): 0x2018,
            (0x1007, "BuyItemBackground", 3): 0x2019,
            (0x1006, "get_items", 0): 0x201A,
            (0x1006, "get_OwnsAnyAmountOf", 0): 0x201B,
            (0x1006, "NeedsMissionUnlock", 0): 0x201C,
            (0x1006, "MetDinoRankRequirement", 0): 0x201D,
            (0x1006, "MetBeyondRankRequirement", 0): 0x201E,
            (0x1006, "MetSimScoreRequirement", 0): 0x201F,
            (0x100E, "PreventFutureGateUnlock", 0): 0x2020,
            (0x100C, "GetCount", 0): 0x2021,
            (0x1005, "QueueSave", 0): 0x2022,
            (0x100F, "Invoke", 1): 0x2023,
            (0x1007, "AfterBuy", 0): 0x2024,
            (0x100B, "RefreshStore", 0): 0x2025,
            (0x1050, "InstantTimeFlux", 2): 0x2050,
            (0x1051, "FreeClaim", 0): 0x2051,
            (0x1053, "FindObjectOfType", 1): 0x2052,
            (0x1054, "get_globalBoosts", 0): 0x2053,
            (0x1052, "SetActive", 1): 0x2054,
            (0x1052, "get_transform", 0): 0x2055,
            (0x1057, "get_parent", 0): 0x2056,
            (0x1057, "get_gameObject", 0): 0x2057,
            (0x1052, "get_activeSelf", 0): 0x2058,
        }
        # Bulk-action simulation state
        self.bulk_nodes = ["node_a", "node_b", "node_c"]  # ascending price
        self.bulk_budget = 2  # can afford 2 research nodes
        self.bulk_bought = []
        self.bulk_refreshes = []
        self.bulk_upgraded = []
        self.bulk_upgrade_unaffordable = False  # UpgradeCard 返回 False 模拟货币不足
        self.bulk_upgrade_error = None  # 非空时模拟桥接异常，不得误报为货币不足
        self.bulk_ready = {"card_x", "card_y"}
        self.bulk_purchased = set()  # ItemInfo.get_purchased == True
        self.flux_instance = 0x700000   # RowTimeWarpBoost component; 0 -> fallback path
        self.flux_calls = []
        self.flux_hours_seen = []
        self.flux_lock = 0
        self.beyond_active = set()
        self.beyond_toggle_calls = []
        self.bulk_locked = set()     # ItemInfo.get_locked == True
        self.bulk_mission = set()    # ItemInfo.NeedsMissionUnlock == True
        self.bulk_categories = {}  # sid -> ItemInfo.category (default 2 = evolution)
        self.bulk_unlock_map = {}  # sid -> [newly unlocked sids] after buying it
        self.item_all_ptr = 0
        self.display_enabled = True
        self.display_nodes = None   # None -> 跟随 bulk_nodes
        self.hidden_nodes = []      # 存档/全量字典里存在、但不在 ResearchStore.allItems 中的节点
        self.calc_fields = [
            {"name": "_instance", "offset": 0, "static_addr": 0x9000, "type_code": 0x12, "type_class": 0x1007},
            {"name": "OnItemBought", "offset": 0x180, "static_addr": 0x10A020, "type_code": 0x12, "type_class": 0x100F},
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
        self.item_fields = [
            {"name": "category", "offset": 0x90, "static_addr": 0, "type_code": 0x0a, "type_class": 0},
            {"name": "unlocked_cached", "offset": 0x543, "static_addr": 0, "type_code": 0x02, "type_class": 0},
        ]
        self.gc_static_fields = [
            {"name": "instance", "offset": 0x100, "static_addr": 0x10A000, "type_code": 0x12, "type_class": 0x1008},
            {"name": "UI", "offset": 0x20, "static_addr": 0x10A010, "type_code": 0x12, "type_class": 0x1009},
        ]
        self.gc_fields = [
            {"name": "_researchStore", "offset": 0x150, "static_addr": 0, "type_code": 0x12, "type_class": 0x100C},
        ]
        self.ui_manager_fields = [
            {"name": "hud", "offset": 0x20, "static_addr": 0, "type_code": 0x12, "type_class": 0x100A},
        ]
        self.hud_base_fields = [
            {"name": "<Dashboard>k__BackingField", "offset": 0x30, "static_addr": 0, "type_code": 0x12, "type_class": 0x100B},
        ]
        self.dashboard_ui_fields = [
            {"name": "<ResearchStore>k__BackingField", "offset": 0x98, "static_addr": 0, "type_code": 0x12, "type_class": 0x100C},
        ]
        self.base_store_fields = [
            {"name": "allItems", "offset": 0x50, "static_addr": 0, "type_code": 0x15, "type_class": 0},
        ]
        self.ui_item_fields = [
            {"name": "itemInfo", "offset": 0x20, "static_addr": 0, "type_code": 0x12, "type_class": 0x1006},
            {"name": "canAfford", "offset": 0x29, "static_addr": 0, "type_code": 0x02, "type_class": 0},
            {"name": "hideIfOwned", "offset": 0x2a, "static_addr": 0, "type_code": 0x02, "type_class": 0},
            {"name": "inMissionTab", "offset": 0x2b, "static_addr": 0, "type_code": 0x02, "type_class": 0},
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
        self.set_mem(0x10B000, 0, 1)   # RowTimeWarpBoost.timeWarpInProgress
        self.set_mem(0x10C000 + 0xc8, 3.0)                       # cachedFluxTimeMultiplier
        self.mem[0x10C000 + 0x9c] = struct.pack("<f", 0.0)       # lastUpdateTime_FluxTimeMultiplier
        self.mem[0x10C000 + 0xa0] = struct.pack("<f", 42.0)      # next field sentinel

    def set_mem(self, addr, value, size=8):
        if isinstance(value, float):
            self.mem[addr] = struct.pack("<d", value)
        else:
            self.mem[addr] = int(value).to_bytes(size, "little", signed=True)

    def cmd(self, text):
        parts = text.split()
        if parts[0] == "WRITE" and parts[2] == "I":
            self.set_mem(int(parts[1], 16), int(parts[3]), 8)
            return ("OK", "")
        raise AssertionError(f"unexpected bridge cmd: {text}")

    def set_display(self):
        """Build a mock ResearchStore.allItems UI display list."""
        sids = self.display_nodes if self.display_nodes is not None else self.bulk_nodes
        self.display_item_sids = {}
        self.set_mem(0x10A000, 0x10A100, 8)   # GameController.instance
        self.set_mem(0x10A010, 0x10A200, 8)   # GameController.UI
        self.set_mem(0x10A020, 0x10A800, 8)   # Calculator.OnItemBought delegate
        self.set_mem(0x10A100 + 0x150, 0x10A300, 8)
        self.set_mem(0x10A200 + 0x20, 0x10A400, 8)
        self.set_mem(0x10A400 + 0x30, 0x10A500, 8)
        self.set_mem(0x10A500 + 0x30, 0x10A900, 8)   # AbstractDashboard.<BoostStore>
        self.set_mem(0x10A900 + 0x28, 0x10A910, 8)   # BoostStore.mainGameBurstContainer
        self.set_mem(0x10A500 + 0x98, 0x10A300, 8)
        self.set_mem(0x10A300 + 0x50, 0x10A600, 8)  # BaseStore.allItems -> List<UIItem>
        self.set_mem(0x10A600 + 0x10, 0x10A700, 8)
        self.set_mem(0x10A600 + 0x18, len(sids), 4)
        self.set_mem(0x10A700 + 0x18, max(1, len(sids)), 4)
        self.mem[0x10A700 + 0x20] = b"".join(
            struct.pack("<Q", 0x10B000 + i * 0x40) for i in range(len(sids)))
        for i, sid in enumerate(sids):
            ui = 0x10B000 + i * 0x40
            item = (0x108000 + self.bulk_nodes.index(sid)
                    if sid in self.bulk_nodes
                    else 0x109000 + i * 0x100)
            self.display_item_sids[item] = sid
            self.set_mem(ui + 0x20, item, 8)
            self.mem[ui + 0x29] = bytes([0, 1, 0])
            self.set_mem(item + 0x543, 0 if sid in self.bulk_locked else 1, 1)

    def read(self, addr, size):
        # ItemInfo.category (offset 0x90) for bulk node objects, served read-only
        obj = addr - 0x90
        if 0x108000 <= obj < 0x108000 + len(self.bulk_nodes):
            sid = self.bulk_nodes[obj - 0x108000]
            return self.bulk_categories.get(sid, 2).to_bytes(4, "little", signed=True)
        return self.mem.get(addr, b"\x00" * size)

    def set_event_data(self, name="money", count=4,
                       icons=("EmojiTwo_4", "EmojiTwo_5", "EmojiTwo_13", "EmojiTwo_14")):
        """模拟 LteServer._instance -> loadedData (LTEData) 的活动货币配置。"""
        self.classes.update({"LteServer": 0x1010, "LTEData": 0x1011, "Sprite": 0x1012})
        self.methods[(0x1012, "get_name", 0)] = 0x2100
        self.lte_static_fields = [
            {"name": "_instance", "offset": 0x10, "static_addr": 0x120000,
             "type_code": 0x12, "type_class": 0x1010},
        ]
        self.lte_fields = [
            {"name": "loadedData", "offset": 0x38, "static_addr": 0,
             "type_code": 0x12, "type_class": 0x1011},
        ]
        fields = [
            {"name": "LTE_Name", "offset": 0x18, "static_addr": 0,
             "type_code": 0x12, "type_class": 0},
            {"name": "currencyCount", "offset": 0xD4, "static_addr": 0,
             "type_code": 0x0a, "type_class": 0},
        ]
        for i, suffix in enumerate(("One", "Two", "Three", "Four")):
            fields.append({"name": "currency" + suffix, "offset": 0x80 + i * 0x10,
                           "static_addr": 0, "type_code": 0x12, "type_class": 0x1012})
            fields.append({"name": "currency" + suffix + "Key", "offset": 0x88 + i * 0x10,
                           "static_addr": 0, "type_code": 0x12, "type_class": 0})
        self.ltd_fields = fields
        lte, ltd = 0x121000, 0x122000
        self.set_mem(0x120000, lte, 8)
        self.set_mem(lte + 0x38, ltd, 8)
        self.set_mem(ltd + 0xD4, count, 4)
        self._put_mono_string(ltd + 0x18, 0x123000, name)
        self.sprite_names = {}
        for i in range(4):
            self.set_mem(ltd + 0x88 + i * 0x10, 0, 8)  # Key（游戏内为空/无效）
            if i < count and i < len(icons):
                saddr = 0x124000 + i * 0x40
                self.set_mem(ltd + 0x80 + i * 0x10, saddr, 8)
                sptr = 0x125000 + i * 0x40
                self._put_mono_string(0, sptr, icons[i])
                self.sprite_names[saddr] = sptr
            else:
                self.set_mem(ltd + 0x80 + i * 0x10, 0, 8)

    def _put_mono_string(self, field_addr, sptr, text):
        if field_addr:
            self.set_mem(field_addr, sptr, 8)
        self.set_mem(sptr + 16, len(text), 4)
        self.mem[sptr + 20] = text.encode("utf-16-le")

    def read_many(self, items):
        return [self.read(addr, size) for addr, size in items]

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
        return self.parents.get(cls, 0)

    def type_object(self, cls):
        return 0x10B100 if cls == 0x1051 else 0

    def find_method(self, cls, name, pcount):
        return self.methods.get((cls, name, pcount), 0)

    def object_class(self, obj):
        if obj == 0x700000:
            return 0x1051
        return 0x100F if obj == 0x10A800 else 0

    def invoke_main(self, method, obj=0, args=None):
        args = args or []
        self.main_invokes.append((method, obj, args))
        if method in (0x2050, 0x2051):  # Time Flux entry
            self.flux_calls.append((method, obj, args))
            self.flux_hours_seen.append(struct.unpack("<d", self.mem[0x10C000 + 0xc8])[0])
            self.set_mem(0x10B000, 1, 1)
            return ("V", None)
        if method == 0x2054:  # UnityEngine.GameObject::SetActive
            active = bool(args[0][1])
            self.beyond_toggle_calls.append((obj, active))
            if active:
                self.beyond_active.add(obj)
            else:
                self.beyond_active.discard(obj)
            return ("V", None)
        if method == 0x2058:  # get_activeSelf
            return ("B", obj in self.beyond_active)
        if method == 0x2055:  # get_transform
            return ("P", 0x10A920 if obj == 0x10A910 else 0x10A950)
        if method == 0x2056:  # Transform::get_parent
            return ("P", 0x10A930 if obj == 0x10A920 else 0)
        if method == 0x2057:  # Transform::get_gameObject
            return ("P", 0x10A940 if obj == 0x10A930 else 0)
        if method == 0x2018:  # UpgradeCard 需要真实 bool 返回
            if self.bulk_upgrade_error:
                err, self.bulk_upgrade_error = self.bulk_upgrade_error, None
                raise RuntimeError(err)
            return self.invoke(method, obj, args)
        return ("V", None)

    def enum_fields(self, cls, static=False, inherited=False):
        if cls == 0x1007:
            return [f for f in self.calc_fields if bool(f["static_addr"]) == static]
        if cls == 0x1010:
            return self.lte_static_fields if static else self.lte_fields
        if cls == 0x1011:
            return getattr(self, "ltd_fields", [])
        if cls == 0x1006:
            return self.item_fields
        if cls in (0x1008, 0x1009, 0x100A, 0x100B, 0x100D, 0x100E) and not self.display_enabled:
            return []
        if cls == 0x1008:
            return self.gc_static_fields if static else self.gc_fields
        if cls == 0x1009:
            return self.ui_manager_fields
        if cls == 0x100A:
            return self.hud_base_fields
        if cls == 0x100B:
            return self.dashboard_ui_fields
        if cls == 0x100D:
            return self.base_store_fields
        if cls == 0x100E:
            return self.ui_item_fields
        if cls == 0x1051 and static:
            return [{"name": "timeWarpInProgress", "offset": 0, "static_addr": 0x10B000,
                     "type_code": 0x02, "type_class": 0}]
        if cls == 0x1055 and not static:
            return [{"name": "lastUpdateTime_FluxTimeMultiplier", "offset": 0x9c,
                     "static_addr": 0, "type_code": 0x0d, "type_class": 0},
                    {"name": "cachedFluxTimeMultiplier", "offset": 0xc8,
                     "static_addr": 0, "type_code": 0x0d, "type_class": 0}]
        if cls == 0x1058 and not static:
            return [{"name": "<BoostStore>k__BackingField", "offset": 0x30,
                     "static_addr": 0, "type_code": 0x12, "type_class": 0x1056}]
        if cls == 0x1056 and not static:
            return [{"name": "mainGameBurstContainer", "offset": 0x28,
                     "static_addr": 0, "type_code": 0x12, "type_class": 0x1052}]
        if cls == 0x3000:
            return self.cry_fields
        if cls == 0x4000:
            return self.bd_fields
        return []

    def _sid_of(self, obj):
        if hasattr(self, "display_item_sids") and obj in self.display_item_sids:
            return self.display_item_sids[obj]
        idx = obj - 0x108000
        if 0 <= idx < len(self.bulk_nodes):
            return self.bulk_nodes[idx]
        return getattr(self, "_last_find_id", None)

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
            sid = args[0][1]
            if sid == "stat_science":
                return ("P", 0x7777)
            self._last_find_id = sid
            if sid in self.bulk_ready:
                return ("P", 0x7800)
            if sid in self.bulk_nodes:
                return ("P", 0x108000 + self.bulk_nodes.index(sid))
            return ("P", 0)
        if method == 0x2052:  # UnityEngine.Object.FindObjectOfType(System.Type)
            return ("P", self.flux_instance)
        if method == 0x2053:  # UpgradeStatsManager.get_globalBoosts()
            return ("P", 0x10C000)
        if method == 0x200E:
            return ("D", self.item_science)
        if method == 0x200F:
            self.item_science = args[0][1]
            return ("V", None)
        if method == 0x2010:
            return ("P", self.bank - 0x40)
        if method == 0x2011:  # FindLeastExpensiveNewRelativeNode
            remaining = [n for n in self.bulk_nodes if n not in self.bulk_bought]
            return ("P", 0x108000 + self.bulk_nodes.index(remaining[0])) if remaining else ("P", 0)
        if method == 0x2012:  # GetId
            name = self._sid_of(obj) or "unknown"
            enc = name.encode("utf-16-le")
            self.mem[0x9100] = b"\x00" * 16 + struct.pack("<i", len(name)) + enc + b"\x00" * 440
            return ("P", 0x9100)
        if method in (0x2013, 0x201B):  # get_purchased / get_OwnsAnyAmountOf
            sid = self._sid_of(obj)
            return ("B", sid in self.bulk_purchased)
        if method == 0x2014:  # get_locked
            return ("B", self._sid_of(obj) in self.bulk_locked)
        if method == 0x2015:  # IsReadyToRankUp
            return ("B", obj == 0x7800 or self._sid_of(obj) in self.bulk_ready)
        if method == 0x2016:  # CanPlayerAffordItem (also respects purchased cap)
            sid = self._sid_of(args[0][1])
            return ("B", sid not in self.bulk_bought and sid not in self.bulk_purchased
                    and len(self.bulk_bought) < self.bulk_budget)
        if method in (0x2017, 0x2019):  # BuyItemWithoutCacheRefresh / BuyItemBackground
            name = self._sid_of(args[0][1]) or "?"
            self.bulk_bought.append(name)
            self.bulk_refreshes.append(args[2][1] if method == 0x2019 else 0)
            newly = self.bulk_unlock_map.get(name)
            if newly:
                cur = list(self.display_nodes if self.display_nodes is not None else self.bulk_nodes)
                for sid in newly:
                    if sid not in cur:
                        cur.append(sid)
                self.display_nodes = cur
                self.set_display()
            return ("V", None)
        if method == 0x2018:  # UpgradeCard -> bool (game-native affordability + purchase)
            self.bulk_upgraded.append(getattr(self, "_last_find_id", "?"))
            return ("B", not self.bulk_upgrade_unaffordable)
        if method == 0x201A:  # ItemInfo.get_items
            return ("P", self.item_all_ptr)
        if method == 0x201C:  # NeedsMissionUnlock
            return ("B", self._sid_of(obj) in self.bulk_mission)
        if method in (0x201D, 0x201E, 0x201F):  # Met*Requirement
            return ("B", True)
        if method == 0x2020:  # UIItem.PreventFutureGateUnlock
            return ("B", False)
        if method == 0x2021:  # ResearchStore.GetCount
            sids = self.display_nodes if self.display_nodes is not None else self.bulk_nodes
            cnt = 0
            for sid in sids:
                if (sid in self.bulk_locked or sid in self.bulk_purchased
                        or sid in self.bulk_mission or sid in self.bulk_bought):
                    continue
                if len(self.bulk_bought) < self.bulk_budget:
                    cnt += 1
            return ("I", cnt)
        if method == 0x2022:  # SaveSystem.QueueSave
            self.saved.append("queue")
            return ("V", None)
        if method == 0x2100:  # Sprite.get_name
            return ("P", getattr(self, "sprite_names", {}).get(obj, 0))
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
                         "fossils", "stardust", "dark", "event1", "event2",
                         "event3", "event4"}, "row hints keys")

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

# --- 探索活动货币动态配置（LTEData.currencyCount / 图标名） ---
check(t.symbols["event_cfg"] is None and t.event_count() == 2,
      "default event config should fall back to 2")
b.set_event_data("money", 4, ["EmojiTwo_4", "EmojiTwo_5", "EmojiTwo_13", "EmojiTwo_14"])
t.resolve_symbols()
check(t.symbols["event_cfg"] is not None, "event_cfg should resolve")
info = t.refresh_event_config(force=True)
check(info["source"] == "LTEData" and info["count"] == 4 and info["name"] == "money",
      f"event info: {info}")
check(info["labels"]["event1"] == "探索活动货币①（EmojiTwo_4）", info["labels"])
check(info["labels"]["event3"] == "探索活动货币③（EmojiTwo_13）", info["labels"])
check(info["labels"]["event4"] == "探索活动货币④（EmojiTwo_14）", info["labels"])
check([it.id for it in t.active_items()] == [it.id for it in ITEMS] + ["event3", "event4"],
      "active_items should include event3/event4")
b.scene = "event"
vals = t.row_values()
for iid in ("event1", "event2", "event3", "event4"):
    check(vals.get(iid) not in (None, "—", ""), f"event value missing for {iid}: {vals.get(iid)}")
b.set_mem(b.bank + 0x40, 100.0)
b.set_mem(b.bank + 0x48, 200.0)
msg = t.execute("event3", "10")
check("探索活动货币③" in msg and abs(b.read_double(b.bank + 0x40) - 110.0) < 1e-9,
      f"event3 -> Cry.e failed: {msg}")
t.execute("event4", "10", True)
check(abs(b.read_double(b.bank + 0x48) - 10.0) < 1e-9, "event4 -> Cry.f set failed")
data = t.probe_data()
e_row, f_row = data["slots"][4], data["slots"][5]
check("EmojiTwo_13" in e_row["note"] and "EmojiTwo_14" in f_row["note"],
      f"probe event notes: {e_row['note']} / {f_row['note']}")
mon = t.monitor_text()
check("EmojiTwo_13" in mon and "EmojiTwo_14" in mon, f"monitor 4 events: {mon}")
# 切换为 2 货币活动：行集合收缩，event3/event4 被拒绝
b.set_event_data("import", 2, ["IconA", "IconB"])
info = t.refresh_event_config(force=True)
check(info["count"] == 2 and info["name"] == "import", f"event 2 config: {info}")
check([it.id for it in t.active_items()] == [it.id for it in ITEMS], "active_items 2")
try:
    t.execute("event3", "1")
    raise AssertionError("event3 should reject when currencyCount=2")
except TrainerError:
    pass
# 活动链路缺失时回退默认 2 种
del b.classes["LteServer"]
t.resolve_symbols()
check(t.symbols["event_cfg"] is None and t.event_count() == 2, "missing LteServer fallback")
b.scene = "main"
print("EVENT CONFIG OK")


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

# --- 一键解锁 / 一键升级（只买当前 ResearchStore.allItems 显示列表，游戏原生门控） ---
b.scene = "main"
b.bulk_nodes = ["node_a", "node_b", "node_c"]
b.bulk_budget = 2
b.bulk_bought = []
b.bulk_refreshes = []
b.set_display()
res = t.bulk_unlock(["node_a", "node_b", "node_c"], limit=50)
check(res["count"] == 2 and res["names"] == ["node_a", "node_b"], f"bulk_unlock: {res}")
check(res["reason"] == "cannot_afford", f"bulk_unlock reason: {res}")
check(b.bulk_bought == ["node_a", "node_b"], "bulk_unlock bought affordable")
check(b.bulk_refreshes == [0, 0],
      f"bulk_unlock must not trigger UI refresh from bridge thread: {b.bulk_refreshes}")
check([m for m, o, a in b.main_invokes if m == 0x2023] == [0x2023, 0x2023],
      f"bulk_unlock must replay OnItemBought on main thread: {b.main_invokes}")
check([m for m, o, a in b.main_invokes if m == 0x2024] == [0x2024],
      f"bulk_unlock must replay AfterBuy on main thread: {b.main_invokes}")

# 自动连锁解锁：买下节点后新解锁出的显示节点在下一轮自动继续购买，无需再次调用
b.bulk_nodes = ["node_a", "node_b", "node_c"]
b.bulk_budget = 10
b.bulk_bought = []
b.bulk_refreshes = []
b.main_invokes = []
b.bulk_unlock_map = {"node_a": ["node_b", "node_c"]}
b.display_nodes = ["node_a"]
b.set_display()
res = t.bulk_unlock(limit=50)
check(res["count"] == 3 and res["names"] == ["node_a", "node_b", "node_c"],
      f"cascade bulk_unlock: {res}")
check(res["reason"] == "done", f"cascade reason: {res}")
check(b.bulk_bought == ["node_a", "node_b", "node_c"],
      f"cascade bought: {b.bulk_bought}")
check([m for m, o, a in b.main_invokes if m == 0x2024] == [0x2024, 0x2024],
      f"cascade refreshes each purchase round: {b.main_invokes}")
b.bulk_unlock_map = {}
b.display_nodes = None
b.bulk_bought = []
b.main_invokes = []
b.bulk_budget = 2
b.set_display()

# 只买研究面板显示列表中的节点；存档/全量字典里的隐藏节点一律不碰
b.bulk_bought = []
b.bulk_refreshes = []
b.bulk_budget = 10
b.bulk_nodes = ["node_a", "node_b", "hidden_x", "hidden_y"]
b.display_nodes = ["node_a", "node_b"]
b.set_display()
res = t.bulk_unlock(["node_a", "node_b", "hidden_x", "hidden_y"], limit=50)
check(res["count"] == 2 and res["names"] == ["node_a", "node_b"],
      f"display-only bulk_unlock: {res}")
check(b.bulk_bought == ["node_a", "node_b"], f"hidden nodes bought: {b.bulk_bought}")
b.display_nodes = None
b.bulk_budget = 2

# 非主模拟场景不执行一键解锁
b.scene = "dino"
res = t.bulk_unlock(["node_a"], limit=50)
check(res["count"] == 0 and res["reason"] == "wrong_scene", f"bulk_unlock scene gate: {res}")
b.scene = "main"

# 显示列表不可用时不回退到存档/全量字典
b.bulk_bought = []
b.display_enabled = False
t.resolve_symbols()
res = t.bulk_unlock(["node_a", "node_b"], limit=50)
check(res["count"] == 0 and res["reason"] == "no_display", f"no_display gate: {res}")
b.display_enabled = True
t.resolve_symbols()
b.set_display()

b.bulk_bought = []
b.bulk_ready = {"card_x", "card_y"}
b.bulk_upgraded = []
res = t.bulk_upgrade(["card_x", "other", "card_y"], limit=50)
check(res["count"] == 2 and res["names"] == ["card_x", "card_y"], f"bulk_upgrade: {res}")
check(b.bulk_upgraded == ["card_x", "card_y"], "bulk_upgrade only ready cards")
check([m for m, _, _ in b.main_invokes if m == 0x2018] == [0x2018, 0x2018],
      f"UpgradeCard must run on Unity main thread: {b.main_invokes}")

# 回归：卡片升级不走研究节点的 CanPlayerAffordItem；即使它返回 False，
# 只要 IsReadyToRankUp + UpgradeCard 为真就应升级成功
b.main_invokes = []
b.bulk_budget = 0
b.bulk_ready = {"card_x"}
b.bulk_upgraded = []
b.bulk_upgrade_unaffordable = False
res = t.bulk_upgrade(["card_x"])
check(res["count"] == 1 and res["reason"] == "done", f"bulk_upgrade ignores CanPlayerAffordItem: {res}")
check([m for m, _, _ in b.main_invokes] == [0x2018], f"UpgradeCard on main thread: {b.main_invokes}")
b.bulk_upgrade_unaffordable = True
b.bulk_upgraded = []
res = t.bulk_upgrade(["card_x"])
check(res["count"] == 0 and res["reason"] == "cannot_afford", f"bulk_upgrade affordability: {res}")
b.bulk_ready = set()
res = t.bulk_upgrade(["card_x"])
check(res["count"] == 0 and res["reason"] == "no_ready", f"bulk_upgrade no_ready: {res}")
b.bulk_ready = {"card_x"}
b.bulk_upgrade_error = "main thread hook unavailable"
res = t.bulk_upgrade(["card_x"])
check(res["count"] == 0 and res["reason"] == "error"
      and res.get("error") == "main thread hook unavailable",
      f"bridge exception must not be reported as cannot_afford: {res}")
b.bulk_ready = {"card_x", "card_y"}
b.bulk_upgrade_unaffordable = False
b.bulk_upgrade_error = "mono exception: System.IndexOutOfRangeException"
b.bulk_upgraded = []
res = t.bulk_upgrade(["card_x", "card_y"])
check(res["count"] == 1 and res["names"] == ["card_y"]
      and len(res.get("skipped", [])) == 1,
      f"single-card mono exception must skip and continue: {res}")
check("card_x" in t._upgrade_skip_ids, "mono-exception card must be skipped on later auto rounds")

# 全部候选都是单卡游戏数据异常时，不应误报整轮「执行失败」；保留详情供界面显示，
# 且待命探针必须排除已跳过卡片，避免下一轮反复启动同一张坏卡。
t._upgrade_skip_ids.clear()
b.bulk_ready = {"card_x"}
b.bulk_upgrade_error = "mono exception: System.IndexOutOfRangeException"
b.bulk_upgraded = []
res = t.bulk_upgrade(["card_x"])
check(res["count"] == 0 and res["reason"] == "no_ready" and "card_x" in res.get("error", ""),
      f"all-bad-card round must stay no_ready with detail: {res}")
_old_scan = t._scan_ready_cards
t._scan_ready_cards = lambda: {"card_x": 1, "card_y": 2}
check(t.card_upgradeable_count() == 1, "card_upgradeable_count must exclude skipped cards")
t._scan_ready_cards = _old_scan
t._upgrade_skip_ids.clear()

b.bulk_upgrade_error = None
b.bulk_budget = 2
b.bulk_upgrade_unaffordable = False
b.bulk_ready = {"card_x", "card_y"}

# 协作式停止 / 进度回调（供界面后台线程使用）
b.bulk_bought = []
b.bulk_budget = 10
progress = []
res = t.bulk_unlock(limit=50,
                    should_stop=lambda: len(progress) >= 1,
                    on_progress=lambda n: progress.append(n))
check(res["count"] == 1 and res["reason"] == "stopped", f"bulk_unlock stop: {res}")
check(progress == [1], f"bulk_unlock progress: {progress}")

# 候选排序：研究节点前缀优先，成就/无关字符串靠后（保留给诊断工具）
ranked = rank_bulk_candidates(["ach_foo", "zzz", "i_bio", "d_dino", "item_x", "a_ability"])
check(ranked[:3] == ["d_dino", "i_bio", "item_x"] and ranked[-1] == "ach_foo",
      f"rank_bulk_candidates: {ranked}")

# 已拥有/锁定/任务门槛节点不重复购买，且不调用 FindItem
b.bulk_nodes = ["node_a", "node_b", "node_c", "node_p"]
b.bulk_purchased = {"node_a"}
b.bulk_locked = {"node_c"}
b.bulk_mission = {"node_p"}
b.bulk_budget = 10
b.bulk_bought = []
b.invoke_calls = []
b.set_display()
res = t.bulk_unlock(limit=50)
check(res["names"] == ["node_b"], f"purchased/locked/mission gate: {res}")
check(not [a for m, o, a in b.invoke_calls if m == 0x200D],
      "display path must not call FindItem")
b.bulk_purchased = set()
b.bulk_locked = set()
b.bulk_mission = set()
b.display_nodes = None
b.bulk_nodes = ["node_a", "node_b", "node_c"]
b.bulk_budget = 2
b.set_display()

# 直接读运行时 ItemInfo._items（get_items）诊断接口
b.methods[(0x1006, "get_items", 0)] = 0x201A
t.resolve_symbols()
b.bulk_nodes = ["node_a", "node_b", "ach_ignore"]
b.bulk_categories = {"node_a": 2, "node_b": 5, "ach_ignore": 7}
b.set_display()
dict_ptr, entries = 0x100000, 0x101000
b.set_mem(dict_ptr + 0x18, entries, 8)
b.set_mem(entries + 0x18, 3, 4)
b.mem[entries + 0x20] = b"".join(
    struct.pack("<iiQQ", 0, -1, 0x102000 + i * 0x100, 0x108000 + i)
    for i in range(len(b.bulk_nodes)))
for i, sid in enumerate(b.bulk_nodes):
    kp = 0x102000 + i * 0x100
    enc = sid.encode("utf-16-le")
    b.mem[kp + 16] = struct.pack("<i", len(sid))
    b.mem[kp + 20] = enc
b.item_all_ptr = dict_ptr
live = t._enumerate_item_objects()
check(live == {"node_a": 0x108000, "node_b": 0x108001},
      f"_enumerate_item_objects: {live}")
b.methods.pop((0x1006, "get_items", 0))
t.resolve_symbols()
b.item_all_ptr = 0
b.bulk_categories = {}
b.bulk_nodes = ["node_a", "node_b", "node_c"]
b.bulk_budget = 2
b.set_display()

# --- 卡片快速只读预筛（_scan_ready_cards / bulk_upgrade(None) 不逐个 FindItem） ---
b2 = MockBridge()
t2 = TrainerCore(b2)
t2.connect()
t2.symbols["card_offsets"] = {"_progress": 0x218, "_ownedDouble": 0x538,
                              "haveOwnedDouble": 0x530, "_bigOwned": 0x520}
t2.symbols["price_tables"] = {"cards_needed": 0x300100, "science": 0x300120,
                              "dark_matter": 0x300140}
b2.set_mem(0x200000 + 0x18, 0x201000, 8)  # ItemInfo.get_items() -> Dictionary
b2.set_mem(0x201000 + 0x18, 4, 4)         # entries.capacity
b2.set_mem(0x300100, 0x301000, 8)         # Calculator.cardsNeeded static -> int[]
b2.set_mem(0x300120, 0x301100, 8)         # Calculator.science static -> int[]
b2.set_mem(0x300140, 0x301200, 8)         # Calculator.darkMatter static -> int[]
b2.set_mem(0x301000 + 0x18, 4, 4)
b2.mem[0x301000 + 0x20] = struct.pack("<4i", 1, 2, 5, 10)
b2.set_mem(0x301100 + 0x18, 4, 4)
b2.mem[0x301100 + 0x20] = struct.pack("<4i", 10, 50, 100, 1000)
b2.set_mem(0x301200 + 0x18, 4, 4)
b2.mem[0x301200 + 0x20] = struct.pack("<4i", 10, 50, 100, 1000)
b2.set_mem(b2.bank + 0x40, 500.0)         # bank.e：可付 100，付不起 1000
fast_cases = [
    ("card_ok",   0x203000, 2, 2, 5.0,   100),   # cat2，可买
    ("card_poor", 0x203200, 2, 3, 10.0,  1000),  # cat2，货币不足
    ("stat_skip", 0x203400, 7, 2, 5.0,   100),   # cat7，非卡片
    ("card_bound", 0x203600, 2, 99, 1e9, 100),   # owned 超表长，避免原生越界异常
    ("stat_idle",  0x203800, 2, 0, 0.0,   100),   # progress=0，两阶段筛选应跳过名字/字段读取
]
b2.display_item_sids = {}
entries_raw = bytearray()
for i, (sid, obj, cat, owned, progress, _price) in enumerate(fast_cases):
    kp = 0x202000 + i * 0x100
    enc = sid.encode("utf-16-le")
    b2.set_mem(kp + 16, len(sid), 4)
    b2.mem[kp + 20] = enc
    b2.set_mem(obj + 0x90, cat, 4)
    b2.set_mem(obj + 0x530, 1, 1)
    b2.set_mem(obj + 0x538, float(owned))
    b2.set_mem(obj + 0x218, progress)
    entries_raw += struct.pack("<iiQQ", 0, -1, kp, obj)
    b2.display_item_sids[obj] = sid
b2.mem[0x201000 + 0x20] = entries_raw
b2.set_mem(0x201000 + 0x18, len(fast_cases), 4)
b2.item_all_ptr = 0x200000
b2.bulk_ready = {"card_ok", "card_poor", "stat_skip", "card_bound"}
b2.bulk_upgraded = []
b2.scene = "dino"
scan_reads = []
_orig_read_many = b2.read_many
b2.read_many = lambda items: (scan_reads.extend(items), _orig_read_many(items))[1]
found = t2._scan_ready_cards()
check(found == {"card_ok": 0x203000}, f"_scan_ready_cards prefilter: {found}")
read_addrs = {addr for addr, _ in scan_reads}
check(0x202400 + 16 not in read_addrs and 0x203800 + 0x530 not in read_addrs,
      "two-stage scan must not read names/fields for progress=0 items")
check(t2._card_cache.get("needed") == [1, 2, 5, 10], "static price tables must be cached per connection")
b2.read_many = _orig_read_many
check(t2.card_upgradeable_count() == 1, "card_upgradeable_count")
res = t2.bulk_upgrade()
check(res["count"] == 1 and res["names"] == ["card_ok"] and res["reason"] == "done",
      f"bulk_upgrade fast path: {res}")
check([m for m, _, _ in b2.main_invokes if m == 0x2018] == [0x2018],
      "fast path must invoke UpgradeCard only for ready & affordable cards")
check(not [m for m, _, _ in b2.invoke_calls if m == 0x200D],
      "fast path must not call FindItem for candidate enumeration")

tmp.write_bytes(b"\x01\x0ba_stat_science\x06\x15\x07\x00\x00\x05a_node_1rest")
check(len(save_item_ids(tmp / "missing.gd")) == 0, "save_item_ids missing file")
ids = save_item_ids(tmp)
check("a_stat_science" in ids and "a_node_1rest" in ids, f"save_item_ids parses tokens: {ids}")
# --- 时光流动（免冷却 / 免扣费，走原生免费入口，带静态锁防重入） ---
b3 = MockBridge()
t3 = TrainerCore(b3)
t3.connect()
tf = t3.symbols["time_flux"]
check(tf["lock_addr"] == 0x10B000, f"time_flux symbols: {tf}")
check(t3.time_flux_supported() and not t3.time_flux_in_progress(), "time_flux initial state")
r = t3.trigger_time_flux()
check(r["ok"] and r["path"] == "instant" and r["reason"] == "started", f"trigger_time_flux: {r}")
check(b3.flux_calls == [(0x2050, 0, [("I", 0), ("P", 0)])],
      f"InstantTimeFlux must run on main thread with dummy args: {b3.flux_calls}")
check(not [m for m, _, _ in b3.invoke_calls if m == 0x2052],
      "FindObjectOfType must NEVER be called on the bridge (non-main) thread")
check(t3.time_flux_in_progress(), "timeWarpInProgress set after trigger")
r2 = t3.trigger_time_flux(wait_timeout=0.0)
check(not r2["ok"] and r2["reason"] == "busy" and len(b3.flux_calls) == 1,
      f"must not re-enter while warp lock held: {r2}")
b3.set_mem(0x10B000, 0, 1)
check(t3.time_flux_wait_clear(timeout=0.2), "time_flux_wait_clear when unlocked")
# 不依赖自行解析组件实例：始终只走 InstantTimeFlux 主线程入口
b3.flux_calls.clear()
r3 = t3.trigger_time_flux()
check(r3["ok"] and r3["path"] == "instant" and b3.flux_calls == [(0x2050, 0, [("I", 0), ("P", 0)])],
      f"repeated trigger must stay on main-thread entry: {r3}, {b3.flux_calls}")
# 自定义时长：临时改原生 FluxTimeMultiplier 缓存，触发后恢复原值与相邻字段
check(tf["cache_off"] == 0xc8 and tf["stamp_off"] == 0x9c, f"flux_hours offsets: {tf}")
b3.set_mem(0x10B000, 0, 1)
b3.flux_calls.clear()
b3.flux_hours_seen.clear()
r4 = t3.trigger_time_flux(hours=5.0)
check(r4["ok"] and r4["hours"] == 5.0 and not r4.get("hours_unsupported"), f"custom hours: {r4}")
check(b3.flux_hours_seen == [5.0], f"native cache must be 5.0 at trigger: {b3.flux_hours_seen}")
check(struct.unpack("<d", b3.mem[0x10C000 + 0xc8])[0] == 3.0, "FluxTimeMultiplier must be restored")
check(struct.unpack("<f", b3.mem[0x10C000 + 0xa0])[0] == 42.0, "adjacent field must not be clobbered")
check(struct.unpack("<f", b3.mem[0x10C000 + 0x9c][:4])[0] == 0.0, "timestamp must be restored")
# 锁忙时不得改写原生缓存
b3.set_mem(0x10B000, 1, 1)
r5 = t3.trigger_time_flux(hours=8.0, wait_timeout=0.0)
check(not r5["ok"] and r5["reason"] == "busy" and struct.unpack("<d", b3.mem[0x10C000 + 0xc8])[0] == 3.0,
      f"busy trigger must not touch native cache: {r5}")

# --- 超越场景：明确拒绝时光流动（避免锁死 UI），但支持 category 12 卡片 ---
b4 = MockBridge()
b4.scene = "beyond"
b4.set_display()
t4 = TrainerCore(b4)
t4.connect()
r6 = t4.trigger_time_flux(hours=3.0)
check(not r6["ok"] and r6["reason"] == "beyond_unsupported",
      f"beyond time flux must be refused safely: {r6}")
check(not b4.flux_calls and not b4.beyond_toggle_calls,
      f"beyond must not invoke Time Flux or SetActive: {b4.flux_calls}, {b4.beyond_toggle_calls}")

def setup_fast_cards(bridge, core):
    bridge.item_all_ptr = 0x200000
    bridge.display_item_sids = {0x203000: "card_ok"}
    core.symbols["card_offsets"] = {"_progress": 0x218, "_ownedDouble": 0x538,
                                    "haveOwnedDouble": 0x530, "_bigOwned": 0x520}
    core.symbols["price_tables"] = {"cards_needed": 0x300100, "science": 0x300120,
                                    "dark_matter": 0x300140}
    bridge.set_mem(0x200000 + 0x18, 0x201000, 8)
    bridge.set_mem(0x201000 + 0x18, 1, 4)
    bridge.mem[0x201000 + 0x20] = struct.pack("<iiQQ", 0, 8, 0x10A000, 0x203000)
    bridge.set_mem(0x10A000 + 16, 7, 4)
    bridge.mem[0x10A000 + 20] = "card_ok".encode("utf-16-le")
    bridge.set_mem(0x203000 + 0x218, 5.0)   # _progress >= cardsNeeded[2] = 5
    bridge.set_mem(0x203000 + 0x538, 2.0)   # _ownedDouble
    bridge.set_mem(0x203000 + 0x530, 1, 1)  # haveOwnedDouble
    for addr, vals in ((0x300100, (1, 2, 5, 10)), (0x300120, (10, 50, 100, 1000)),
                       (0x300140, (10, 50, 100, 1000))):
        bridge.set_mem(addr, addr + 0x1000, 8)
        bridge.set_mem(addr + 0x1000 + 0x18, 4, 4)
        bridge.mem[addr + 0x1000 + 0x20] = struct.pack("<4i", *vals)
    bridge.set_mem(bridge.bank + 0x40, 500.0)


setup_fast_cards(b4, t4)
b4.bulk_ready = {"card_ok"}
b4.bulk_categories["card_ok"] = 12
b4.set_mem(0x203000 + 0x90, 12, 4)
check("card_ok" in (t4._scan_ready_cards() or {}), "beyond category 12 cards must be scan-ready")
b4.bulk_categories["card_ok"] = 2
b4.set_mem(0x203000 + 0x90, 2, 4)
check("card_ok" in (t4._scan_ready_cards() or {}), "main-sim category in beyond still allowed (2)")
# 实机「系列 I 加强」s_* 卡片 category 为 1，超越不得按 category 过滤
b4.bulk_categories["card_ok"] = 1
b4.set_mem(0x203000 + 0x90, 1, 4)
check("card_ok" in (t4._scan_ready_cards() or {}), "beyond category 1 (series boost) must be scan-ready")
b5 = MockBridge()
t5 = TrainerCore(b5)
t5.connect()
setup_fast_cards(b5, t5)
b5.bulk_ready = {"card_ok"}
b5.bulk_categories["card_ok"] = 12
b5.set_mem(0x203000 + 0x90, 12, 4)
check("card_ok" not in (t5._scan_ready_cards() or {}), "category 12 must be excluded outside beyond")
b5.bulk_categories["card_ok"] = 1
b5.set_mem(0x203000 + 0x90, 1, 4)
check("card_ok" not in (t5._scan_ready_cards() or {}), "category 1 must be excluded outside beyond")

print("BULK OK")
print("TIME FLUX OK")
print("ALL_CORE_TESTS_PASSED")
