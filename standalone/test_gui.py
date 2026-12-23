"""Offscreen GUI smoke test for trainer_app.py (no game or CE required)."""
from __future__ import annotations

import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import sys
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))

from PyQt5.QtCore import Qt, QSettings
from PyQt5.QtWidgets import QApplication, QSystemTrayIcon
import trainer_app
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
    return next(i for i, it in enumerate(ITEMS) if it.id == item_id)


# 表格模型：11 行常驻 × 5 列
assert win.model.rowCount() == len(ITEMS) == 11
assert win.model.columnCount() == 5
assert [win.model.headerData(c, Qt.Horizontal) for c in range(5)] == ["货币", "当前值", "输入", "操作", "热键"]
assert len(win.edits) == len(win.action_buttons) == len(win.hotkey_buttons) == 11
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
assert win.connected and win.connText.text() == f"已连接 · PID {bridge.pid}"
assert win.connDot.property("state") == "on"
assert win.btn_save.isEnabled() and win.btn_backup.isEnabled() and win.btn_probe.isEnabled()
assert win.model.data(win.model.index(row_of("logits"), 1)) == format_number(bridge.logits)
assert win.model.data(win.model.index(row_of("entropy"), 1)) != "—"

# 场景切换：11 行常驻，不可用行置灰并显示提示
expected = {
    "main":   {"logits", "darwinium", "entropy", "ideas", "metabits", "knowledge"},
    "dino":   {"logits", "darwinium", "mutagen", "fossils"},
    "beyond": {"logits", "darwinium", "entropy", "dark"},
    "event":  {"logits", "darwinium", "event1", "event2"},
}
for scene, want in expected.items():
    bridge.scene = scene
    win.refresh_monitor(force=True)
    assert win.scene_text.text() == f"场景：{core.scene_text()}"
    for item in ITEMS:
        avail = item.id in want
        assert win.model.available[item.id] == avail, f"{scene}/{item.id}"
        val = win.model.data(win.model.index(row_of(item.id), 1))
        if avail:
            assert val not in ("—", ROW_HINTS.get(item.id)), f"{scene}/{item.id} value {val}"
        else:
            assert val == ROW_HINTS[item.id], f"{scene}/{item.id} hint {val}"
        assert win.action_buttons[item.id].isEnabled() == avail, f"{scene}/{item.id} action"
        assert win.edits[item.id].isEnabled() == avail, f"{scene}/{item.id} edit"
    if scene == "beyond":
        assert win.model.labels["entropy"] == "星尘"
    if scene == "event":
        assert win.model.labels["entropy"] == "探索活动货币①"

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
assert win.btn_lang.text() == "English"
win.toggle_language()
assert i18n.get_language() == "en"
assert SETTINGS.value("language") == "en"
assert win.btn_lang.text() == "中文"
assert win.model.headerData(0, Qt.Horizontal) == "Currency"
assert win.model.data(win.model.index(row_of("logits"), 0)) == "Logits"
assert win.model.data(win.model.index(row_of("entropy"), 0)) == "Entropy"
assert win.btn_backup.text() == "Deep Backup" and win.btn_hide.text() == "Hide"
assert win.mode_label.text() == "Mode" and win.tabs.tabText(0) == "Trainer"
assert win.connText.text() == f"Connected · PID {bridge.pid}"
assert win.scene_text.text() == "Scene: Main Simulation"
win.edits["knowledge"].setText("1")
win.run_action("knowledge")
assert win.status_label.text().startswith("[Knowledge] Added 1"), win.status_label.text()
assert "已增加" not in win.status_label.text()
assert "已增加" not in win.status.toPlainText().splitlines()[-1]
win.toggle_language()
assert i18n.get_language() == "zh"
assert win.btn_lang.text() == "English"
assert win.model.headerData(0, Qt.Horizontal) == "货币"
assert win.model.data(win.model.index(row_of("entropy"), 0)) == "熵"
assert win.btn_backup.text() == "深度备份"
assert win.connText.text() == f"已连接 · PID {bridge.pid}"
assert win.scene_text.text() == "场景：主模拟"
print("I18N OK")

# 「设为」模式 + 诱变剂/暗物质仅增加
win.set_mode("set")
win.edits["knowledge"].setText("77")
win.run_action("knowledge")
assert abs(bridge.read_double(bridge.bank + 0x50) - 77.0) < 1e-9
assert "已设为" in win.status.toPlainText()
assert win.model.action_text("mutagen") == "仅增加"
assert win.action_buttons["mutagen"].text() == "仅增加"
bridge.scene = "dino"
win.refresh_monitor(force=True)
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

# 保存 / 深度备份
win.save_game(True)
assert "backup" in bridge.saved

# 紧凑模式：隐藏诊断页但 11 行仍在
win.set_compact(True)
assert win.tabs.indexOf(win.diag_page) == -1
assert win.tabs.currentIndex() == 0
assert win.model.rowCount() == 11
win.set_compact(False)
assert win.tabs.indexOf(win.diag_page) >= 0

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

win._quitting = True
win.close()
assert not win.hotkeys
SETTINGS.clear()
print("GUI_SMOKE_OK")
