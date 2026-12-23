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

from PyQt5.QtCore import (Qt, QThread, pyqtSignal, QTimer, QAbstractNativeEventFilter,
                          QSettings)
from PyQt5.QtGui import QFont, QFontDatabase
from PyQt5.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
                             QHBoxLayout, QGridLayout, QLabel, QLineEdit,
                             QPushButton, QTextEdit, QFrame, QMessageBox)

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bridge_client import MonoBridge, find_process_id, BridgeError
from trainer_core import TrainerCore, TrainerError, ITEMS, EXE_NAME, SCENE_NAMES

PROBE_LOG = (Path(sys.executable).parent if getattr(sys, "frozen", False)
             else Path(__file__).resolve().parent) / "probe_log.txt"

FONT_FAMILY = "Microsoft YaHei UI"
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x0001, 0x0002, 0x0004, 0x0008, 0x4000
HIDE_HOTKEY = (MOD_CONTROL | MOD_ALT, 0x48)  # Ctrl+Alt+H
CAPTURE_VKS = tuple(range(0x30, 0x3A)) + tuple(range(0x41, 0x5B)) + tuple(range(0x70, 0x88))


def vk_name(vk: int) -> str:
    if 0x30 <= vk <= 0x39 or 0x41 <= vk <= 0x5A:
        return chr(vk)
    if 0x70 <= vk <= 0x87:
        return f"F{vk - 0x6F}"
    return f"0x{vk:02X}"


