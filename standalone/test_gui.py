"""Offscreen GUI smoke test for trainer_app.py (no game or CE required)."""
from __future__ import annotations

import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))

from PyQt5.QtWidgets import QApplication
import trainer_app
from trainer_core import TrainerCore, ITEMS
from test_core import MockBridge

trainer_app.TrainerWindow.connect_game = lambda self: None

app = QApplication(sys.argv)
win = trainer_app.TrainerWindow()
assert len(win.row_widgets) == len(ITEMS) == 11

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
print("GUI_SMOKE_OK")
