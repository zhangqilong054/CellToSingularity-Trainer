"""Render the standalone trainer window offscreen to PNG for visual review.
Usage: python _probe/shot_gui.py <output_dir> [state]
"""
from __future__ import annotations
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "standalone"))

from PyQt5.QtCore import Qt, QSettings
from PyQt5.QtWidgets import QApplication
from PyQt5.QtGui import QFontDatabase
import trainer_app
import i18n
from trainer_core import TrainerCore
from test_core import MockBridge

# Avoid real connection
trainer_app.TrainerWindow.connect_game = lambda self: None
SETTINGS = QSettings("CellToSingularityTrainer", "Standalone")
SETTINGS.clear()
SETTINGS.setValue("language", "zh")
app = QApplication(sys.argv)
# Offscreen Qt has an empty font database; load the real Windows font for review renders.
if Path("C:/Windows/Fonts/msyh.ttc").exists():
    QFontDatabase.addApplicationFont("C:/Windows/Fonts/msyh.ttc")
app.setFont(trainer_app.TrainerWindow._font(10))
win = trainer_app.TrainerWindow()
win.setWindowTitle("Cell to Singularity Trainer")
win.resize(940, 760)
win.show()
app.processEvents()
win._fit_window_height()
app.processEvents()

out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / ".impeccable" / "review"
out_dir.mkdir(parents=True, exist_ok=True)

# Connected state with mock data
bridge = MockBridge()
core = TrainerCore(bridge)
core.connect()
win._on_connected(core, None)
win.refresh_monitor(force=True)

def shot(name):
    app.processEvents()
    win.grab().save(str(out_dir / name))
    print("saved", out_dir / name)

win._apply_theme("dark", persist=False)
shot("dark_main.png")
win.tabs.setCurrentWidget(win.advanced_page)
shot("dark_advanced.png")
win.tabs.setCurrentWidget(win.diag_page)
win.probe_once()
shot("dark_diag.png")
win._apply_theme("light", persist=False)
win.tabs.setCurrentWidget(win.main_page)
shot("light_main.png")
win.tabs.setCurrentWidget(win.advanced_page)
shot("light_advanced.png")
win.tabs.setCurrentWidget(win.diag_page)
shot("light_diag.png")
win.set_compact(True)
win.tabs.setCurrentWidget(win.main_page)
app.processEvents()
shot("light_compact.png")
win.set_compact(False)

SETTINGS.clear()
