"""Offscreen GUI smoke test for trainer_app.py (no game or CE required)."""
from __future__ import annotations

import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import sys
import tempfile
import threading
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))

from PyQt5.QtCore import Qt, QSettings
from PyQt5.QtWidgets import QApplication, QSystemTrayIcon
import trainer_app
import trainer_core
import i18n
from trainer_core import TrainerCore, ITEMS, ROW_HINTS, format_number
from test_core import MockBridge

trainer_app.TrainerWindow.connect_game = lambda self: None

SETTINGS = QSettings("CellToSingularityTrainer", "Standalone")
SETTINGS.clear()
SETTINGS.setValue("language", "zh")  # 测试固定中文文案
app = QApplication(sys.argv)
app.setFont(trainer_app.TrainerWindow._font(10))
win = trainer_app.TrainerWindow()


def row_of(item_id):
    return next(i for i, it in enumerate(win.model.items) if it.id == item_id)


# 表格模型：12 行常驻 × 5 列
assert win.model.rowCount() == len(ITEMS) == 12
assert win.model.columnCount() == 5
assert [win.model.headerData(c, Qt.Horizontal) for c in range(5)] == ["货币", "当前值", "输入", "操作", "热键"]
assert len(win.edits) == len(win.action_buttons) == len(win.hotkey_buttons) == 12
for item in ITEMS:
    assert win.model.data(win.model.index(row_of(item.id), 0)) == item.label

# 字体：统一为微软雅黑 UI（缺失时回退微软雅黑）
assert win.font().family() in ("Microsoft YaHei UI", "Microsoft YaHei"), win.font().family()
assert win.status.font().family() in ("Microsoft YaHei UI", "Microsoft YaHei")

# 热键：默认全部未设置，可自行设定并清除；右键菜单含清除项
for item in ITEMS:
    assert win.hotkey_buttons[item.id].text() == "未设置", item.id
    assert win.model.data(win.model.index(row_of(item.id), 4)) == "未设置"
assert not win.hotkey_specs
assert not win.btn_clear_hotkeys.isEnabled()
assert win._register_hotkey("logits", trainer_app.MOD_CONTROL | trainer_app.MOD_ALT, 0x70)
assert win.hotkey_buttons["logits"].text().startswith("Ctrl+Alt+F1")
assert win.model.data(win.model.index(row_of("logits"), 4)).startswith("Ctrl+Alt+F1")
assert win._parse_hotkey_spec("3,112") == (3, 112)
assert win._parse_hotkey_spec("3,72") is None  # 保留隐藏热键
menu = win._build_hotkey_menu("logits")
menu_texts = [a.text() for a in menu.actions()]
assert "设置 / 修改热键" in menu_texts and "清除该热键" in menu_texts
assert menu._act_clear.isEnabled()
menu = win._build_hotkey_menu("ideas")
assert not menu._act_clear.isEnabled()
win.clear_all_hotkeys()
for item in ITEMS:
    assert win.hotkey_buttons[item.id].text() == "未设置", item.id

# 未连接：操作 / 保存 / 备份 / 输入禁用；热键按钮仍可预设
assert not win.connected
assert win.connText.text() == "未连接"
assert win.connDot.property("state") == "off"
assert not win.btn_save.isEnabled() and not win.btn_backup.isEnabled()
assert not win.btn_bulk_unlock.isEnabled() and not win.btn_bulk_upgrade.isEnabled()
assert not win.btn_probe.isEnabled()
for item in ITEMS:
    assert not win.action_buttons[item.id].isEnabled(), item.id
    assert not win.edits[item.id].isEnabled(), item.id
    assert win.hotkey_buttons[item.id].isEnabled(), item.id
assert win.model.data(win.model.index(row_of("logits"), 1)) == "—"

# 输入快捷填充
edit = win.edits["knowledge"]
edit.setText("1000")
assert edit.multiply_ten() and edit.text() == "1e4"
edit.quick_fill("1e9")
assert edit.text() == "1e9"
edit.quick_fill("default")
assert edit.text() == "1e6"

