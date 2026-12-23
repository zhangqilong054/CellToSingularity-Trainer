"""Offscreen GUI smoke test for trainer_app.py (no game or CE required)."""
from __future__ import annotations

import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))

from PyQt5.QtCore import QSettings
from PyQt5.QtWidgets import QApplication
import trainer_app
from trainer_core import TrainerCore, ITEMS
from test_core import MockBridge

trainer_app.TrainerWindow.connect_game = lambda self: None

QSettings("CellToSingularityTrainer", "Standalone").clear()
app = QApplication(sys.argv)
app.setFont(trainer_app.TrainerWindow._font(10))
win = trainer_app.TrainerWindow()
assert len(win.row_widgets) == len(ITEMS) == 11

# 字体：统一为微软雅黑 UI（缺失时回退微软雅黑）
assert win.font().family() in ("Microsoft YaHei UI", "Microsoft YaHei"), win.font().family()
assert win.monitor.font().family() in ("Microsoft YaHei UI", "Microsoft YaHei")

# 热键：默认全部未设置，可自行设定并清除
for item in ITEMS:
    assert win.hotkey_buttons[item.id].text() == "未设置", item.id
assert not win.hotkey_specs
assert win._register_hotkey("logits", trainer_app.MOD_CONTROL | trainer_app.MOD_ALT, 0x70)
assert win.hotkey_buttons["logits"].text().startswith("Ctrl+Alt+F1")
assert win._parse_hotkey_spec("3,112") == (3, 112)
assert win._parse_hotkey_spec("3,72") is None  # 保留隐藏热键
win.clear_all_hotkeys()
for item in ITEMS:
    assert win.hotkey_buttons[item.id].text() == "未设置", item.id

bridge = MockBridge()
core = TrainerCore(bridge)
core.connect()
win.core = core
win.refresh_monitor(force=True)

expected = {
    "main":   {"logits", "darwinium", "entropy", "ideas", "metabits", "knowledge"},
    "dino":   {"logits", "darwinium", "mutagen", "fossils"},
    "beyond": {"logits", "darwinium", "entropy", "dark"},
    "event":  {"logits", "darwinium", "event1", "event2"},
}
for scene, want in expected.items():
    bridge.scene = scene
    win.refresh_monitor(force=True)
    got = {item.id for item in ITEMS if not win.row_widgets[item.id].isHidden()}
    assert got == want, f"{scene}: visible {got} != {want}"
    assert f"场景：{core.scene_text()}" in win.monitor.toPlainText()

bridge.scene = "main"
win.refresh_monitor(force=True)
win.set_mode("add")
win.edits["knowledge"].setText("1000")
win.run_action("knowledge")
assert abs(bridge.read_double(bridge.bank + 0x50) - 1001000.0) < 1e-3
assert "已增加" in win.status.toPlainText()

win.set_mode("set")
win.edits["knowledge"].setText("77")
win.run_action("knowledge")
assert abs(bridge.read_double(bridge.bank + 0x50) - 77.0) < 1e-9
assert "已设为" in win.status.toPlainText()
assert not win.action_buttons["mutagen"].isEnabled()

win.probe_once()
assert "槽位6 g" in win.probe.toPlainText()
assert "知识（bank_g）" in win.probe.toPlainText()

win.save_game(True)
assert "backup" in bridge.saved

win.close()
QSettings("CellToSingularityTrainer", "Standalone").clear()
print("GUI_SMOKE_OK")