def combo_label(mods: int, vk: int) -> str:
    parts = []
    if mods & MOD_CONTROL:
        parts.append("Ctrl")
    if mods & MOD_ALT:
        parts.append("Alt")
    if mods & MOD_SHIFT:
        parts.append("Shift")
    if mods & MOD_WIN:
        parts.append("Win")
    parts.append(vk_name(vk))
    return "+".join(parts)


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
        self.hotkey_specs = {}
        self._capture_id = None
        self._capture_rejected = False
        self._settings = QSettings("CellToSingularityTrainer", "Standalone")
        self._init_user32()
        self.hotkey_filter = HotkeyFilter(self._on_hotkey)
        QApplication.instance().installNativeEventFilter(self.hotkey_filter)
        self._build_ui()
        self.setFont(self._font(10))
        self._capture_timer = QTimer(self)
        self._capture_timer.setInterval(20)
        self._capture_timer.timeout.connect(self._poll_hotkey_capture)
        self._register_hide_hotkey()
        self._load_saved_hotkeys()
        self.setWindowTitle("Cell to Singularity 修改器（独立版）")
        self.resize(660, 760)
        self.monitor_timer = QTimer(self)
        self.monitor_timer.timeout.connect(self.refresh_monitor)
        self.monitor_timer.start(1500)
        QTimer.singleShot(300, self.connect_game)

    # ---------- 字体 / 全局热键 ----------
    @staticmethod
    def _font(size=10, bold=False):
        families = QFontDatabase().families()
        family = FONT_FAMILY if FONT_FAMILY in families else "Microsoft YaHei"
        font = QFont(family, size)
        if bold:
            font.setBold(True)
        return font

    def _init_user32(self):
        u32 = ctypes.WinDLL("user32", use_last_error=True)
        self.u32 = u32
        u32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
        u32.RegisterHotKey.restype = wintypes.BOOL
        u32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
        u32.UnregisterHotKey.restype = wintypes.BOOL
        u32.GetAsyncKeyState.argtypes = [ctypes.c_int]
        u32.GetAsyncKeyState.restype = ctypes.c_short

    def _register_hide_hotkey(self):
        mods, vk = HIDE_HOTKEY
        if self.u32.RegisterHotKey(None, 200, mods | MOD_NOREPEAT, vk):
            self.hotkeys[200] = "hide"

    def _hotkey_hid(self, item_id):
        for i, item in enumerate(ITEMS):
            if item.id == item_id:
                return 100 + i
        return 0

    def _item(self, item_id):
        for item in ITEMS:
            if item.id == item_id:
                return item
        return None

    def _item_label(self, item_id):
        item = self._item(item_id)
        if not item:
            return str(item_id)
        return self.core.label_for(item, self.current_scene) if self.core else item.label

    def _parse_hotkey_spec(self, raw):
        try:
            mods_s, vk_s = str(raw).split(",")
            mods, vk = int(mods_s), int(vk_s)
        except Exception:
            return None
        if mods < 0 or mods > 15 or vk not in CAPTURE_VKS:
            return None
        if mods == 0 and not (0x70 <= vk <= 0x87):
            return None
        if (mods, vk) == HIDE_HOTKEY:
            return None
        return mods, vk

    def _load_saved_hotkeys(self):
        for item in ITEMS:
            raw = self._settings.value(f"hotkey/{item.id}", "", type=str)
            spec = self._parse_hotkey_spec(raw)
            if spec:
                self._register_hotkey(item.id, spec[0], spec[1], persist=False)

    def _register_hotkey(self, item_id, mods, vk, persist=True):
        hid = self._hotkey_hid(item_id)
        old = self.hotkey_specs.get(item_id)
        if old:
            self.u32.UnregisterHotKey(None, hid)
            self.hotkeys.pop(hid, None)
        if not self.u32.RegisterHotKey(None, hid, mods | MOD_NOREPEAT, vk):
            if old and self.u32.RegisterHotKey(None, hid, old[0] | MOD_NOREPEAT, old[1]):
                self.hotkeys[hid] = item_id
            return False
        self.hotkey_specs[item_id] = (mods, vk)
        self.hotkeys[hid] = item_id
        self._update_hotkey_button(item_id)
        if persist:
            self._settings.setValue(f"hotkey/{item_id}", f"{mods},{vk}")
        return True

    def _update_hotkey_button(self, item_id):
        btn = self.hotkey_buttons.get(item_id)
        if not btn:
            return
        spec = self.hotkey_specs.get(item_id)
        if spec:
            btn.setText(combo_label(*spec) + "  改")
            btn.setStyleSheet("")
        else:
            btn.setText("未设置")
            btn.setStyleSheet("color: #888888;")

    def start_hotkey_capture(self, item_id):
        if self._capture_id:
            self._cancel_capture(quiet=True)
        self._capture_id = item_id
        self._capture_rejected = False
        btn = self.hotkey_buttons.get(item_id)
        if btn:
            btn.setText("按下组合键…")
        self._capture_timer.start()
        self.add_status(f"【{self._item_label(item_id)}】设置热键：按下组合键，Esc 取消。")

    def _cancel_capture(self, quiet=False):
        self._capture_timer.stop()
        item_id = self._capture_id
        self._capture_id = None
        self._capture_rejected = False
        if item_id:
            self._update_hotkey_button(item_id)
            if not quiet:
                self.add_status("已取消热键设置。")

    def _poll_hotkey_capture(self):
        if not self._capture_id:
            return
        u32 = self.u32
        if u32.GetAsyncKeyState(0x1B) & 0x8000:
            self._cancel_capture()
            return
        mods = 0
        if u32.GetAsyncKeyState(0x11) & 0x8000:
            mods |= MOD_CONTROL
        if u32.GetAsyncKeyState(0x12) & 0x8000:
            mods |= MOD_ALT
        if u32.GetAsyncKeyState(0x10) & 0x8000:
            mods |= MOD_SHIFT
        if (u32.GetAsyncKeyState(0x5B) & 0x8000) or (u32.GetAsyncKeyState(0x5C) & 0x8000):
            mods |= MOD_WIN
        vk = None
        for k in CAPTURE_VKS:
            if u32.GetAsyncKeyState(k) & 0x8000:
                vk = k
                break
        if vk is None:
            self._capture_rejected = False
            return
        if self._capture_rejected:
            return
        item_id = self._capture_id
        if mods == 0 and not (0x70 <= vk <= 0x87):
            self._capture_rejected = True
            self.add_status("字母/数字需搭配 Ctrl/Alt/Shift；F1–F24 可单按。")
            return
        if (mods, vk) == HIDE_HOTKEY:
            self._capture_rejected = True
            self.add_status("Ctrl+Alt+H 为保留热键。")
            return
        for other_id, spec in self.hotkey_specs.items():
            if other_id != item_id and spec == (mods, vk):
                self._capture_rejected = True
                self.add_status(f"已被【{self._item_label(other_id)}】占用。")
                return
        if not self._register_hotkey(item_id, mods, vk):
            self._capture_rejected = True
            self.add_status("注册热键失败（可能已被其他程序占用）。")
            return
        self._capture_timer.stop()
        self._capture_id = None
        self._capture_rejected = False
        self.add_status(f"【{self._item_label(item_id)}】热键：{combo_label(mods, vk)}")

    def clear_hotkey(self, item_id):
        hid = self._hotkey_hid(item_id)
        self.u32.UnregisterHotKey(None, hid)
        self.hotkeys.pop(hid, None)
        self.hotkey_specs.pop(item_id, None)
        self._settings.remove(f"hotkey/{item_id}")
        self._update_hotkey_button(item_id)

    def clear_all_hotkeys(self):
        if self._capture_id:
            self._cancel_capture(quiet=True)
        for item in ITEMS:
            if item.id in self.hotkey_specs:
                self.clear_hotkey(item.id)
        self.add_status("已清除全部热键。")

    def _on_hotkey(self, hid):
        target = self.hotkeys.get(hid)
        if target == "hide":
            self.hide_panel()
        elif isinstance(target, str):
            item = self._item(target)
            if item and self._is_visible(item):
                self.run_action(target)

    def closeEvent(self, event):
        if self._capture_id:
            self._cancel_capture(quiet=True)
        if hasattr(self, "_capture_timer"):
            self._capture_timer.stop()
        for hid in list(self.hotkeys):
            self.u32.UnregisterHotKey(None, hid)
        self.hotkeys.clear()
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
        title.setFont(self._font(13, bold=True))
        lay.addWidget(title)
        lay.addWidget(QLabel("输入数值后点击「增加 / 设为」，或使用已设置的热键；点击右侧热键可自行设置。"))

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
        self.monitor.setFont(self._font(9))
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
            hbtn = QPushButton("未设置")
            hbtn.setToolTip("点击设置热键，再次点击可修改")
            hbtn.clicked.connect(lambda _, item_id=item.id: self.start_hotkey_capture(item_id))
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
        self.btn_clear_hotkeys = QPushButton("清除热键")
        self.btn_clear_hotkeys.clicked.connect(self.clear_all_hotkeys)
        status_row.addWidget(self.btn_connect)
        status_row.addWidget(self.btn_hide)
        status_row.addWidget(self.btn_save)
        status_row.addWidget(self.btn_backup)
        status_row.addWidget(self.btn_clear_hotkeys)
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
        self.probe.setFont(self._font(9))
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
        app.setFont(TrainerWindow._font(10))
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