# 连接（模拟 _on_connected）
bridge = MockBridge()
core = TrainerCore(bridge)
core.connect()
win._on_connected(core, None)
assert win.connected and win.connText.text() == "已连接"
assert str(bridge.pid) in win.connText.toolTip()
assert win.connDot.property("state") == "on"
assert win.btn_save.isEnabled() and win.btn_backup.isEnabled() and win.btn_probe.isEnabled()
assert win.btn_save_quick.isEnabled() and win.btn_backup_quick.isEnabled()
assert win.btn_bulk_unlock.isEnabled() and win.btn_bulk_upgrade.isEnabled()
# 状态栏只保留状态文字 + 单个「工具」下拉入口，五个工具项收纳在菜单中
assert len(win.statusBar().findChildren(type(win.btn_tools))) == 1
assert len(win.tools_menu.actions()) == 5
win._sync_tool_menu()
assert "置顶" in win._tool_actions["topmost"].text()
assert "简体中文" in win._tool_actions["lang"].text()
assert win.model.data(win.model.index(row_of("logits"), 1)) == format_number(bridge.logits)
assert win.model.data(win.model.index(row_of("entropy"), 1)) != "—"

# 全局热键消息分发：注册真实 WM_HOTKEY 并投递到 Qt 主线程事件循环
# 回归：HotkeyFilter 必须覆盖 QAbstractNativeEventFilter.nativeEventFilter 而非 nativeEvent
if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes
    u32 = ctypes.WinDLL("user32", use_last_error=True)
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    u32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT,
                                       wintypes.WPARAM, wintypes.LPARAM]
    main_tid = k32.GetCurrentThreadId()
    assert win._register_hotkey("knowledge", trainer_app.MOD_CONTROL | trainer_app.MOD_ALT, 0x7B)
    hid = next(h for h, target in win.hotkeys.items() if target == "knowledge")
    hotkey_calls = []
    orig_run_action = win.run_action
    win.run_action = lambda iid: (hotkey_calls.append(iid), orig_run_action(iid))[1]
    assert u32.PostThreadMessageW(main_tid, trainer_app.HotkeyFilter.WM_HOTKEY, hid, 0)
    for _ in range(10):
        app.processEvents()
    win.run_action = orig_run_action
    assert hotkey_calls == ["knowledge"], f"WM_HOTKEY 未触发热键动作: {hotkey_calls}"
    win.clear_hotkey("knowledge")
    bridge.set_mem(bridge.bank + 0x50, 1e6)  # 还原热键动作对模拟值的副作用

# 场景切换：只显示当前场景可用货币（未连接 / 未知场景显示全部）
expected = {
    "main":   ["logits", "darwinium", "entropy", "ideas", "metabits", "knowledge"],
    "dino":   ["logits", "darwinium", "mutagen", "fossils"],
    "beyond": ["logits", "darwinium", "stardust", "dark"],
    "event":  ["logits", "darwinium", "event1", "event2"],
}
for scene, want in expected.items():
    bridge.scene = scene
    win.refresh_monitor(force=True)
    assert win.scene_text.text() == f"场景：{core.scene_text()}"
    assert [it.id for it in win.model.items] == want, f"{scene}: {[it.id for it in win.model.items]}"
    assert win.model.rowCount() == len(want)
    assert len(win.edits) == len(win.action_buttons) == len(win.hotkey_buttons) == len(want)
    for iid in want:
        assert win.model.available[iid] is True, f"{scene}/{iid}"
        val = win.model.data(win.model.index(row_of(iid), 1))
        assert val not in ("—", ROW_HINTS.get(iid)), f"{scene}/{iid} value {val}"
        assert win.action_buttons[iid].isEnabled(), f"{scene}/{iid} action"
        assert win.edits[iid].isEnabled(), f"{scene}/{iid} edit"
        assert win.hotkey_buttons[iid].isEnabled(), f"{scene}/{iid} hotkey"
    for item in ITEMS:
        if item.id not in want:
            assert item.id not in win.edits and item.id not in win.action_buttons, f"{scene}/{item.id} hidden"
    if scene == "beyond":
        assert win.model.labels["stardust"] == "星尘"

