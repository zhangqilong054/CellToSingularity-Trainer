"""
trainer_app.py - Standalone GUI for the Cell to Singularity trainer.

No Cheat Engine dependency. Ships mono_bridge.dll alongside the executable.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import datetime
import os
import sys
import traceback
from pathlib import Path

from PyQt5.QtCore import Qt, QThread, pyqtSignal, QTimer, QAbstractNativeEventFilter
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
                             QHBoxLayout, QGridLayout, QLabel, QLineEdit,
                             QPushButton, QTextEdit, QFrame, QMessageBox)

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bridge_client import MonoBridge, find_process_id, BridgeError
from trainer_core import TrainerCore, TrainerError, ITEMS, EXE_NAME, SCENE_NAMES

PROBE_LOG = (Path(sys.executable).parent if getattr(sys, "frozen", False)
             else Path(__file__).resolve().parent) / "probe_log.txt"


def dll_path() -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / "mono_bridge.dll"


class ConnectWorker(QThread):
    finished_signal = pyqtSignal(object, object)  # core or None, error str or None

    def __init__(self):
        super().__init__()
        self.core = TrainerCore(MonoBridge(0, dll_path()))

    def run(self):
        try:
            pid = find_process_id(EXE_NAME)
            if not pid:
                raise BridgeError(f"未找到游戏进程 {EXE_NAME}，请先启动游戏。")
            self.core.bridge.pid = pid
            self.core.connect()
            self.finished_signal.emit(self.core, None)
        except Exception as e:
            self.finished_signal.emit(None, str(e))


class HotkeyFilter(QAbstractNativeEventFilter):
    WM_HOTKEY = 0x0312

    def __init__(self, callback):
        super().__init__()
        self.callback = callback

    def nativeEvent(self, event_type, message):
        if event_type == "windows_generic_MSG":
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == self.WM_HOTKEY:
                self.callback(int(msg.wParam))
        return False, 0


class TrainerWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.core = None
        self.worker = None
        self.mode = "add"
        self.current_scene = "unknown"
        self.row_widgets = {}
        self.edits = {}
        self.action_buttons = {}
        self.hotkey_buttons = {}
        self.hotkeys = {}
        self.hotkey_filter = HotkeyFilter(self._on_hotkey)
        self._register_hotkeys()
        self._build_ui()
        self.setWindowTitle("Cell to Singularity 修改器（独立版）")
        self.resize(640, 720)
        self.monitor_timer = QTimer(self)
        self.monitor_timer.timeout.connect(self.refresh_monitor)
        self.monitor_timer.start(1500)
        QTimer.singleShot(300, self.connect_game)

    # ---------- 全局热键 ----------
    def _register_hotkeys(self):
        u32 = ctypes.WinDLL("user32", use_last_error=True)
        self.u32 = u32
        u32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
        u32.RegisterHotKey.restype = wintypes.BOOL
        u32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
        u32.UnregisterHotKey.restype = wintypes.BOOL
        QApplication.instance().installNativeEventFilter(self.hotkey_filter)
        for i in range(len(ITEMS)):
            hid = 100 + i
            if u32.RegisterHotKey(None, hid, 0x0002 | 0x0001, 0x70 + i):  # Ctrl+Alt+F1..F11
                self.hotkeys[hid] = i
        if u32.RegisterHotKey(None, 200, 0x0002 | 0x0001, 0x48):  # Ctrl+Alt+H
            self.hotkeys[200] = "hide"

    def _on_hotkey(self, hid):
        target = self.hotkeys.get(hid)
        if target == "hide":
            self.hide_panel()
        elif isinstance(target, int) and target < len(ITEMS):
            item = ITEMS[target]
            if self._is_visible(item):
                self.run_action(item.id)

    def closeEvent(self, event):
        for hid in list(self.hotkeys):
            self.u32.UnregisterHotKey(None, hid)
        QApplication.instance().removeNativeEventFilter(self.hotkey_filter)
        if self.core:
            self.core.disconnect()
        super().closeEvent(event)

    # ---------- UI ----------
    def _build_ui(self):
        root = QWidget()
        self.setCentralWidget(root)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(6)

        title = QLabel("Cell to Singularity 数值修改器（独立版）")
        title.setFont(QFont("Microsoft YaHei UI", 12, QFont.Bold))
        lay.addWidget(title)
        lay.addWidget(QLabel("输入数值后点击「增加 / 设为」或按 Ctrl+Alt+F1–F11；面板按场景只显示对应货币。"))

        mode_row = QHBoxLayout()
        mode_row.addWidget(QLabel("模式："))
        self.btn_add = QPushButton("增加")
        self.btn_set = QPushButton("设为")
        self.btn_add.clicked.connect(lambda: self.set_mode("add"))
        self.btn_set.clicked.connect(lambda: self.set_mode("set"))
        mode_row.addWidget(self.btn_add)
        mode_row.addWidget(self.btn_set)
        mode_row.addWidget(QLabel("（诱变剂 / 暗物质仅支持增加）"))
        mode_row.addStretch(1)
        lay.addLayout(mode_row)

        self.monitor = QTextEdit()
        self.monitor.setReadOnly(True)
        self.monitor.setMaximumHeight(76)
        self.monitor.setFont(QFont("Consolas", 9))
        lay.addWidget(self.monitor)

        head = QHBoxLayout()
        head.addWidget(QLabel("货币"), 1)
        head.addWidget(QLabel("数量"), 2)
        head.addWidget(QLabel("操作"), 1)
        head.addWidget(QLabel("热键"), 1)
        lay.addLayout(head)

        self.rows_box = QVBoxLayout()
        self.rows_box.setSpacing(3)
        for i, item in enumerate(ITEMS):
            row = QWidget()
            grid = QHBoxLayout(row)
            grid.setContentsMargins(0, 0, 0, 0)
            label = QLabel(item.label)
            edit = QLineEdit(item.default)
            btn = QPushButton("增加")
            hbtn = QLabel(f"Ctrl+Alt+F{i + 1}")
            hbtn.setAlignment(Qt.AlignCenter)
            grid.addWidget(label, 1)
            grid.addWidget(edit, 2)
            grid.addWidget(btn, 1)
            grid.addWidget(hbtn, 1)
            btn.clicked.connect(lambda _, item_id=item.id: self.run_action(item_id))
            self.rows_box.addWidget(row)
            self.row_widgets[item.id] = row
            self.edits[item.id] = edit
            self.action_buttons[item.id] = btn
            self.hotkey_buttons[item.id] = hbtn
        lay.addLayout(self.rows_box)

        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        lay.addWidget(line)

        status_row = QHBoxLayout()
        self.btn_connect = QPushButton("连接 / 重连")
        self.btn_connect.clicked.connect(self.connect_game)
        self.btn_hide = QPushButton("隐藏 (Ctrl+Alt+H)")
        self.btn_hide.clicked.connect(self.hide_panel)
        self.btn_save = QPushButton("立即保存")
        self.btn_save.clicked.connect(lambda: self.save_game(False))
        self.btn_backup = QPushButton("深度备份")
        self.btn_backup.clicked.connect(lambda: self.save_game(True))
        status_row.addWidget(self.btn_connect)
        status_row.addWidget(self.btn_hide)
        status_row.addWidget(self.btn_save)
        status_row.addWidget(self.btn_backup)
        status_row.addStretch(1)
        lay.addLayout(status_row)

        self.status = QTextEdit()
        self.status.setReadOnly(True)
        self.status.setMaximumHeight(60)
        lay.addWidget(self.status)

        probe_row = QHBoxLayout()
        probe_row.addWidget(QLabel("Cry 槽位只读探测"))
        btn_probe = QPushButton("探测一次")
        btn_probe.clicked.connect(self.probe_once)
        btn_export = QPushButton("导出日志")
        btn_export.clicked.connect(self.export_probe)
        probe_row.addWidget(btn_probe)
        probe_row.addWidget(btn_export)
        probe_row.addStretch(1)
        lay.addLayout(probe_row)
        self.probe = QTextEdit()
        self.probe.setReadOnly(True)
        self.probe.setMaximumHeight(180)
        self.probe.setFont(QFont("Consolas", 9))
        self.probe.setText("点击「探测一次」读取 Cry 的 8 个槽位（纯只读）。")
        lay.addWidget(self.probe)

    def add_status(self, text):
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        self.status.append(f"[{ts}] {text}")

    def set_mode(self, mode):
        self.mode = mode
        self.btn_add.setStyleSheet("background:#d0e4ff;" if mode == "add" else "")
        self.btn_set.setStyleSheet("background:#d0e4ff;" if mode == "set" else "")
        for item in ITEMS:
            supported = not (mode == "set" and item.kind in ("mutagen", "dark"))
            self.action_buttons[item.id].setText("设为" if mode == "set" else "增加")
            self.action_buttons[item.id].setEnabled(supported)

    def hide_panel(self):
        self.hide()
        # 双击托盘不可用时，用 Ctrl+Alt+H 恢复（全局热键仍注册）

    def _is_visible(self, item):
        if self.current_scene in ("unknown", "other"):
            return True
        return "all" in item.scenes or self.current_scene in item.scenes

    def apply_scene_layout(self, kind):
        if kind == self.current_scene:
            return
        self.current_scene = kind
        for item in ITEMS:
            vis = self._is_visible(item)
            self.row_widgets[item.id].setVisible(vis)
            self.edits[item.id].setEnabled(vis)
            self.action_buttons[item.id].setEnabled(vis)
            self.hotkey_buttons[item.id].setEnabled(vis)
            self.row_widgets[item.id].layout().itemAt(0).widget().setText(
                self.core.label_for(item, kind) if self.core else item.label)
        self.set_mode(self.mode)
        if kind not in ("unknown", "other"):
            self.add_status(f"场景切换：{SCENE_NAMES.get(kind, kind)}，已显示对应货币。")
        self.adjustSize()

    # ---------- 操作 ----------
    def connect_game(self):
        if self.worker and self.worker.isRunning():
            return
        self.btn_connect.setEnabled(False)
        self.worker = ConnectWorker()
        self.worker.finished_signal.connect(self._on_connected)
        self.worker.start()

    def _on_connected(self, core, err):
        self.btn_connect.setEnabled(True)
        if err:
            self.add_status(f"连接失败：{err}")
            self.monitor.setText("未连接")
            return
        self.core = core
        self.add_status(f"已连接（PID {core.pid}），Mono 已就绪。")
        self.refresh_monitor(force=True)

    def refresh_monitor(self, force=False):
        if not self.core or not self.core.ready:
            if force:
                self.monitor.setText("未连接")
            return
        try:
            self.apply_scene_layout(self.core.scene_kind())
            self.monitor.setText(self.core.monitor_text())
        except Exception as e:
            self.monitor.setText(f"监视读取失败：{e}")

    def run_action(self, item_id):
        if not self.core or not self.core.ready:
            self.add_status("失败：尚未连接游戏。")
            return
        try:
            msg = self.core.execute(item_id, self.edits[item_id].text(), self.mode == "set")
            self.add_status(msg)
        except (TrainerError, ValueError, BridgeError) as e:
            self.add_status(f"失败：{e}")
        except Exception as e:
            self.add_status(f"失败（异常）：{e}")
        self.refresh_monitor(force=True)

    def save_game(self, deep: bool):
        if not self.core or not self.core.ready:
            self.add_status("失败：尚未连接游戏。")
            return
        try:
            self.add_status(self.core.save_game(deep))
        except Exception as e:
            self.add_status(f"失败：{e}")

    def probe_once(self):
        if not self.core or not self.core.ready:
            self.add_status("失败：尚未连接游戏。")
            return
        try:
            lines = self.core.probe_lines()
            self.probe.setText("\n".join(lines))
        except Exception as e:
            self.add_status(f"探测失败：{e}")

    def export_probe(self):
        text = self.probe.toPlainText()
        if not text or "点击「探测一次」" in text:
            self.add_status("暂无探测记录可导出。")
            return
        try:
            with PROBE_LOG.open("a", encoding="utf-8") as f:
                f.write(text + "\n" + "-" * 60 + "\n")
            self.add_status(f"已导出探测日志：{PROBE_LOG}")
        except Exception as e:
            self.add_status(f"导出失败：{e}")


def main():
    try:
        app = QApplication(sys.argv)
        win = TrainerWindow()
        win.show()
        sys.exit(app.exec_())
    except Exception:
        log = (Path(sys.executable).parent if getattr(sys, "frozen", False)
               else Path(__file__).resolve().parent) / "trainer_error.log"
        log.write_text(traceback.format_exc(), encoding="utf-8")
        raise


if __name__ == "__main__":
    main()