# 探索活动 4 货币：活动场景动态显示 4 个活动行（共 6 行），名称取自活动图标；切回 2 货币后收缩
b = bridge
b.set_event_data("money", 4, ["EmojiTwo_4", "EmojiTwo_5", "EmojiTwo_13", "EmojiTwo_14"])
core.resolve_symbols()
core.refresh_event_config(force=True)
bridge.scene = "event"
win.refresh_monitor(force=True)
assert win.model.rowCount() == 6
assert [it.id for it in win.model.items] == ["logits", "darwinium", "event1", "event2", "event3", "event4"]
assert win.model.labels["event1"] == "探索活动货币①（EmojiTwo_4）"
assert win.model.labels["event4"] == "探索活动货币④（EmojiTwo_14）"
assert len(win.edits) == len(win.action_buttons) == len(win.hotkey_buttons) == 6
assert win.model.available["event3"] and win.model.available["event4"]
assert win.action_buttons["event3"].isEnabled() and win.edits["event4"].isEnabled()
assert win.model.data(win.model.index(row_of("event3"), 1)) not in ("—", "")
win.edits["event3"].setText("4321")
assert win.model.inputs["event3"] == "4321"
# 写入 event4 → Cry.f（double）
bridge.set_mem(bridge.bank + 0x48, 50.0)
win.edits["event4"].setText("5")
win.run_action("event4")
assert abs(bridge.read_double(bridge.bank + 0x48) - 55.0) < 1e-9
assert "探索活动货币④" in win.status_label.text()
# 切回 2 货币活动：活动行收缩为 2 个（共 4 行），输入保留在模型
b.set_event_data("import", 2, ["IconA", "IconB"])
core.resolve_symbols()
core.refresh_event_config(force=True)
win.refresh_monitor(force=True)
assert win.model.rowCount() == 4
assert [it.id for it in win.model.items] == ["logits", "darwinium", "event1", "event2"]
assert "event3" not in win.edits and "event4" not in win.action_buttons
assert win.model.inputs["event3"] == "4321"
# 再次进入 4 货币活动：输入与热键保留
b.set_event_data("money", 4, ["EmojiTwo_4", "EmojiTwo_5", "EmojiTwo_13", "EmojiTwo_14"])
core.resolve_symbols()
core.refresh_event_config(force=True)
win.refresh_monitor(force=True)
assert win.model.rowCount() == 6
assert win.edits["event3"].text() == "4321"
assert win.model.labels["event3"] == "探索活动货币③（EmojiTwo_13）"
# 恢复默认 2 货币配置并回到主模拟：只显示主模拟 6 行
b.set_event_data("money", 2, ["EmojiTwo_4", "EmojiTwo_5"])
core.resolve_symbols()
core.refresh_event_config(force=True)
bridge.scene = "main"
win.refresh_monitor(force=True)
assert win.model.rowCount() == 6
assert [it.id for it in win.model.items] == ["logits", "darwinium", "entropy", "ideas", "metabits", "knowledge"]

# 回车执行「增加」
bridge.scene = "main"
win.refresh_monitor(force=True)
win.set_mode("add")
win.edits["knowledge"].setText("1000")
win.edits["knowledge"].returnPressed.emit()
assert abs(bridge.read_double(bridge.bank + 0x50) - 1001000.0) < 1e-3
assert "已增加" in win.status.toPlainText()
assert "已增加" in win.status_label.text()
assert win.status_label.property("level") == "ok"
assert win.model.data(win.model.index(row_of("knowledge"), 1)) == format_number(1001000.0)

# 多语言：切到英文后界面文案与操作结果均为英文，再切回中文
assert win.btn_lang.text() == "简体中文"
win.toggle_language()
assert i18n.get_language() == "en"
assert SETTINGS.value("language") == "en"
assert win.btn_lang.text() == "English"
assert win.model.headerData(0, Qt.Horizontal) == "Currency"
assert win.model.data(win.model.index(row_of("logits"), 0)) == "Logits"
assert win.model.data(win.model.index(row_of("entropy"), 0)) == "Entropy"
assert win.btn_backup.text() == "Deep Backup" and win.btn_hide.text() == "Hide"
assert win.mode_label.text() == "Mode" and win.tabs.tabText(0) == "Trainer"
assert win.tabs.tabText(1) == "Advanced" and win.tabs.tabText(2) == "Diagnostics"
assert "Entropy" in win.faq_box.toPlainText() and "Auto Unlock" in win.faq_box.toPlainText()
assert "Time Flux" in win.faq_box.toPlainText() and win.btn_time_flux.text() == "Time Flux"
assert "Simulated hours" in win.adv_flux_hours_label.text()
assert win.connText.text() == "Connected"
assert win.scene_text.text() == "Scene: Main Simulation"
win.edits["knowledge"].setText("1")
win.run_action("knowledge")
assert win.status_label.text().startswith("[Knowledge] Added 1"), win.status_label.text()
assert "已增加" not in win.status_label.text()
assert "已增加" not in win.status.toPlainText().splitlines()[-1]
win.toggle_language()
assert i18n.get_language() == "zh"
assert win.btn_lang.text() == "简体中文"
assert win.model.headerData(0, Qt.Horizontal) == "货币"
assert win.model.data(win.model.index(row_of("entropy"), 0)) == "熵"
assert win.btn_backup.text() == "深度备份"
assert win.connText.text() == "已连接"
assert win.scene_text.text() == "场景：主模拟"
print("I18N OK")

# 「设为」模式 + 诱变剂/暗物质仅增加
win.set_mode("set")
win.edits["knowledge"].setText("77")
win.run_action("knowledge")
assert abs(bridge.read_double(bridge.bank + 0x50) - 77.0) < 1e-9
assert "已设为" in win.status.toPlainText()
assert win.model.action_text("mutagen") == "仅增加"
assert "mutagen" not in win.edits  # 主模拟场景不显示诱变剂行
bridge.scene = "dino"
win.refresh_monitor(force=True)
assert [it.id for it in win.model.items] == ["logits", "darwinium", "mutagen", "fossils"]
assert not win.action_buttons["mutagen"].isEnabled()
assert win.action_buttons["fossils"].isEnabled()
assert win.action_buttons["mutagen"].text() == "仅增加"
assert win.model.action_text("fossils") == "设为"

# 非法输入：状态条红色错误
bridge.scene = "main"
win.refresh_monitor(force=True)
win.set_mode("add")
win.edits["knowledge"].setText("abc")
win.run_action("knowledge")
assert "失败" in win.status_label.text()
assert win.status_label.property("level") == "err"
assert "失败" in win.status.toPlainText()

# 状态条点击展开诊断页
win.status_label.clicked.emit()
assert win.tabs.currentWidget() is win.diag_page

# 只读探测：4 列表格 + 导出日志
win.probe_once()
assert win.probe_table.rowCount() == 8
names = [win.probe_table.item(r, 1).text() for r in range(8)]
notes = [win.probe_table.item(r, 3).text() for r in range(8)]
assert names[6] == "g" and "知识（bank_g）" in notes[6]
assert "槽位6 g" in win._last_probe_text
assert "知识（bank_g）" in win._last_probe_text
tmpdir = Path(tempfile.mkdtemp())
old_probe_log = trainer_app.PROBE_LOG
trainer_app.PROBE_LOG = tmpdir / "probe_log.txt"
win.export_probe()
assert trainer_app.PROBE_LOG.is_file()
assert "槽位6 g" in trainer_app.PROBE_LOG.read_text(encoding="utf-8")
trainer_app.PROBE_LOG = old_probe_log

# 保存 / 深度备份（含修改器页快捷入口）
bridge.saved.clear()
win.btn_backup_quick.click()
assert "backup" in bridge.saved
win.btn_save_quick.click()
assert "save" in bridge.saved
win.save_game(True)
assert "backup" in bridge.saved

# 紧凑模式：隐藏高级页与诊断页，当前场景（主模拟 6 行）仍在
win.set_compact(True)
assert win.tabs.indexOf(win.diag_page) == -1
assert win.tabs.indexOf(win.advanced_page) == -1
assert win.tabs.currentIndex() == 0
assert win.model.rowCount() == 6
win.set_compact(False)
assert win.tabs.indexOf(win.advanced_page) == 1
assert win.tabs.indexOf(win.diag_page) == 2
# 紧凑模式切换不得弹出无父控件的独立小窗口（旧版残留 _status_hint）
assert not hasattr(win, "_status_hint"), "orphan status hint widget must not exist"
_extra_tops = [w for w in QApplication.topLevelWidgets()
               if w is not win and w.isVisible() and not w.parent()]
assert not _extra_tops, f"unexpected extra top-level window: {_extra_tops}"

# 三页信息架构：修改器 / 高级 / 诊断
assert win.tabs.count() == 3
assert [win.tabs.tabText(i) for i in range(3)] == ["修改器", "高级", "诊断"]
assert win.tabs.widget(0) is win.main_page
assert win.tabs.widget(1) is win.advanced_page
assert win.tabs.widget(2) is win.diag_page
assert "自动解锁" in win.btn_bulk_unlock.text()
assert "自动升级" in win.btn_bulk_upgrade.text()
assert win.adv_unlock_desc.text() == trainer_app.unlock_brief()
assert win.adv_upgrade_desc.text() == trainer_app.upgrade_brief()
assert "买不起" in win.adv_hint.text()
assert win.btn_bulk_unlock.isEnabled() and win.btn_bulk_upgrade.isEnabled()
assert "时光流动" in win.btn_time_flux.text()
assert win.adv_flux_desc.text() == trainer_app.flux_brief()
assert win.btn_time_flux.isEnabled()
assert "模拟时长" in win.adv_flux_hours_label.text()
assert win.flux_hours.value() == 1.0 and win.flux_hours.minimum() == 0.1 and win.flux_hours.maximum() == 24.0

# 高级页：自动解锁 / 自动升级（不弹二次确认、不拦备份）
orig_warning = trainer_app.QMessageBox.warning
orig_question = trainer_app.QMessageBox.question
dialogs = []
trainer_app.QMessageBox.warning = lambda *a, **k: dialogs.append("warning") or trainer_app.QMessageBox.Ok
trainer_app.QMessageBox.question = lambda *a, **k: dialogs.append("question") or trainer_app.QMessageBox.Yes
def wait_bulk():
    w = win.bulk_worker
    if w is not None:
        w.wait(5000)
    app.processEvents()


orig_ids = trainer_app.save_item_ids
# 自动解锁直接读运行时显示列表，不依赖存档候选；包含非 a_ 前缀节点（item_caridea）
trainer_app.save_item_ids = lambda path=None: []
bridge.bulk_nodes = ["item_caridea", "a_node_a", "a_node_b", "a_node_c"]
bridge.bulk_unlock_map = {}
bridge.bulk_bought = []
bridge.bulk_refreshes = []
bridge.bulk_budget = 2
bridge.display_nodes = None
bridge.set_display()
win.bulk_unlock()
wait_bulk()
assert win.auto_unlock and "停止自动解锁" in win.btn_bulk_unlock.text()
assert bridge.bulk_bought == ["item_caridea", "a_node_a"]
assert bridge.bulk_refreshes == [0, 0], "购买不应在桥接线程触发 UI 刷新"
assert "已自动解锁 2 个研究节点" in win.status_label.text()
assert "货币不足" in win.status_label.text()
assert win._auto_unlock_timer.isActive(), "自动解锁应待命并定时重试"
assert not win.btn_bulk_upgrade.isEnabled(), "自动解锁开启时不应同时自动升级"
assert not win._bulk_busy()
# 货币增加后无需再次点击：自动解锁下一轮自动继续
bridge.bulk_budget = 10
win._auto_unlock_timer.stop()
win._auto_unlock_tick()
wait_bulk()
assert bridge.bulk_bought == ["item_caridea", "a_node_a", "a_node_b", "a_node_c"]
assert "已自动解锁 2 个研究节点" in win.status_label.text()
assert win.auto_unlock and win._auto_unlock_timer.isActive()
# 再次点击 = 关闭自动解锁
win.bulk_unlock()
assert not win.auto_unlock and not win._auto_unlock_timer.isActive()
assert win.btn_bulk_unlock.text() == "自动解锁"
assert win.btn_bulk_upgrade.isEnabled()
assert "已关闭自动解锁" in win.status_label.text()

# 自动升级开关：开启后持续升级，待命并在新卡片就绪后自动继续，再次点击关闭
bridge.scene = "dino"
win.refresh_monitor(force=True)
bridge.bulk_budget = 10  # 解锁已耗尽预算，单独验证升级链路
trainer_app.save_item_ids = lambda path=None: ["item_caridea", "card_x", "card_y", "card_z"]
trainer_core.save_item_ids = trainer_app.save_item_ids
bridge.bulk_ready = {"card_x", "card_y"}
bridge.bulk_upgraded = []
win.bulk_upgrade()
wait_bulk()
assert win.auto_upgrade and "停止自动升级" in win.btn_bulk_upgrade.text()
assert bridge.bulk_upgraded == ["card_x", "card_y"]
assert "已自动升级 2 张卡片" in win.status_label.text()
assert win._auto_upgrade_timer.isActive(), "自动升级应待命并定时重试"
assert not win.btn_bulk_unlock.isEnabled(), "自动升级开启时不应同时自动解锁"
assert not win._bulk_busy()
# 新卡片就绪后无需再次点击：自动升级下一轮自动继续
bridge.bulk_ready = {"card_z"}
win._auto_upgrade_timer.stop()
win._auto_upgrade_tick()
wait_bulk()
assert bridge.bulk_upgraded == ["card_x", "card_y", "card_z"]
assert win.auto_upgrade and win._auto_upgrade_timer.isActive()
# 再次点击 = 关闭自动升级
win.bulk_upgrade()
assert not win.auto_upgrade and not win._auto_upgrade_timer.isActive()
assert win.btn_bulk_upgrade.text() == "自动升级"
assert win.btn_bulk_unlock.isEnabled()
assert "已关闭自动升级" in win.status_label.text()
assert not dialogs, "自动功能不应弹二次确认或警告"

# 时光流动：一键触发走主线程 FreeClaim；与两个自动开关互斥；锁未清时不重入
orig_pause = core._pause
core._pause = lambda seconds, should_stop=None: False
try:
    bridge.set_mem(0x10B000, 0, 1)
    bridge.flux_calls.clear()
    bridge.flux_hours_seen.clear()
    win.flux_hours.setValue(4.0)
    win.trigger_time_flux()
    w = win.flux_worker
    assert w is not None and not win.btn_time_flux.isEnabled()
    assert not win.flux_hours.isEnabled()
    assert not win.btn_bulk_unlock.isEnabled() and not win.btn_bulk_upgrade.isEnabled()
    w.wait(5000)
    app.processEvents()
    assert win.flux_worker is None and win.btn_time_flux.isEnabled() and win.flux_hours.isEnabled()
    assert bridge.flux_calls == [(0x2050, 0, [("I", 0), ("P", 0)])], bridge.flux_calls
    assert bridge.flux_hours_seen == [4.0], bridge.flux_hours_seen
    assert not [m for m, _, _ in bridge.invoke_calls if m == 0x2052], \
        "FindObjectOfType must never run on the bridge thread"
    assert "时光流动已结算 4 小时产出" in win.status_label.text(), win.status_label.text()
    # 玩家未在游戏里点「确定」时 timeWarpInProgress 仍为 1，不得重入
    win.trigger_time_flux()
    w = win.flux_worker
    assert w is not None
    w.wait(5000)
    app.processEvents()
    assert "上一次时光流动的结算窗口还开着" in win.status_label.text(), win.status_label.text()
finally:
    core._pause = orig_pause
bridge.set_mem(0x10B000, 0, 1)

# 后台执行期间窗口保持可交互，再次点击自动解锁按钮可关闭并停止当前轮
gate = threading.Event()
orig_bulk_unlock = core.bulk_unlock
def _slow_unlock(candidate_ids=None, limit=200, should_stop=None, on_progress=None):
    gate.wait(3.0)
    return {"count": 0, "names": [], "reason": "stopped"}
core.bulk_unlock = _slow_unlock
bridge.scene = "main"
win.refresh_monitor(force=True)
bridge.bulk_bought = []
bridge.bulk_budget = 10
bridge.display_nodes = None
bridge.set_display()
win.bulk_unlock()
app.processEvents()
assert win.auto_unlock and win._bulk_busy() and win.btn_bulk_unlock.text() == "停止自动解锁"
assert not win.btn_bulk_upgrade.isEnabled()
win.bulk_unlock()  # 第二次点击 = 关闭自动解锁并停止当前轮
app.processEvents()
assert not win.auto_unlock
gate.set()
wait_bulk()
assert not win._bulk_busy()
assert win.btn_bulk_unlock.text() == "自动解锁"
assert win.btn_bulk_upgrade.isEnabled()
core.bulk_unlock = orig_bulk_unlock
trainer_app.save_item_ids = orig_ids
trainer_core.save_item_ids = orig_ids
trainer_app.QMessageBox.warning = orig_warning
trainer_app.QMessageBox.question = orig_question

# 诊断页：保存与备份 / 操作日志 / 常见疑问 / 重置工具
assert win.diag_save_label.text() == "保存与备份"
assert win.log_label.text() == "操作日志"
assert win.diag_faq_label.text() == "常见疑问"
faq = win.faq_box.toPlainText()
assert "熵和星尘" in faq and "自动解锁" in faq and "自动升级" in faq
assert "backingA" not in faq and "mantissa" not in faq
win.edits["ideas"].setText("9.9e99")
win.reset_inputs()
assert win.edits["ideas"].text() == ITEMS[row_of("ideas")].default

# 置顶
win.set_topmost(True, persist=False)
assert bool(win.windowFlags() & Qt.WindowStaysOnTopHint)
win.set_topmost(False, persist=False)
assert not bool(win.windowFlags() & Qt.WindowStaysOnTopHint)

# 主题 QSS（浅色 / 深色）
win._apply_theme("dark", persist=False)
assert win.dark_theme and "#1e1f22" in app.styleSheet()
assert win.btn_theme.text() == "深色"
win._apply_theme("light", persist=False)
assert not win.dark_theme and "#f4f5f7" in app.styleSheet()
assert win.btn_theme.text() == "浅色"
win._apply_theme("light", persist=True)

# 设置持久化
win.edits["ideas"].setText("2.5e15")
win._on_input_edited("ideas")
win.set_mode("set")
win.tabs.setCurrentIndex(1)
win._save_settings()
assert SETTINGS.value("input/ideas") == "2.5e15"
assert SETTINGS.value("mode") == "set"
assert int(SETTINGS.value("tab")) == 1
assert SETTINGS.value("theme") == "light"
assert SETTINGS.value("geometry") is not None

# 系统托盘（离屏环境可能不可用）
win.show()
assert win.isVisible()
if win.tray is not None:
    texts = [a.text() for a in win.tray_menu.actions() if not a.isSeparator()]
    assert "显示 / 隐藏" in texts and "退出" in texts
    win.hide()
    assert not win.isVisible()
    win._on_tray_activated(QSystemTrayIcon.DoubleClick)
    assert win.isVisible()
else:
    print("TRAY_UNAVAILABLE_OFFSCREEN")

# 存档版本校验：不一致时弹窗提示，但仍允许使用
shown = []
old_warning = trainer_app.QMessageBox.warning
old_check_version = trainer_app.check_save_version
trainer_app.QMessageBox.warning = (
    lambda parent, title, text, *a, **k: shown.append((title, text)) or trainer_app.QMessageBox.Ok)
trainer_app.check_save_version = lambda path=None: {
    "path": "x", "version": "53_1", "expected": "52_46", "found": True, "ok": False}
assert win._check_game_version() is False
assert len(shown) == 1 and shown[0][0] == "游戏版本不一致"
assert "53_1" in shown[0][1] and "52_46" in shown[0][1] and "仍可继续使用" in shown[0][1]
assert "不一致" in win.status_label.text() and win.status_label.property("level") == "err"
bridge.scene = "main"
win.refresh_monitor(force=True)
win.set_mode("add")
win.edits["knowledge"].setText("1")
win.run_action("knowledge")
assert "已增加" in win.status_label.text()  # 版本不一致不阻断修改
trainer_app.check_save_version = lambda path=None: {
    "path": "x", "version": "52_46", "expected": "52_46", "found": True, "ok": True}
shown.clear()
assert win._check_game_version() is True and not shown
assert "一致" in win.status_label.text()
trainer_app.check_save_version = lambda path=None: {
    "path": "x", "version": None, "expected": "52_46", "found": False, "ok": False}
shown.clear()
assert win._check_game_version() is None and not shown
assert "跳过版本校验" in win.status_label.text()
trainer_app.check_save_version = old_check_version
trainer_app.QMessageBox.warning = old_warning
print("VERSION CHECK OK")

# QThread 回收必须先 wait 再丢引用，防止 Qt5 qFatal（0xc0000409）
class _FakeWorker:
    def __init__(self):
        self.running = True
        self.waited = 0
    def isRunning(self):
        return self.running
    def wait(self, ms=0):
        self.waited = ms
        self.running = False
        return True

_fw = _FakeWorker()
trainer_app.TrainerWindow._retire_worker(_fw)
assert _fw.waited >= 3000 and not _fw.running
trainer_app.TrainerWindow._retire_worker(None)
print("WORKER RETIRE OK")

# 自动升级结果必须暴露真实异常细节，坏卡跳过不能只报「执行失败，请查看日志」
win.auto_upgrade = True
win._auto_last_upgrade_reason = None
win._finish_auto_run("upgrade", {"count": 0, "reason": "error",
                                 "error": "main thread invoke timeout"}, None)
assert "main thread invoke timeout" in win.status_label.text(), win.status_label.text()
win._auto_last_upgrade_reason = None
win._finish_auto_run("upgrade", {"count": 0, "reason": "no_ready",
                                 "skipped": ["beyond_dispatch_matter_6: IndexOutOfRangeException"]}, None)
assert "待命" in win.status_label.text() and "beyond_dispatch_matter_6" in win.status_label.text(), \
    win.status_label.text()
win._auto_upgrade_timer.stop()
win.auto_upgrade = False
print("AUTO UPGRADE ERROR DETAIL OK")

# UI 工艺回归：对比度、文案、状态胶囊、空状态、布局与同宽
def _rel_lum(hex_color):
    c = [int(hex_color[i:i + 2], 16) / 255.0 for i in (1, 3, 5)]
    c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]

def _contrast(a, b):
    l1, l2 = sorted([_rel_lum(a), _rel_lum(b)], reverse=True)
    return (l1 + 0.05) / (l2 + 0.05)

dark_qss = trainer_app.build_qss(True)
light_qss = trainer_app.build_qss(False)
assert "#1e1f22" in dark_qss and "#f4f5f7" in light_qss
assert "QToolButton#headerBtn" in dark_qss and "background: #272e40" in dark_qss
assert "QPushButton:focus" in dark_qss and "QTabBar::tab:focus" in dark_qss
assert "#coreEmblem" not in dark_qss
lp = trainer_app.theme_palette(False)
assert _contrast(lp["accent"], "#ffffff") >= 4.5
assert _contrast(lp["accent"], lp["band"]) >= 4.5
assert _contrast(lp["ok"], lp["band"]) >= 4.5
assert win.btn_log.text() == "日志"
win.btn_log.click()
assert win.tabs.currentWidget() is win.diag_page
win.tabs.setCurrentWidget(win.main_page)
assert "待命" in win.adv_hint.text() and "买不起会自动停" not in win.adv_hint.text()
assert trainer_core.format_number(1e6) == "1e6" and "e+0" not in trainer_core.format_number(2e6)
assert win.adv_unlock_pill.property("state") == "off"
win.auto_unlock = True
win._auto_counts["unlock"] = 7
win._auto_last_reason = "cannot_afford"
win._sync_bulk_buttons()
assert win.adv_unlock_pill.property("state") == "standby" and "待命" in win.adv_unlock_pill.text()
assert "累计 7" in win.adv_unlock_pill.text()
win.auto_unlock = False
win._sync_bulk_buttons()
assert win.adv_unlock_pill.property("state") == "off" and "累计处理 7" in win.adv_unlock_pill.text()
assert win.hint_label.wordWrap()
assert win.log_label.objectName() == "sectionLabel"
assert trainer_app.LAYOUT_VERSION == 3
win.apply_scene("main")
win._fit_window_height()
h_main = win._desired_height()
win.apply_scene("unknown")
win._fit_window_height()
h_all = win._desired_height()
assert h_all > h_main, f"窗口高度应随行数变化: {h_all} <= {h_main}"
win.apply_scene("main")
win._fit_window_height()
win._fit_window_height()
w_zh = win.width()
win.toggle_language()
win._fit_window_height()
assert win.width() == w_zh, f"中英切换不应改变窗口宽度: {w_zh} -> {win.width()}"
win.toggle_language()
print("UI POLISH CONTRACT OK")

win._quitting = True
win.close()
assert not win.hotkeys
SETTINGS.clear()
print("GUI_SMOKE_OK")
