"""
trainer_app.py - Standalone GUI for the Cell to Singularity trainer.

No Cheat Engine dependency. Ships mono_bridge.dll alongside the executable.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import datetime
import math
import string
import sys
import traceback
from pathlib import Path

from PyQt5.QtCore import (Qt, QThread, pyqtSignal, QTimer, QAbstractNativeEventFilter,
                          QSettings, QAbstractTableModel, QModelIndex, QRect, QRectF, QPointF)
from PyQt5.QtGui import (QFont, QFontDatabase, QColor, QIcon, QPixmap, QPainter,
                         QLinearGradient, QBrush, QPen, QPainterPath)
from PyQt5.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
                             QHBoxLayout, QLabel, QLineEdit, QPushButton,
                             QPlainTextEdit, QTableView, QHeaderView,
                             QAbstractItemView, QTabWidget, QMenu, QTableWidget,
                             QTableWidgetItem, QSystemTrayIcon, QSizePolicy,
                             QMessageBox, QFrame, QStyledItemDelegate)

sys.path.insert(0, str(Path(__file__).resolve().parent))
import i18n
from i18n import tr
from bridge_client import MonoBridge, find_process_id, BridgeError
from trainer_core import (TrainerCore, TrainerError, ITEMS, ITEM_BY_ID, EXE_NAME,
                          GAME_VERSION, check_save_version, scene_name, row_hint,
                          item_label, item_available, parse_amount)

PROBE_LOG = (Path(sys.executable).parent if getattr(sys, "frozen", False)
             else Path(__file__).resolve().parent) / "probe_log.txt"

FONT_FAMILY = "Microsoft YaHei UI"
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x0001, 0x0002, 0x0004, 0x0008, 0x4000
HIDE_HOTKEY = (MOD_CONTROL | MOD_ALT, 0x48)  # Ctrl+Alt+H
CAPTURE_VKS = tuple(range(0x30, 0x3A)) + tuple(range(0x41, 0x5B)) + tuple(range(0x70, 0x88))

COL_NAME, COL_VALUE, COL_INPUT, COL_ACTION, COL_HOTKEY = range(5)


def table_headers():
    """表头文案（随语言切换）。"""
    return (tr("货币", "Currency"), tr("当前值", "Value"), tr("输入", "Input"),
            tr("操作", "Action"), tr("热键", "Hotkey"))
ROW_HEIGHT = 46
COMPACT_ROW_HEIGHT = 34
HEADER_HEIGHT = 32
DEFAULT_SIZE = (920, 740)
APP_VERSION = "52_46"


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


def infer_status_level(text: str) -> str:
    s = str(text or "")
    if s.startswith(("失败", "Failed")) or "占用" in s or "无效" in s or "in use" in s:
        return "err"
    if s.startswith("已") and "取消" not in s:
        return "ok"
    if "已增加" in s or "已设为" in s:
        return "ok"
    if s.startswith(("Added ", "Set to ", "Cleared ", "Connected", "Deep backup", "Save requested")):
        return "ok"
    return "info"


def system_dark_theme() -> bool:
    try:
        import winreg
        key = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            val, _ = winreg.QueryValueEx(k, "AppsUseLightTheme")
            return int(val) == 0
    except Exception:
        return False


def theme_palette(dark: bool) -> dict:
    """One cosmic-tinted palette shared by QSS and the custom item delegate."""
    if dark:
        return dict(
            # Required anchor tokens (also asserted by test_gui.py).
            window="#1e1f22",
            # Layered surfaces: deep-field indigo slate, not generic flat grey.
            band="#191d29", surface="#202533", elevated="#272e40", row="#222838",
            row_alt="#252c3c", row_locked="#1c202b", input="#171b26",
            border="#31394e", hairline="#2b3244", disabled_border="#2b3142",
            text="#edf1fa", muted="#98a3bc", disabled_text="#6a738b",
            disabled_bg="#1b1f2b", header="#1b202c", hover="#2e374c",
            pressed="#333e56",
            # Bioluminescent teal — the single live/primary accent.
            accent="#2dd4bf", accent_hover="#14b8a6", accent_soft="#143c3b",
            accent_text="#052e2b",
            # Violet & amber appear only with meaning (scene chip, mode / busy).
            scene_soft="#2a2547", scene_text="#b9a8ff",
            mode_soft="#3a2d16", mode_text="#f0b429",
            ok="#4ade80", err="#f87171",
            dot_on="#2dd4bf", busy="#f0b429", off="#5c657d",
            channel_icon="#3ddbc8", channel_locked="#49536c",
            value_live="#e9fff9", value_locked="#6a738b",
            flash="#1c4d48",
        )
    return dict(
        window="#f4f5f7",
        band="#e9eef7", surface="#ffffff", elevated="#f7f9fd", row="#ffffff",
        row_alt="#f8fafd", row_locked="#fafbfd", input="#f2f5fa",
        border="#d6dfec", hairline="#e6ecf5", disabled_border="#e4e9f1",
        text="#172033", muted="#5d6982", disabled_text="#9aa4b8",
        disabled_bg="#f3f5f9", header="#eef2f8", hover="#e8eef7",
        pressed="#dde6f2",
        accent="#0f8f83", accent_hover="#0b776d", accent_soft="#d8f3ee",
        accent_text="#ffffff",
        scene_soft="#ebe6fc", scene_text="#5b3ec9",
        mode_soft="#fdf2d9", mode_text="#9a6400",
        ok="#15803d", err="#dc2626",
        dot_on="#0f8f83", busy="#c47a06", off="#9aa4b8",
        channel_icon="#0f8f83", channel_locked="#aab4c6",
        value_live="#0c4a44", value_locked="#9aa4b8",
        flash="#d8f3ee",
    )


def build_qss(dark: bool) -> str:
    return string.Template(QSS_TEMPLATE).substitute(theme_palette(dark))


QSS_TEMPLATE = r"""
QMainWindow { background: $window; }
QWidget { color: $text; }

/* ---- Header band: the console's core identity ---- */
QWidget#headerBand {
    background: $band;
    border: 1px solid $border;
    border-radius: 10px;
}
QLabel#appTitle { color: $text; font-weight: bold; font-size: 13px; }
QLabel#appSub { color: $muted; font-size: 9px; }
QLabel#versionChip {
    background: $elevated; color: $muted; border: 1px solid $border;
    border-radius: 5px; padding: 2px 6px; font-size: 8px; font-weight: bold;
}
QWidget#coreModule {
    background: $surface; border: 1px solid $border; border-radius: 8px;
}
QLabel#connDot {
    background: $off; border-radius: 5px; min-width: 10px; max-width: 10px;
    min-height: 10px; max-height: 10px; margin-left: 2px;
}
QLabel#connDot[state="on"] { background: $dot_on; }
QLabel#connDot[state="busy"] { background: $busy; }
QLabel#connText { color: $text; font-weight: bold; font-size: 10px; }
QLabel#sceneText {
    background: $scene_soft; color: $scene_text; border-radius: 5px;
    padding: 3px 9px; font-size: 9px; font-weight: bold;
}

/* ---- Tabs ---- */
QTabWidget::pane {
    border: 1px solid $border; border-radius: 10px; background: $surface; top: -1px;
}
QTabBar::tab { background: transparent; color: $muted; padding: 7px 18px; border: none; }
QTabBar::tab:selected { color: $accent; border-bottom: 2px solid $accent; font-weight: bold; }
QTabBar::tab:hover:!selected { color: $text; }

/* ---- Mode segmented control ---- */
QWidget#modeGroup {
    background: $elevated; border: 1px solid $border; border-radius: 8px; padding: 2px;
}
QLabel#modeLabel { color: $muted; font-weight: bold; font-size: 10px; }
QPushButton[seg="true"] {
    background: transparent; border: 1px solid transparent; border-radius: 6px;
    padding: 4px 14px; color: $muted; font-weight: bold;
}
QPushButton[seg="true"]:hover { color: $text; }
QPushButton[seg="true"]:checked {
    background: $accent; border-color: $accent; color: $accent_text;
}
QLabel#hintLabel, QLabel#diagHint, QLabel#statusHint, QLabel#probeSummary, QLabel#logLabel {
    color: $muted;
}
QLabel#statusHint { padding-right: 8px; }
QLabel#sectionLabel { color: $muted; font-size: 9px; font-weight: bold; }

/* ---- Cell backdrops (match delegate-painted channel strip) ---- */
QWidget#cellWrap { background: $row; }
QWidget#cellWrap[tone="alt"] { background: $row_alt; }
QWidget#cellWrap[tone="locked"] { background: $row_locked; }
QWidget#cellWrap[tone="flash"] { background: $flash; }
QLabel#headerEmblem, QLabel#coreEmblem { background: transparent; }

/* ---- Channel table ---- */
QTableView {
    background: $surface; color: $text; border: 1px solid $border;
    border-radius: 8px; gridline-color: $hairline;
}
QHeaderView::section {
    background: $header; color: $muted; border: none;
    border-bottom: 1px solid $border; padding: 6px 8px; font-size: 9px; font-weight: bold;
}
QTableWidget {
    background: $surface; color: $text; border: 1px solid $border;
    border-radius: 8px; gridline-color: $hairline;
}

/* ---- Inputs ---- */
QLineEdit {
    background: $input; border: 1px solid $border; border-radius: 6px;
    padding: 4px 9px; color: $text;
    selection-background-color: $accent; selection-color: $accent_text;
}
QLineEdit:focus { border: 1px solid $accent; }
QLineEdit:disabled { background: $disabled_bg; color: $disabled_text; border-color: $disabled_border; }

/* ---- Buttons ---- */
QPushButton {
    background: $elevated; border: 1px solid $border; border-radius: 7px;
    padding: 6px 13px; color: $text;
}
QPushButton:hover { background: $hover; }
QPushButton:pressed { background: $pressed; }
QPushButton:disabled { background: $disabled_bg; color: $disabled_text; border-color: $disabled_border; }
QPushButton:checked { background: $accent_soft; border-color: $accent; color: $accent; }
QPushButton[primary="true"] {
    background: $accent; color: $accent_text; border: 1px solid $accent; font-weight: bold;
}
QPushButton[primary="true"]:hover { background: $accent_hover; }
QPushButton[primary="true"]:disabled {
    background: $disabled_bg; color: $disabled_text; border-color: $disabled_border;
}
QPushButton[modeBtn="true"] {
    background: $mode_soft; color: $mode_text; border: 1px solid $mode_soft; font-weight: bold;
}
QPushButton[rowAction="true"] { padding: 4px 10px; font-weight: bold; }
QPushButton[hotkey="true"] { padding: 4px 7px; color: $muted; }
QPushButton[hotkey="true"][assigned="true"] { color: $accent; border-color: $accent; }

QFrame#divider { background: $border; max-width: 1px; min-width: 1px; }
QFrame#sep { background: $hairline; height: 1px; max-height: 1px; }

/* ---- Status bar ---- */
QStatusBar { background: $band; border-top: 1px solid $border; }
QStatusBar::item { border: none; }
QLabel#statusLabel { padding: 3px 6px; color: $muted; }
QLabel#statusLabel[level="ok"] { color: $ok; }
QLabel#statusLabel[level="err"] { color: $err; }

QMenu { background: $elevated; border: 1px solid $border; padding: 5px; border-radius: 8px; }
QMenu::item { padding: 6px 24px; border-radius: 5px; }
QMenu::item:selected { background: $accent_soft; color: $text; }
QMenu::item:disabled { color: $disabled_text; }
QToolTip { background: $elevated; color: $text; border: 1px solid $border; padding: 4px 6px; }
"""


# Silhouettes echo the game's official currency icons (cell-to-singularity.fandom.com),
# redrawn as authored single-stroke vector glyphs.
CHANNEL_GLYPHS = {
    "logits": "plus", "darwinium": "cube", "entropy": "entropy",
    "ideas": "bulb", "metabits": "datacube", "knowledge": "amber",
    "mutagen": "mutagen", "fossils": "ammonite", "stardust": "starcluster",
    "dark": "darkmatter", "event1": "ring_a", "event2": "ring_b",
}


def _star4(p: QPainter, cx: float, cy: float, r: float):
    """A four-point sparkle used by Stardust / exploration currencies."""
    path = QPainterPath()
    mid = r * 0.22
    path.moveTo(cx, cy - r)
    path.quadTo(cx + mid * 0.4, cy - mid * 0.4, cx + r, cy)
    path.quadTo(cx + mid * 0.4, cy + mid * 0.4, cx, cy + r)
    path.quadTo(cx - mid * 0.4, cy + mid * 0.4, cx - r, cy)
    path.quadTo(cx - mid * 0.4, cy - mid * 0.4, cx, cy - r)
    path.closeSubpath()
    p.drawPath(path)


def _iso_cube(p: QPainter, cx: float, cy: float, s: float):
    """Isometric cube outline with its three interior edges."""
    k = 0.866
    top = QPointF(cx, cy - s)
    ur = QPointF(cx + s * k, cy - s * 0.5)
    lr = QPointF(cx + s * k, cy + s * 0.5)
    bot = QPointF(cx, cy + s)
    ll = QPointF(cx - s * k, cy + s * 0.5)
    ul = QPointF(cx - s * k, cy - s * 0.5)
    p.drawPolygon([top, ur, lr, bot, ll, ul])
    p.drawLine(QPointF(cx, cy), top)
    p.drawLine(QPointF(cx, cy), ll)
    p.drawLine(QPointF(cx, cy), lr)


def draw_channel_glyph(p: QPainter, cx: float, cy: float, glyph: str,
                       color: QColor, size: float = 9.0):
    """Draw a small authored vector glyph in one consistent stroke weight.

    Silhouettes follow the game's currency icons (Logits block-cross, Darwinium
    cube, Entropy radiating arrows, Ideas bulb, Metabits data cube, Knowledge
    amber, Mutagen spiked orb, Fossil ammonite, Dark Matter three orbs, Stardust
    sparkles) without reproducing the original artwork.
    """
    p.save()
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setPen(QPen(color, 1.45, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(Qt.NoBrush)
    g = glyph
    if g == "plus":
        # Logits: chunky 3D block cross.
        a, b = size * 0.34, size * 0.98
        pts = [
            (cx - a, cy - b), (cx + a, cy - b), (cx + a, cy - a),
            (cx + b, cy - a), (cx + b, cy + a), (cx + a, cy + a),
            (cx + a, cy + b), (cx - a, cy + b), (cx - a, cy + a),
            (cx - b, cy + a), (cx - b, cy - a), (cx - a, cy - a),
        ]
        p.drawPolygon([QPointF(x, y) for x, y in pts])
        p.drawLine(QPointF(cx - a, cy - a), QPointF(cx + a, cy - a))
        p.drawLine(QPointF(cx - a, cy - a), QPointF(cx - a, cy + a))
    elif g == "cube":
        # Darwinium: lavender/pink isometric cube.
        _iso_cube(p, cx, cy, size * 0.92)
    elif g == "entropy":
        # Entropy: central orb with three radiating arrows.
        p.drawEllipse(QPointF(cx, cy), size * 0.34, size * 0.34)
        p.setBrush(QBrush(color))
        p.drawEllipse(QPointF(cx, cy), size * 0.14, size * 0.14)
        p.setBrush(Qt.NoBrush)
        for ang in (-30, 90, 210):
            rad = math.radians(ang)
            dx, dy = math.cos(rad), math.sin(rad)
            x0, y0 = cx + dx * size * 0.46, cy + dy * size * 0.46
            x1, y1 = cx + dx * size * 1.08, cy + dy * size * 1.08
            p.drawLine(QPointF(x0, y0), QPointF(x1, y1))
            # arrowhead wings
            for side in (-1, 1):
                ar = rad + math.radians(145 * side)
                p.drawLine(QPointF(x1, y1),
                           QPointF(x1 + math.cos(ar) * size * 0.34,
                                   y1 + math.sin(ar) * size * 0.34))
    elif g == "bulb":
        # Ideas: glowing lightbulb.
        top_cy = cy - size * 0.28
        p.drawArc(QRectF(cx - size * 0.55, top_cy - size * 0.55,
                         size * 1.1, size * 1.1), 145, 250)
        p.drawLine(QPointF(cx - size * 0.47, cy + size * 0.02),
                   QPointF(cx - size * 0.24, cy + size * 0.42))
        p.drawLine(QPointF(cx + size * 0.47, cy + size * 0.02),
                   QPointF(cx + size * 0.24, cy + size * 0.42))
        p.drawLine(QPointF(cx - size * 0.24, cy + size * 0.42),
                   QPointF(cx + size * 0.24, cy + size * 0.42))
        p.drawLine(QPointF(cx - size * 0.22, cy + size * 0.62),
                   QPointF(cx + size * 0.22, cy + size * 0.62))
        p.drawLine(QPointF(cx - size * 0.16, cy + size * 0.82),
                   QPointF(cx + size * 0.16, cy + size * 0.82))
        # filament
        p.drawPolyline([QPointF(cx - size * 0.2, cy + size * 0.4),
                        QPointF(cx, cy - size * 0.12),
                        QPointF(cx + size * 0.2, cy + size * 0.4)])
    elif g == "datacube":
        # Metabits: data cube with vertical binary columns.
        _iso_cube(p, cx, cy, size * 0.92)
        for dx in (-0.30, 0.0, 0.30):
            p.drawLine(QPointF(cx + size * dx, cy - size * 0.36),
                       QPointF(cx + size * dx, cy + size * 0.36))
    elif g == "amber":
        # Knowledge: faceted amber gem with glowing core.
        pts = []
        for i in range(5):
            ang = math.radians(-90 + i * 72)
            pts.append(QPointF(cx + math.cos(ang) * size * 0.95,
                               cy + math.sin(ang) * size * 0.95))
        p.drawPolygon(pts)
        p.drawEllipse(QPointF(cx, cy), size * 0.36, size * 0.36)
        p.setBrush(QBrush(color))
        p.setPen(Qt.NoPen)
        p.drawEllipse(QPointF(cx, cy), size * 0.16, size * 0.16)
    elif g == "mutagen":
        # Mutagen: spiked circular cell with luminous centre.
        lobes = 6
        path = QPainterPath()
        for i in range(lobes * 8 + 1):
            a = 2 * math.pi * i / (lobes * 8)
            r = size * (0.68 + 0.30 * math.cos(lobes * a))
            pt = QPointF(cx + math.cos(a) * r, cy + math.sin(a) * r)
            if i == 0:
                path.moveTo(pt)
            else:
                path.lineTo(pt)
        p.drawPath(path)
        p.drawEllipse(QPointF(cx, cy), size * 0.34, size * 0.34)
    elif g == "ammonite":
        # Fossil: coiled ammonite shell with segmented ridges.
        path = QPainterPath()
        turns = 2.15
        steps = 44
        for i in range(steps + 1):
            t = i / steps
            a = -math.pi * 0.5 + t * turns * 2 * math.pi
            r = size * (0.08 + 0.92 * t)
            pt = QPointF(cx + math.cos(a) * r, cy + math.sin(a) * r)
            if i == 0:
                path.moveTo(pt)
            else:
                path.lineTo(pt)
        p.drawPath(path)
        for t in (0.58, 0.74, 0.88, 1.0):
            a = -math.pi * 0.5 + t * turns * 2 * math.pi
            r1, r2 = size * (0.08 + 0.92 * (t - 0.09)), size * (0.08 + 0.92 * t)
            p.drawLine(QPointF(cx + math.cos(a) * r1, cy + math.sin(a) * r1),
                       QPointF(cx + math.cos(a) * r2, cy + math.sin(a) * r2))
    elif g == "darkmatter":
        # Dark Matter: large dark orb with two satellite orbs.
        p.drawEllipse(QPointF(cx - size * 0.22, cy + size * 0.05),
                      size * 0.62, size * 0.62)
        p.drawEllipse(QPointF(cx + size * 0.62, cy - size * 0.58),
                      size * 0.26, size * 0.26)
        p.drawEllipse(QPointF(cx + size * 0.58, cy + size * 0.56),
                      size * 0.38, size * 0.38)
        p.setBrush(QBrush(color))
        p.setPen(Qt.NoPen)
        p.drawEllipse(QPointF(cx - size * 0.22, cy + size * 0.05), 1.3, 1.3)
    elif g == "starcluster":
        # Stardust / exploration: three four-point sparkles.
        p.setBrush(QBrush(color))
        p.setPen(Qt.NoPen)
        _star4(p, cx - size * 0.34, cy + size * 0.14, size * 0.82)
        _star4(p, cx + size * 0.52, cy - size * 0.42, size * 0.44)
        _star4(p, cx + size * 0.58, cy + size * 0.55, size * 0.30)
    elif g in ("ring_a", "ring_b"):
        # Exploration event currencies change per event: neutral concentric ring.
        p.drawEllipse(QPointF(cx, cy), size * 0.9, size * 0.9)
        p.drawEllipse(QPointF(cx, cy), size * 0.45, size * 0.45)
        ang = -45 if g == "ring_a" else 135
        rad = math.radians(ang)
        p.setBrush(QBrush(color))
        p.setPen(Qt.NoPen)
        p.drawEllipse(QPointF(cx + math.cos(rad) * size * 0.9,
                              cy + math.sin(rad) * size * 0.9), 1.8, 1.8)
    p.restore()


def make_core_emblem(size: int, palette: dict) -> QPixmap:
    """Drawn cell-to-singularity sigil — orbital rings around a luminous core."""
    d = size * 2  # 2x for crisp HiDPI
    pix = QPixmap(d, d)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing, True)
    c = QColor(palette["accent"])
    v = QColor(palette["scene_text"])
    cx = cy = d / 2.0
    p.setPen(QPen(v, 1.8 * 2))
    p.setBrush(Qt.NoBrush)
    p.drawEllipse(QPointF(cx, cy), d * 0.40, d * 0.18)
    p.save()
    p.translate(cx, cy)
    p.rotate(-32)
    p.drawEllipse(QPointF(0, 0), d * 0.40, d * 0.18)
    p.restore()
    p.setPen(QPen(c, 2.0 * 2))
    p.drawEllipse(QPointF(cx, cy), d * 0.24, d * 0.24)
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(c))
    p.drawEllipse(QPointF(cx, cy), d * 0.11, d * 0.11)
    p.setBrush(QBrush(v))
    p.drawEllipse(QPointF(cx + d * 0.34, cy - d * 0.14), 2.6 * 2, 2.6 * 2)
    p.end()
    return pix


class ChannelDelegate(QStyledItemDelegate):
    """Paints the channel strip: authored glyph + label, and live tabular values."""

    def __init__(self, model: "RowTableModel", palette_getter, parent=None):
        super().__init__(parent)
        self.model = model
        self.palette_getter = palette_getter

    def paint(self, painter, option, index):
        c = self.palette_getter()
        row, col = index.row(), index.column()
        item = self.model._item(row)
        if item is None:
            return super().paint(painter, option, index)
        iid = item.id
        active = self.model.connected and self.model.available.get(iid, True)
        flashed = self.model.flash_item == iid
        if flashed:
            bg = QColor(c["flash"])
        else:
            bg = QColor(c["row"] if row % 2 == 0 else c["row_alt"])
            if not active:
                bg = QColor(c["row_locked"])
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setPen(Qt.NoPen)
        painter.setBrush(bg)
        rect = option.rect
        painter.drawRect(rect)
        # hairline between channels
        painter.setPen(QColor(c["hairline"]))
        painter.drawLine(rect.left(), rect.bottom() - 1, rect.right(), rect.bottom() - 1)

        if col == COL_NAME:
            glyph = CHANNEL_GLYPHS.get(iid, "plus")
            gx = rect.left() + 17
            gy = rect.center().y()
            gcol = QColor(c["channel_icon"] if active else c["channel_locked"])
            draw_channel_glyph(painter, gx, gy, glyph, gcol)
            painter.setPen(QColor(c["text"] if active else c["disabled_text"]))
            font = painter.font()
            font.setBold(active)
            painter.setFont(font)
            painter.drawText(rect.adjusted(34, 0, -10, 0), int(Qt.AlignVCenter | Qt.AlignLeft),
                             str(index.data(Qt.DisplayRole) or ""))
        elif col == COL_VALUE:
            txt = str(index.data(Qt.DisplayRole) or "")
            painter.setPen(QColor(c["value_live"] if active and self.model.connected
                                  else c["value_locked"]))
            font = painter.font()
            font.setBold(active and self.model.connected)
            painter.setFont(font)
            painter.drawText(rect.adjusted(6, 0, -16, 0), int(Qt.AlignVCenter | Qt.AlignRight), txt)
        else:
            painter.restore()
            return super().paint(painter, option, index)
        painter.restore()


def dll_path() -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / "mono_bridge.dll"


def make_app_icon() -> QIcon:
    pix = QPixmap(64, 64)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing, True)
    grad = QLinearGradient(0, 0, 64, 64)
    grad.setColorAt(0.0, QColor("#191d29"))
    grad.setColorAt(1.0, QColor("#272e40"))
    p.setBrush(QBrush(grad))
    p.setPen(QPen(QColor("#31394e"), 2))
    p.drawRoundedRect(3, 3, 58, 58, 15, 15)
    p.end()
    em = make_core_emblem(22, theme_palette(True))
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.drawPixmap(10, 10, em)
    p.end()
    return QIcon(pix)


class ConnectWorker(QThread):
    finished_signal = pyqtSignal(object, object)  # core or None, error str or None

    def __init__(self):
        super().__init__()
        self.core = TrainerCore(MonoBridge(0, dll_path()))

    def run(self):
        try:
            pid = find_process_id(EXE_NAME)
            if not pid:
                raise BridgeError(tr("未找到游戏进程 {exe}，请先启动游戏。",
                                     "Game process {exe} not found; start the game first.", exe=EXE_NAME))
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


QUICK_FILLS = (
    ("x10", "×10", "×10"),
    ("1e6", "设为 1e6", "Set to 1e6"),
    ("1e9", "设为 1e9", "Set to 1e9"),
    ("default", "恢复默认", "Restore default"),
)


class AmountEdit(QLineEdit):
    """Numeric input: Enter executes, focus selects all, right-click quick fills."""

    def __init__(self, default_value, parent=None):
        super().__init__(parent)
        self.default_value = str(default_value)
        self.setText(self.default_value)
        self.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.setToolTip(tr("输入数值后按回车执行；右键可快捷填充",
                           "Enter a value and press Enter; right-click for quick fill"))

    def focusInEvent(self, event):
        super().focusInEvent(event)
        QTimer.singleShot(0, self.selectAll)

    def contextMenuEvent(self, event):
        menu = self.createStandardContextMenu()
        menu.addSeparator()
        quick = menu.addMenu(tr("快捷填充", "Quick fill"))
        for key, zh_label, en_label in QUICK_FILLS:
            act = quick.addAction(tr(zh_label, en_label))
            act.triggered.connect(lambda _checked=False, name=key: self.quick_fill(name))
        menu.exec_(event.globalPos())

    def quick_fill(self, name: str):
        if name == "x10":
            self.multiply_ten()
        elif name == "1e6":
            self.setText("1e6")
        elif name == "1e9":
            self.setText("1e9")
        elif name == "default":
            self.setText(self.default_value)
        self.setFocus()
        self.selectAll()

    def multiply_ten(self) -> bool:
        try:
            m, E, _d = parse_amount(self.text())
        except ValueError:
            return False
        self.setText(f"{m:.10g}e{E + 1}")
        return True


class RowTableModel(QAbstractTableModel):
    """Table model for the 12 currency rows (always present, disabled when unavailable)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.values: dict[str, str] = {}
        self.inputs = {it.id: it.default for it in ITEMS}
        self.hotkey_labels = {it.id: tr("未设置", "Not set") for it in ITEMS}
        self.labels = {it.id: item_label(it.id) for it in ITEMS}
        self.available = {it.id: True for it in ITEMS}
        self.connected = False
        self.scene = "unknown"
        self.mode = "add"
        self.flash_item = None

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(ITEMS)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(table_headers())

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal:
            if role == Qt.DisplayRole:
                headers = table_headers()
                if 0 <= section < len(headers):
                    return headers[section]
            elif role == Qt.TextAlignmentRole:
                if section == COL_VALUE:
                    return int(Qt.AlignRight | Qt.AlignVCenter)
                if section in (COL_ACTION, COL_HOTKEY, COL_INPUT):
                    return int(Qt.AlignCenter)
                return int(Qt.AlignLeft | Qt.AlignVCenter)
        return None

    def _item(self, row):
        return ITEMS[row] if 0 <= row < len(ITEMS) else None

    def action_text(self, item_id: str) -> str:
        item = ITEM_BY_ID[item_id]
        if self.mode == "set" and item.kind in ("mutagen", "dark"):
            return tr("仅增加", "Add only")
        return tr("设为", "Set") if self.mode == "set" else tr("增加", "Add")

    def value_text(self, item_id: str) -> str:
        if not self.connected:
            return "—"
        if not self.available.get(item_id, True):
            return row_hint(item_id)
        return self.values.get(item_id, "—")

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        row, col = index.row(), index.column()
        item = self._item(row)
        if not item:
            return None
        item_id = item.id
        scene_ok = self.connected and self.available.get(item_id, True)
        if role == Qt.DisplayRole:
            if col == COL_NAME:
                return self.labels.get(item_id, item_label(item_id))
            if col == COL_VALUE:
                return self.value_text(item_id)
            if col == COL_INPUT:
                return self.inputs.get(item_id, item.default)
            if col == COL_ACTION:
                return self.action_text(item_id)
            if col == COL_HOTKEY:
                return self.hotkey_labels.get(item_id, tr("未设置", "Not set"))
        elif role == Qt.TextAlignmentRole:
            if col == COL_VALUE:
                return int(Qt.AlignRight | Qt.AlignVCenter)
            if col in (COL_ACTION, COL_HOTKEY):
                return int(Qt.AlignCenter)
            return int(Qt.AlignLeft | Qt.AlignVCenter)
        elif role == Qt.ForegroundRole:
            if col != COL_HOTKEY and not scene_ok:
                return QColor(150, 154, 160)
        elif role == Qt.ToolTipRole:
            if not self.connected and col != COL_HOTKEY:
                return tr("尚未连接游戏，请先点击「连接 / 重连」。",
                          "Not connected; click \"Connect / Reconnect\" first.")
            if not self.available.get(item_id, True) and col != COL_HOTKEY:
                return row_hint(item_id)
            if col == COL_ACTION and self.mode == "set" and item.kind in ("mutagen", "dark"):
                return tr("诱变剂 / 暗物质仅支持增加。", "Mutagen / Dark Matter only support adding.")
            if col == COL_HOTKEY:
                return tr("点击设置热键，右键可清除该热键。",
                          "Click to set a hotkey; right-click to clear it.")
        return None

    def _emit_all(self):
        if self.rowCount() and self.columnCount():
            self.dataChanged.emit(self.index(0, 0),
                                  self.index(self.rowCount() - 1, self.columnCount() - 1))

    def set_values(self, values):
        self.values = dict(values or {})
        if self.rowCount():
            self.dataChanged.emit(self.index(0, COL_VALUE),
                                  self.index(self.rowCount() - 1, COL_VALUE))

    def set_connected(self, connected: bool):
        connected = bool(connected)
        if connected != self.connected:
            self.connected = connected
            self._emit_all()

    def set_scene(self, scene: str):
        self.scene = scene
        self.available = {it.id: item_available(it.id, scene) for it in ITEMS}
        self._emit_all()

    def set_mode(self, mode: str):
        self.mode = "set" if mode == "set" else "add"
        self._emit_all()

    def set_label(self, item_id: str, label: str):
        self.labels[item_id] = label

    def set_input(self, item_id: str, text: str):
        self.inputs[item_id] = text

    def set_flash(self, item_id: str | None):
        old = self.flash_item
        self.flash_item = item_id
        if self.rowCount():
            self.dataChanged.emit(self.index(0, 0),
                                  self.index(self.rowCount() - 1, COL_VALUE))

    def set_hotkey(self, item_id: str, label: str):
        self.hotkey_labels[item_id] = label
        if self.rowCount():
            row = next((i for i, it in enumerate(ITEMS) if it.id == item_id), -1)
            if row >= 0:
                self.dataChanged.emit(self.index(row, COL_HOTKEY), self.index(row, COL_HOTKEY))


class StatusLabel(QLabel):
    clicked = pyqtSignal()

    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(tr("点击展开操作日志", "Click to open the operation log"))

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class TrainerWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.core = None
        self.worker = None
        self.connected = False
        self.mode = "add"
        self.compact = False
        self.dark_theme = False
        self.theme_mode = "auto"
        self.current_scene = "unknown"
        self.edits: dict[str, AmountEdit] = {}
        self.action_buttons: dict[str, QPushButton] = {}
        self.hotkey_buttons: dict[str, QPushButton] = {}
        self.hotkeys: dict[int, str] = {}
        self.hotkey_specs: dict[str, tuple[int, int]] = {}
        self._capture_id = None
        self._capture_rejected = False
        self._last_monitor_error = None
        self._last_probe_text = ""
        self._quitting = False
        self._cleaned = False
        self._tray_notice_shown = False
        self.tray = None
        self.tray_menu = None
        self._conn_state = "off"
        self._conn_pid = None
        self._connect_label_state = "initial"
        self._settings = QSettings("CellToSingularityTrainer", "Standalone")
        saved_lang = i18n.normalize_language(self._settings.value("language", "", type=str))
        i18n.set_language(saved_lang or i18n.detect_system_language())
        self._init_user32()
        self.hotkey_filter = HotkeyFilter(self._on_hotkey)
        QApplication.instance().installNativeEventFilter(self.hotkey_filter)
        self._build_ui()
        self.setFont(self._font(10))
        self.setWindowIcon(make_app_icon())
        self._capture_timer = QTimer(self)
        self._capture_timer.setInterval(20)
        self._capture_timer.timeout.connect(self._poll_hotkey_capture)
        self._register_hide_hotkey()
        self._load_saved_hotkeys()
        self._restore_settings()
        self._setup_tray()
        self.setWindowTitle(tr("Cell to Singularity 修改器（独立版）", "Cell to Singularity Trainer (Standalone)"))
        self.monitor_timer = QTimer(self)
        self.monitor_timer.timeout.connect(self.refresh_monitor)
        self.monitor_timer.start(1500)
        QTimer.singleShot(0, self._fit_initial_height)
        QTimer.singleShot(0, self._check_game_version)
        QTimer.singleShot(300, self.connect_game)

    # ---------- 存档版本校验 ----------
    def _check_game_version(self, interactive=True):
        """读取存档 saveVersion 与适配版本比对；不一致时弹窗提示，但仍允许使用。"""
        info = check_save_version()
        ver = info.get("version")
        if not info.get("found"):
            self.add_status(tr("未读取到存档版本（适配版本 {ver}），跳过版本校验。",
                               "No save version found (target {ver}); version check skipped.",
                               ver=GAME_VERSION), "info")
            return None
        if info.get("ok"):
            self.add_status(tr("存档版本 {ver}，与适配版本一致。",
                               "Save version {ver} matches the target version.", ver=ver), "ok")
            return True
        text = tr("检测到存档版本为 {ver}，修改器适配版本为 {target}。\n"
                  "版本不一致时部分货币或场景可能无法识别，修改器仍可继续使用。",
                  "Save version is {ver}, but this trainer targets {target}.\n"
                  "Some currencies or scenes may not be recognized; the trainer remains usable.",
                  ver=ver, target=GAME_VERSION)
        self.add_status(tr("存档版本 {ver} 与适配版本 {target} 不一致，仍可继续使用。",
                           "Save version {ver} differs from target {target}; continuing anyway.",
                           ver=ver, target=GAME_VERSION), "err")
        if interactive:
            QMessageBox.warning(self, tr("游戏版本不一致", "Game Version Mismatch"), text)
        return False

    # ---------- 语言切换 ----------
    def toggle_language(self):
        new_lang = "en" if i18n.get_language() == "zh" else "zh"
        i18n.set_language(new_lang)
        self._settings.setValue("language", new_lang)
        self._retranslate_ui()

    def _retranslate_ui(self):
        """切换语言后就地刷新所有界面文案（不重建控件）。"""
        self.setWindowTitle(tr("Cell to Singularity 修改器（独立版）", "Cell to Singularity Trainer (Standalone)"))
        self.app_title.setText(tr("Cell to Singularity 修改器", "Cell to Singularity Trainer"))
        self.app_sub.setText(tr("进化核心控制台 · 单次安全写入", "Evolution console · single-shot safe writes"))
        self._refresh_conn_text()
        self._update_connect_button()
        self._refresh_scene_text()
        self.btn_topmost.setText(tr("置顶", "Top"))
        self.btn_topmost.setToolTip(tr("窗口置顶显示", "Keep window on top"))
        self.btn_compact.setText(tr("紧凑", "Compact"))
        self.btn_compact.setToolTip(tr("紧凑模式：缩小行高并隐藏诊断页",
                                       "Compact mode: smaller rows, diagnostics hidden"))
        self.btn_hide.setText(tr("隐藏", "Hide"))
        self.btn_hide.setToolTip(tr("隐藏到系统托盘（Ctrl+Alt+H 可再次显示）",
                                    "Hide to tray (Ctrl+Alt+H to show again)"))
        self.btn_lang.setText(i18n.language_name())
        self.btn_lang.setToolTip(tr("当前语言：简体中文，点击切换为 English",
                                    "Current language: English, click to switch to 简体中文"))
        main_idx = self.tabs.indexOf(self.main_page)
        if main_idx >= 0:
            self.tabs.setTabText(main_idx, tr("修改器", "Trainer"))
        diag_idx = self.tabs.indexOf(self.diag_page)
        if diag_idx >= 0:
            self.tabs.setTabText(diag_idx, tr("诊断", "Diagnostics"))
        self.mode_label.setText(tr("模式", "Mode"))
        self.btn_add.setText(tr("增加", "Add"))
        self.btn_add.setToolTip(tr("在现有数值基础上增加输入值",
                                   "Add the input value to the current value"))
        self.btn_set.setText(tr("设为", "Set"))
        self.btn_set.setToolTip(tr("把数值直接覆盖为输入值",
                                   "Overwrite the value with the input value"))
        self.hint_label.setText(tr("诱变剂 / 暗物质仅可增加；灰色行仅当前场景可用",
                                   "Mutagen / Dark Matter are add-only; greyed rows are unavailable here"))
        for edit in self.edits.values():
            edit.setToolTip(tr("输入数值后按回车执行；右键可快捷填充",
                               "Enter a value and press Enter; right-click for quick fill"))
        self.btn_connect.setToolTip(tr("查找游戏进程并连接 Mono 桥",
                                       "Find the game process and connect to the Mono bridge"))
        self.btn_save.setText(tr("立即保存", "Save Now"))
        self.btn_save.setToolTip(tr("请求游戏立即写入存档（WriteSaveFile）",
                                    "Ask the game to write the save file now (WriteSaveFile)"))
        self.btn_backup.setText(tr("深度备份", "Deep Backup"))
        self.btn_backup.setToolTip(tr("执行 SaveDeepBackup，修改前先备份",
                                      "Run SaveDeepBackup before making changes"))
        self.btn_clear_hotkeys.setText(tr("清除热键", "Clear Hotkeys"))
        self.btn_clear_hotkeys.setToolTip(tr("清除全部已设置的热键", "Clear all configured hotkeys"))
        self.diag_hint.setText(tr("只读诊断：探测 Cry 的 8 个槽位，不会写入内存。",
                                  "Read-only diagnostics: inspect the 8 Cry slots without writing memory."))
        self.btn_probe.setText(tr("探测一次", "Probe Now"))
        self.btn_probe.setToolTip(tr("读取当前场景的 Cry 槽位（只读）",
                                     "Read the Cry slots of the current scene (read-only)"))
        self.btn_export.setText(tr("导出日志", "Export Log"))
        self.btn_export.setToolTip(tr("把最近一次探测结果追加到 probe_log.txt",
                                      "Append the latest probe result to probe_log.txt"))
        self.probe_table.setHorizontalHeaderLabels(
            [tr("槽位", "Slot"), tr("名称", "Name"), tr("当前值", "Value"), tr("含义", "Meaning")])
        self.log_label.setText(tr("操作日志", "Operation Log"))
        self.status.setPlaceholderText(tr("操作记录会显示在这里。", "Operation records appear here."))
        self._status_hint.setText(tr("点击查看日志", "Click to view log"))
        if not self._last_probe_text:
            self.probe_summary.setText(tr("尚未探测。", "Not probed yet."))
        if self.tray is not None:
            self.tray.setToolTip(tr("Cell to Singularity 修改器", "Cell to Singularity Trainer"))
            self.tray_act_toggle.setText(tr("显示 / 隐藏", "Show / Hide"))
            self.tray_act_quit.setText(tr("退出", "Quit"))
        self.model.headerDataChanged.emit(Qt.Horizontal, 0, len(table_headers()) - 1)
        self.apply_scene(self.current_scene)
        for item in ITEMS:
            self._update_hotkey_button(item.id)
        self._apply_theme(self.theme_mode, persist=False)
        self._update_enabled_states()
        self.model._emit_all()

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
        return ITEM_BY_ID.get(item_id)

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
                if not self._register_hotkey(item.id, spec[0], spec[1], persist=False):
                    self.add_status(tr("热键 {combo} 注册失败（可能被其他程序占用）。",
                                       "Failed to register hotkey {combo} (it may be in use by another program).",
                                       combo=combo_label(*spec)), "err")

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

    def _hotkey_tooltip(self, item_id):
        spec = self.hotkey_specs.get(item_id)
        if spec:
            return tr("当前热键：{combo}；点击修改，右键可清除。",
                      "Current hotkey: {combo}; click to change, right-click to clear.",
                      combo=combo_label(*spec))
        return tr("未设置热键：点击后按下组合键；右键可清除。",
                  "No hotkey: click and press a key combo; right-click to clear.")

    def _update_hotkey_button(self, item_id):
        btn = self.hotkey_buttons.get(item_id)
        spec = self.hotkey_specs.get(item_id)
        label = (combo_label(*spec) + tr("  改", "  Edit")) if spec else tr("未设置", "Not set")
        if btn:
            btn.setText(label)
            btn.setProperty("assigned", bool(spec))
            self._repolish(btn)
            btn.setToolTip(self._hotkey_tooltip(item_id))
        if hasattr(self, "model"):
            self.model.set_hotkey(item_id, label)
        if hasattr(self, "btn_clear_hotkeys"):
            self.btn_clear_hotkeys.setEnabled(bool(self.hotkey_specs))

    def _build_hotkey_menu(self, item_id):
        menu = QMenu(self)
        act_set = menu.addAction(tr("设置 / 修改热键", "Set / Change Hotkey"))
        act_clear = menu.addAction(tr("清除该热键", "Clear This Hotkey"))
        act_clear.setEnabled(item_id in self.hotkey_specs)
        act_set.triggered.connect(lambda _checked=False, iid=item_id: self.start_hotkey_capture(iid))
        act_clear.triggered.connect(lambda _checked=False, iid=item_id: self.clear_hotkey(iid))
        menu._act_set = act_set
        menu._act_clear = act_clear
        return menu

    def _show_hotkey_menu(self, item_id, global_pos):
        self._build_hotkey_menu(item_id).exec_(global_pos)

    def start_hotkey_capture(self, item_id):
        if self._capture_id:
            self._cancel_capture(quiet=True)
        self._capture_id = item_id
        self._capture_rejected = False
        btn = self.hotkey_buttons.get(item_id)
        if btn:
            btn.setText(tr("按下组合键…", "Press keys…"))
        self._capture_timer.start()
        self.add_status(tr("【{label}】设置热键：按下组合键，Esc 取消。",
                           "[{label}] Set hotkey: press a key combo, Esc to cancel.",
                           label=self._item_label(item_id)), "info")

    def _cancel_capture(self, quiet=False):
        self._capture_timer.stop()
        item_id = self._capture_id
        self._capture_id = None
        self._capture_rejected = False
        if item_id:
            self._update_hotkey_button(item_id)
            if not quiet:
                self.add_status(tr("已取消热键设置。", "Hotkey capture cancelled."), "info")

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
            self.add_status(tr("字母/数字需搭配 Ctrl/Alt/Shift；F1–F24 可单按。",
                               "Letters/digits need Ctrl/Alt/Shift; F1–F24 can be used alone."), "err")
            return
        if (mods, vk) == HIDE_HOTKEY:
            self._capture_rejected = True
            self.add_status(tr("Ctrl+Alt+H 为保留热键。", "Ctrl+Alt+H is reserved."), "err")
            return
        for other_id, spec in self.hotkey_specs.items():
            if other_id != item_id and spec == (mods, vk):
                self._capture_rejected = True
                self.add_status(tr("已被【{label}】占用。", "Already used by [{label}].",
                                   label=self._item_label(other_id)), "err")
                return
        if not self._register_hotkey(item_id, mods, vk):
            self._capture_rejected = True
            self.add_status(tr("注册热键失败（可能已被其他程序占用）。",
                               "Failed to register hotkey (it may be in use by another program)."), "err")
            return
        self._capture_timer.stop()
        self._capture_id = None
        self._capture_rejected = False
        self.add_status(tr("【{label}】热键：{combo}", "[{label}] Hotkey: {combo}",
                           label=self._item_label(item_id), combo=combo_label(mods, vk)), "ok")

    def clear_hotkey(self, item_id, announce=True):
        if self._capture_id == item_id:
            self._cancel_capture(quiet=True)
        hid = self._hotkey_hid(item_id)
        self.u32.UnregisterHotKey(None, hid)
        self.hotkeys.pop(hid, None)
        self.hotkey_specs.pop(item_id, None)
        self._settings.remove(f"hotkey/{item_id}")
        self._update_hotkey_button(item_id)
        if announce:
            self.add_status(tr("已清除【{label}】热键。", "Cleared hotkey for [{label}].",
                               label=self._item_label(item_id)), "ok")

    def clear_all_hotkeys(self):
        if self._capture_id:
            self._cancel_capture(quiet=True)
        had = bool(self.hotkey_specs)
        for item in ITEMS:
            if item.id in self.hotkey_specs:
                self.clear_hotkey(item.id, announce=False)
        self.add_status(tr("已清除全部热键。", "All hotkeys cleared.") if had
                        else tr("当前没有已设置的热键。", "No hotkeys are set."),
                        "ok" if had else "info")

    def _on_hotkey(self, hid):
        target = self.hotkeys.get(hid)
        if target == "hide":
            self.toggle_visible()
        elif isinstance(target, str):
            item = self._item(target)
            if not item:
                return
            if not self.connected or not self.core or not self.core.ready:
                self.add_status(tr("失败：尚未连接游戏。", "Failed: not connected to the game."), "err")
                return
            if not item_available(target, self.current_scene):
                self.add_status(tr("失败：{hint}。", "Failed: {hint}.", hint=row_hint(target)), "err")
                return
            self.run_action(target)

    def _cleanup(self):
        if self._cleaned:
            return
        self._cleaned = True
        if self._capture_id:
            self._cancel_capture(quiet=True)
        if hasattr(self, "_capture_timer"):
            self._capture_timer.stop()
        if hasattr(self, "monitor_timer"):
            self.monitor_timer.stop()
        for hid in list(self.hotkeys):
            self.u32.UnregisterHotKey(None, hid)
        self.hotkeys.clear()
        QApplication.instance().removeNativeEventFilter(self.hotkey_filter)
        if self.core:
            try:
                self.core.disconnect()
            except Exception:
                pass

    def closeEvent(self, event):
        # 关闭窗口即真正退出，避免「以为已关闭、实际退到托盘」的残留进程占用 exe。
        # 需要隐藏到托盘请使用「隐藏」按钮或 Ctrl+Alt+H 热键。
        self._quitting = True
        self._save_settings()
        self._cleanup()
        if self.tray is not None:
            self.tray.hide()
        super().closeEvent(event)

    def quit_app(self):
        self._quitting = True
        self.close()
        app = QApplication.instance()
        if app:
            app.quit()

    # ---------- 系统托盘 / 窗口行为 ----------
    def _setup_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = None
            return
        self.tray = QSystemTrayIcon(make_app_icon(), self)
        self.tray.setToolTip(tr("Cell to Singularity 修改器", "Cell to Singularity Trainer"))
        menu = QMenu(self)
        act_toggle = menu.addAction(tr("显示 / 隐藏", "Show / Hide"))
        act_toggle.triggered.connect(self.toggle_visible)
        menu.addSeparator()
        act_quit = menu.addAction(tr("退出", "Quit"))
        act_quit.triggered.connect(self.quit_app)
        self.tray_act_toggle = act_toggle
        self.tray_act_quit = act_quit
        self.tray_menu = menu
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _on_tray_activated(self, reason):
        if reason in (QSystemTrayIcon.DoubleClick, QSystemTrayIcon.Trigger):
            self.show_panel()

    def show_panel(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def hide_panel(self):
        if self.tray is not None and not self._tray_notice_shown:
            self._tray_notice_shown = True
            self.tray.showMessage(tr("修改器仍在运行", "Trainer still running"),
                                  tr("按 Ctrl+Alt+H 或双击托盘图标恢复；关闭窗口可彻底退出。",
                                     "Press Ctrl+Alt+H or double-click the tray icon to restore; close the window to quit."),
                                  QSystemTrayIcon.Information, 2500)
        self.hide()

    def toggle_visible(self):
        if self.isVisible() and not self.isMinimized():
            self.hide_panel()
        else:
            self.show_panel()

    # ---------- 主题 / 置顶 / 紧凑 ----------
    @staticmethod
    def _repolish(widget):
        if widget is None:
            return
        st = widget.style()
        if st is not None:
            st.unpolish(widget)
            st.polish(widget)
        widget.update()

    def _apply_theme(self, theme="auto", persist=True):
        if theme not in ("auto", "light", "dark"):
            theme = "auto"
        self.theme_mode = theme
        dark = system_dark_theme() if theme == "auto" else (theme == "dark")
        self.dark_theme = dark
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(build_qss(dark))
        self.btn_theme.blockSignals(True)
        self.btn_theme.setChecked(dark)
        theme_name = tr("深色", "Dark") if dark else tr("浅色", "Light")
        self.btn_theme.setText(theme_name)
        self.btn_theme.blockSignals(False)
        self.btn_theme.setToolTip(tr("当前为{name}主题，点击切换深色 / 浅色。",
                                     "Current theme: {name}. Click to switch Dark / Light.", name=theme_name))
        if persist:
            self._settings.setValue("theme", theme)
        self._repolish(self.status_label)
        self._repolish(self.connDot)
        if hasattr(self, "table"):
            self.table.viewport().update()
            self.model._emit_all()
        if hasattr(self, "core_emblem") and hasattr(self, "header_emblem"):
            pal = theme_palette(dark)
            self.header_emblem.setPixmap(make_core_emblem(22, pal))
            self.core_emblem.setPixmap(make_core_emblem(13, pal))
        if hasattr(self, "cell_wraps"):
            for iid in self.cell_wraps:
                self._sync_cell_wrap(iid)

    def _on_theme_toggled(self, checked):
        self._apply_theme("dark" if checked else "light")

    def set_topmost(self, on, persist=True):
        on = bool(on)
        if persist:
            self._settings.setValue("topmost", on)
        self.btn_topmost.blockSignals(True)
        self.btn_topmost.setChecked(on)
        self.btn_topmost.blockSignals(False)
        flags = self.windowFlags()
        if on:
            flags |= Qt.WindowStaysOnTopHint
        else:
            flags &= ~Qt.WindowStaysOnTopHint
        was_visible = self.isVisible()
        self.setWindowFlags(flags)
        if was_visible:
            self.show()

    def set_compact(self, on, persist=True):
        on = bool(on)
        self.compact = on
        self.btn_compact.blockSignals(True)
        self.btn_compact.setChecked(on)
        self.btn_compact.blockSignals(False)
        row_h = COMPACT_ROW_HEIGHT if on else ROW_HEIGHT
        self.table.verticalHeader().setDefaultSectionSize(row_h)
        for r in range(len(ITEMS)):
            self.table.setRowHeight(r, row_h)
        self.table.setMinimumHeight(HEADER_HEIGHT + len(ITEMS) * row_h + 4)
        self.hint_label.setVisible(not on)
        self._status_hint.setVisible(not on)
        diag_idx = self.tabs.indexOf(self.diag_page)
        if on:
            if diag_idx != -1:
                self.tabs.removeTab(diag_idx)
        else:
            if diag_idx == -1:
                self.tabs.addTab(self.diag_page, tr("诊断", "Diagnostics"))
        if persist:
            self._settings.setValue("compact", on)
            self._activate_layouts()
            QTimer.singleShot(0, self._fit_window_height)

    def _fit_window_height(self):
        self._activate_layouts()
        need = self.minimumSizeHint().height()
        if self.compact:
            self.resize(self.width(), need)
        else:
            self.resize(self.width(), max(self.height(), need))

    def _fit_initial_height(self):
        if getattr(self, "_had_geometry", False):
            return
        self._activate_layouts()
        need = self.minimumSizeHint().height()
        if self.height() < need:
            self.resize(self.width(), need)

    def _activate_layouts(self):
        for lay in (self.root_layout,
                    self.main_page.layout() if hasattr(self, "main_page") else None,
                    self.diag_page.layout() if hasattr(self, "diag_page") else None):
            if lay is not None:
                lay.activate()

    def _on_topmost_toggled(self, checked):
        self.set_topmost(checked)

    def _on_compact_toggled(self, checked):
        self.set_compact(checked)

    # ---------- 设置持久化 ----------
    @staticmethod
    def _as_bool(v):
        if isinstance(v, bool):
            return v
        if isinstance(v, (int, float)):
            return v != 0
        return str(v).strip().lower() in ("1", "true", "yes", "on")

    def _save_settings(self):
        s = self._settings
        for item in ITEMS:
            edit = self.edits.get(item.id)
            if edit is not None:
                s.setValue(f"input/{item.id}", edit.text())
        s.setValue("mode", self.mode)
        s.setValue("topmost", self.btn_topmost.isChecked())
        s.setValue("compact", self.compact)
        s.setValue("theme", self.theme_mode)
        idx = self.tabs.currentIndex()
        if idx < 0 or not self.tabs.isTabVisible(idx):
            idx = 0
        s.setValue("tab", idx)
        s.setValue("geometry", self.saveGeometry())
        s.sync()

    def _restore_settings(self):
        s = self._settings
        self._apply_theme(s.value("theme", "auto", type=str), persist=False)
        self.set_topmost(self._as_bool(s.value("topmost", False)), persist=False)
        self.set_compact(self._as_bool(s.value("compact", False)), persist=False)
        mode = s.value("mode", "add", type=str)
        self.set_mode(mode if mode in ("add", "set") else "add", persist=False)
        geo = s.value("geometry")
        self._had_geometry = bool(geo)
        if geo:
            self.restoreGeometry(geo)
        else:
            self._activate_layouts()
            self.resize(DEFAULT_SIZE[0], max(600, self.minimumSizeHint().height()))
        for item in ITEMS:
            raw = s.value(f"input/{item.id}", "", type=str)
            if raw:
                self.edits[item.id].setText(raw)
                self.model.set_input(item.id, raw)
        tab = s.value("tab", 0, type=int)
        if 0 <= tab < self.tabs.count() and self.tabs.isTabVisible(tab):
            self.tabs.setCurrentIndex(tab)

    # ---------- UI ----------
    def _build_ui(self):
        root = QWidget()
        self.setCentralWidget(root)
        self.root_layout = QVBoxLayout(root)
        self.root_layout.setContentsMargins(14, 12, 14, 10)
        self.root_layout.setSpacing(10)

        # ---- Header band: identity + core connection module + utilities ----
        pal = theme_palette(self.dark_theme)
        header = QWidget()
        header.setObjectName("headerBand")
        hl = QHBoxLayout(header)
        hl.setContentsMargins(12, 9, 10, 9)
        hl.setSpacing(10)

        self.header_emblem = QLabel()
        self.header_emblem.setObjectName("headerEmblem")
        self.header_emblem.setFixedSize(28, 28)
        self.header_emblem.setPixmap(make_core_emblem(22, pal))
        hl.addWidget(self.header_emblem)

        brand = QVBoxLayout()
        brand.setSpacing(1)
        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        self.app_title = QLabel(tr("Cell to Singularity 修改器", "Cell to Singularity Trainer"))
        self.app_title.setObjectName("appTitle")
        title_row.addWidget(self.app_title)
        self.version_chip = QLabel(f"v{APP_VERSION}")
        self.version_chip.setObjectName("versionChip")
        title_row.addWidget(self.version_chip)
        title_row.addStretch(1)
        brand.addLayout(title_row)
        self.app_sub = QLabel(tr("进化核心控制台 · 单次安全写入", "Evolution console · single-shot safe writes"))
        self.app_sub.setObjectName("appSub")
        brand.addWidget(self.app_sub)
        hl.addLayout(brand, 1)

        # Core status module
        core_box = QWidget()
        core_box.setObjectName("coreModule")
        cl = QHBoxLayout(core_box)
        cl.setContentsMargins(10, 4, 9, 4)
        cl.setSpacing(8)
        self.connDot = QLabel("")
        self.connDot.setObjectName("connDot")
        self.connDot.setProperty("state", "off")
        self.connText = QLabel(tr("未连接", "Not connected"))
        self.connText.setObjectName("connText")
        self.scene_text = QLabel("")
        self.scene_text.setObjectName("sceneText")
        self.core_emblem = QLabel()
        self.core_emblem.setObjectName("coreEmblem")
        self.core_emblem.setFixedSize(18, 18)
        self.core_emblem.setPixmap(make_core_emblem(13, pal))
        cl.addWidget(self.connDot)
        cl.addWidget(self.connText)
        cl.addWidget(self.scene_text)
        cl.addWidget(self.core_emblem)
        hl.addWidget(core_box)

        self.btn_topmost = QPushButton(tr("置顶", "Top"))
        self.btn_topmost.setCheckable(True)
        self.btn_topmost.setToolTip(tr("窗口置顶显示", "Keep window on top"))
        self.btn_topmost.toggled.connect(self._on_topmost_toggled)
        self.btn_compact = QPushButton(tr("紧凑", "Compact"))
        self.btn_compact.setCheckable(True)
        self.btn_compact.setToolTip(tr("紧凑模式：缩小行高并隐藏诊断页",
                                       "Compact mode: smaller rows, diagnostics hidden"))
        self.btn_compact.toggled.connect(self._on_compact_toggled)
        self.btn_theme = QPushButton(tr("浅色", "Light"))
        self.btn_theme.setCheckable(True)
        self.btn_theme.toggled.connect(self._on_theme_toggled)
        self.btn_lang = QPushButton(i18n.language_name())
        self.btn_lang.setToolTip(tr("当前语言：简体中文，点击切换为 English",
                                    "Current language: English, click to switch to 简体中文"))
        self.btn_lang.clicked.connect(self.toggle_language)
        self.btn_hide = QPushButton(tr("隐藏", "Hide"))
        self.btn_hide.setToolTip(tr("隐藏到系统托盘（Ctrl+Alt+H 可再次显示）",
                                    "Hide to tray (Ctrl+Alt+H to show again)"))
        self.btn_hide.clicked.connect(self.hide_panel)
        for b in (self.btn_topmost, self.btn_compact, self.btn_theme, self.btn_lang, self.btn_hide):
            hl.addWidget(b)
        self.root_layout.addWidget(header)

        # ---- Tabs ----
        self.tabs = QTabWidget()
        self.main_page = QWidget()
        self.diag_page = QWidget()
        self.tabs.addTab(self.main_page, tr("修改器", "Trainer"))
        self.tabs.addTab(self.diag_page, tr("诊断", "Diagnostics"))
        self.root_layout.addWidget(self.tabs, 1)

        # ---- Main page ----
        main_lay = QVBoxLayout(self.main_page)
        main_lay.setContentsMargins(12, 12, 12, 10)
        main_lay.setSpacing(10)

        mode_row = QHBoxLayout()
        mode_row.setSpacing(10)
        mode_group = QWidget()
        mode_group.setObjectName("modeGroup")
        mg = QHBoxLayout(mode_group)
        mg.setContentsMargins(2, 2, 2, 2)
        mg.setSpacing(3)
        self.mode_label = QLabel(tr("模式", "Mode"))
        self.mode_label.setObjectName("modeLabel")
        mg.addWidget(self.mode_label)
        mg.addSpacing(4)
        self.btn_add = QPushButton(tr("增加", "Add"))
        self.btn_add.setCheckable(True)
        self.btn_add.setProperty("seg", True)
        self.btn_add.setToolTip(tr("在现有数值基础上增加输入值",
                                   "Add the input value to the current value"))
        self.btn_add.clicked.connect(lambda: self.set_mode("add"))
        self.btn_set = QPushButton(tr("设为", "Set"))
        self.btn_set.setCheckable(True)
        self.btn_set.setProperty("seg", True)
        self.btn_set.setToolTip(tr("把数值直接覆盖为输入值",
                                   "Overwrite the value with the input value"))
        self.btn_set.clicked.connect(lambda: self.set_mode("set"))
        mg.addWidget(self.btn_add)
        mg.addWidget(self.btn_set)
        mode_row.addWidget(mode_group)
        self.hint_label = QLabel(tr("诱变剂 / 暗物质仅可增加；灰色行仅当前场景可用",
                                    "Mutagen / Dark Matter are add-only; greyed rows are unavailable here"))
        self.hint_label.setObjectName("hintLabel")
        mode_row.addWidget(self.hint_label)
        mode_row.addStretch(1)
        main_lay.addLayout(mode_row)

        self.model = RowTableModel(self)
        self.table = QTableView()
        self.table.setModel(self.model)
        self.delegate = ChannelDelegate(self.model, lambda: theme_palette(self.dark_theme), self.table)
        self.table.setItemDelegate(self.delegate)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setFocusPolicy(Qt.NoFocus)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(False)
        self.table.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.table.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        vh = self.table.verticalHeader()
        vh.setVisible(False)
        vh.setDefaultSectionSize(ROW_HEIGHT)
        vh.setSectionResizeMode(QHeaderView.Fixed)
        hh = self.table.horizontalHeader()
        hh.setFixedHeight(HEADER_HEIGHT)
        hh.setSectionResizeMode(COL_NAME, QHeaderView.Interactive)
        hh.setSectionResizeMode(COL_VALUE, QHeaderView.Stretch)
        hh.setSectionResizeMode(COL_INPUT, QHeaderView.Fixed)
        hh.setSectionResizeMode(COL_ACTION, QHeaderView.Fixed)
        hh.setSectionResizeMode(COL_HOTKEY, QHeaderView.Fixed)
        self.table.setColumnWidth(COL_NAME, 196)
        self.table.setColumnWidth(COL_INPUT, 118)
        self.table.setColumnWidth(COL_ACTION, 88)
        self.table.setColumnWidth(COL_HOTKEY, 132)
        self.table.setMinimumHeight(HEADER_HEIGHT + len(ITEMS) * ROW_HEIGHT + 4)

        self.cell_wraps: dict[str, list] = {}
        for row, item in enumerate(ITEMS):
            self.table.setRowHeight(row, ROW_HEIGHT)
            edit = AmountEdit(item.default)
            edit.textChanged.connect(lambda text, iid=item.id: self.model.set_input(iid, text))
            edit.returnPressed.connect(lambda iid=item.id: self.run_action(iid))
            edit.editingFinished.connect(lambda iid=item.id: self._on_input_edited(iid))
            btn = QPushButton(tr("增加", "Add"))
            btn.setProperty("rowAction", True)
            btn.clicked.connect(lambda _checked=False, iid=item.id: self.run_action(iid))
            hbtn = QPushButton(tr("未设置", "Not set"))
            hbtn.setProperty("hotkey", True)
            hbtn.setProperty("assigned", False)
            hbtn.setContextMenuPolicy(Qt.CustomContextMenu)
            hbtn.customContextMenuRequested.connect(
                lambda pos, iid=item.id, b=hbtn: self._show_hotkey_menu(iid, b.mapToGlobal(pos)))
            hbtn.clicked.connect(lambda _checked=False, iid=item.id: self.start_hotkey_capture(iid))
            wraps = [self._wrap_cell(edit), self._wrap_cell(btn), self._wrap_cell(hbtn)]
            self.table.setIndexWidget(self.model.index(row, COL_INPUT), wraps[0])
            self.table.setIndexWidget(self.model.index(row, COL_ACTION), wraps[1])
            self.table.setIndexWidget(self.model.index(row, COL_HOTKEY), wraps[2])
            self.cell_wraps[item.id] = wraps
            self.edits[item.id] = edit
            self.action_buttons[item.id] = btn
            self.hotkey_buttons[item.id] = hbtn
        main_lay.addWidget(self.table)

        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        self.btn_connect = QPushButton(tr("连接 / 重连", "Connect / Reconnect"))
        self.btn_connect.setProperty("primary", True)
        self.btn_connect.setToolTip(tr("查找游戏进程并连接 Mono 桥",
                                       "Find the game process and connect to the Mono bridge"))
        self.btn_connect.clicked.connect(self.connect_game)
        bottom.addWidget(self.btn_connect)
        sep = QFrame()
        sep.setObjectName("divider")
        bottom.addWidget(sep)
        self.btn_save = QPushButton(tr("立即保存", "Save Now"))
        self.btn_save.setToolTip(tr("请求游戏立即写入存档（WriteSaveFile）",
                                    "Ask the game to write the save file now (WriteSaveFile)"))
        self.btn_save.clicked.connect(lambda: self.save_game(False))
        self.btn_backup = QPushButton(tr("深度备份", "Deep Backup"))
        self.btn_backup.setProperty("modeBtn", True)
        self.btn_backup.setToolTip(tr("执行 SaveDeepBackup，修改前先备份",
                                      "Run SaveDeepBackup before making changes"))
        self.btn_backup.clicked.connect(lambda: self.save_game(True))
        self.btn_clear_hotkeys = QPushButton(tr("清除热键", "Clear Hotkeys"))
        self.btn_clear_hotkeys.setToolTip(tr("清除全部已设置的热键", "Clear all configured hotkeys"))
        self.btn_clear_hotkeys.clicked.connect(self.clear_all_hotkeys)
        bottom.addWidget(self.btn_save)
        bottom.addWidget(self.btn_backup)
        bottom.addWidget(self.btn_clear_hotkeys)
        bottom.addStretch(1)
        main_lay.addLayout(bottom)
        main_lay.addStretch(1)

        # ---- Diagnostics page ----
        diag_lay = QVBoxLayout(self.diag_page)
        diag_lay.setContentsMargins(12, 12, 12, 10)
        diag_lay.setSpacing(9)
        self.diag_hint = QLabel(tr("只读诊断：探测 Cry 的 8 个槽位，不会写入内存。",
                                    "Read-only diagnostics: inspect the 8 Cry slots without writing memory."))
        self.diag_hint.setObjectName("hintLabel")
        diag_lay.addWidget(self.diag_hint)
        self.probe_summary = QLabel(tr("尚未探测。", "Not probed yet."))
        self.probe_summary.setObjectName("probeSummary")
        self.probe_summary.setWordWrap(True)
        diag_lay.addWidget(self.probe_summary)
        probe_row = QHBoxLayout()
        probe_row.setSpacing(8)
        self.btn_probe = QPushButton(tr("探测一次", "Probe Now"))
        self.btn_probe.setToolTip(tr("读取当前场景的 Cry 槽位（只读）",
                                     "Read the Cry slots of the current scene (read-only)"))
        self.btn_probe.clicked.connect(self.probe_once)
        self.btn_export = QPushButton(tr("导出日志", "Export Log"))
        self.btn_export.setToolTip(tr("把最近一次探测结果追加到 probe_log.txt",
                                      "Append the latest probe result to probe_log.txt"))
        self.btn_export.clicked.connect(self.export_probe)
        probe_row.addWidget(self.btn_probe)
        probe_row.addWidget(self.btn_export)
        probe_row.addStretch(1)
        diag_lay.addLayout(probe_row)
        self.probe_table = QTableWidget(0, 4)
        self.probe_table.setHorizontalHeaderLabels(
            [tr("槽位", "Slot"), tr("名称", "Name"), tr("当前值", "Value"), tr("含义", "Meaning")])
        self.probe_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.probe_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.probe_table.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.probe_table.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        pvh = self.probe_table.verticalHeader()
        pvh.setVisible(False)
        pvh.setMinimumSectionSize(20)
        pvh.setDefaultSectionSize(28)
        pvh.setSectionResizeMode(QHeaderView.Fixed)
        ph = self.probe_table.horizontalHeader()
        ph.setFixedHeight(30)
        ph.setSectionResizeMode(0, QHeaderView.Fixed)
        ph.setSectionResizeMode(1, QHeaderView.Fixed)
        ph.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        ph.setSectionResizeMode(3, QHeaderView.Stretch)
        self.probe_table.setColumnWidth(0, 52)
        self.probe_table.setColumnWidth(1, 96)
        self.probe_table.setFixedHeight(30 + 8 * 28 + 12)
        diag_lay.addWidget(self.probe_table)
        self.log_label = QLabel(tr("操作日志", "Operation Log"))
        self.log_label.setObjectName("logLabel")
        diag_lay.addWidget(self.log_label)
        self.status = QPlainTextEdit()
        self.status.setReadOnly(True)
        self.status.setMaximumBlockCount(500)
        self.status.setFont(self._font(9))
        self.status.setPlaceholderText(tr("操作记录会显示在这里。", "Operation records appear here."))
        diag_lay.addWidget(self.status, 1)

        # ---- Status bar ----
        self.status_label = StatusLabel(tr("就绪", "Ready"))
        self.status_label.setObjectName("statusLabel")
        self.status_label.setProperty("level", "info")
        self.status_label.clicked.connect(self.show_log)
        sb = self.statusBar()
        sb.setSizeGripEnabled(False)
        sb.addWidget(self.status_label, 1)
        self._status_hint = QLabel(tr("点击查看日志", "Click to view log"))
        self._status_hint.setObjectName("statusHint")
        sb.addPermanentWidget(self._status_hint)

        # ---- Keyboard Tab order ----
        chain = [self.btn_connect, self.btn_add, self.btn_set]
        for item in ITEMS:
            chain += [self.edits[item.id], self.action_buttons[item.id], self.hotkey_buttons[item.id]]
        chain += [self.btn_save, self.btn_backup, self.btn_clear_hotkeys,
                  self.btn_topmost, self.btn_compact, self.btn_theme, self.btn_lang, self.btn_hide]
        for a, b in zip(chain, chain[1:]):
            self.setTabOrder(a, b)

    @staticmethod
    def _wrap_cell(widget):
        box = QWidget()
        lay = QHBoxLayout(box)
        lay.setContentsMargins(4, 2, 4, 2)
        lay.setSpacing(0)
        lay.addWidget(widget)
        return box

    def _sync_cell_wrap(self, item_id: str):
        """Match the widget-cell backdrop to the delegate-painted channel strip."""
        wraps = self.cell_wraps.get(item_id, ())
        row = next((i for i, it in enumerate(ITEMS) if it.id == item_id), 0)
        active = self.connected and self.model.available.get(item_id, True)
        if self.model.flash_item == item_id:
            tone = "flash"
        elif not active:
            tone = "locked"
        else:
            tone = "alt" if row % 2 else "row"
        for w in wraps:
            w.setObjectName("cellWrap")
            w.setProperty("tone", tone)
            self._repolish(w)

    # ---------- 状态 / 日志 ----------
    def add_status(self, text, level=None):
        if level is None:
            level = infer_status_level(text)
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        line = f"[{ts}] {text}"
        if self.status.toPlainText():
            self.status.appendPlainText(line)
        else:
            self.status.setPlainText(line)
        self.status_label.setText(str(text))
        self.status_label.setProperty("level", level)
        self._repolish(self.status_label)

    def show_log(self):
        if self.compact:
            self.set_compact(False)
        self.tabs.setCurrentWidget(self.diag_page)
        self.status.setFocus()

    def _on_input_edited(self, item_id):
        edit = self.edits.get(item_id)
        if edit is not None:
            self._settings.setValue(f"input/{item_id}", edit.text())

    # ---------- 模式 / 场景 / 启用状态 ----------
    def set_mode(self, mode, persist=True):
        if mode not in ("add", "set"):
            mode = "add"
        self.mode = mode
        self.btn_add.setChecked(mode == "add")
        self.btn_set.setChecked(mode == "set")
        self.model.set_mode(mode)
        self._update_enabled_states()
        if persist:
            self._settings.setValue("mode", mode)

    def _is_visible(self, item):
        return item_available(item.id, self.current_scene)

    def _update_enabled_states(self):
        connected = bool(self.connected and self.core and self.core.ready)
        self.model.set_connected(connected)
        self.btn_save.setEnabled(connected)
        self.btn_backup.setEnabled(connected)
        self.btn_probe.setEnabled(connected)
        self.btn_export.setEnabled(bool(self._last_probe_text))
        self.btn_clear_hotkeys.setEnabled(bool(self.hotkey_specs))
        for item in ITEMS:
            iid = item.id
            avail = item_available(iid, self.current_scene)
            set_ok = not (self.mode == "set" and item.kind in ("mutagen", "dark"))
            self.edits[iid].setEnabled(connected and avail)
            self.action_buttons[iid].setEnabled(connected and avail and set_ok)
            self.action_buttons[iid].setText(self.model.action_text(iid))
            if not connected:
                tip = tr("尚未连接游戏，请先点击「连接 / 重连」。",
                         "Not connected; click \"Connect / Reconnect\" first.")
            elif not avail:
                tip = row_hint(iid)
            elif not set_ok:
                tip = tr("诱变剂 / 暗物质仅支持增加。", "Mutagen / Dark Matter only support adding.")
            else:
                verb = tr("设为", "Set") if self.mode == "set" else tr("增加", "Add")
                tip = tr("以「{verb}」写入输入数值（输入框回车同样执行）。",
                         "Write the input value using \"{verb}\" (Enter in the input box does the same).",
                         verb=verb)
            self.action_buttons[iid].setToolTip(tip)
            self.hotkey_buttons[iid].setToolTip(self._hotkey_tooltip(iid))
            self._sync_cell_wrap(iid)

    def _refresh_scene_text(self):
        kind = self.current_scene
        if kind == "unknown":
            self.scene_text.setText("")
        else:
            self.scene_text.setText(tr("场景：{scene}", "Scene: {scene}", scene=scene_name(kind)))

    def apply_scene(self, kind):
        old = self.current_scene
        self.current_scene = kind
        self._refresh_scene_text()
        for item in ITEMS:
            label = self.core.label_for(item, kind) if self.core else item_label(item.id)
            self.model.set_label(item.id, label)
        self.model.set_scene(kind)
        self._update_enabled_states()
        if kind != old and kind not in ("unknown", "other"):
            self.add_status(tr("场景切换：{scene}", "Scene changed: {scene}", scene=scene_name(kind)), "info")

    # ---------- 连接 ----------
    def _conn_text(self):
        if self._conn_state == "on":
            return tr("已连接 · PID {pid}", "Connected · PID {pid}", pid=self._conn_pid)
        if self._conn_state == "busy":
            return tr("连接中…", "Connecting…")
        return tr("未连接", "Not connected")

    def _refresh_conn_text(self):
        self.connText.setText(self._conn_text())

    def _update_connect_button(self):
        if self._connect_label_state == "busy":
            self.btn_connect.setText(tr("连接中…", "Connecting…"))
        elif self._connect_label_state == "reconnect":
            self.btn_connect.setText(tr("重连", "Reconnect"))
        else:
            self.btn_connect.setText(tr("连接 / 重连", "Connect / Reconnect"))

    def _set_conn_state(self, state, text=None, pid=None):
        self._conn_state = state
        if pid is not None:
            self._conn_pid = pid
        self.connDot.setProperty("state", state)
        self._repolish(self.connDot)
        self.connText.setText(text if text is not None else self._conn_text())

    def connect_game(self):
        if self.worker is not None and self.worker.isRunning():
            return
        if self.core:
            try:
                self.core.disconnect()
            except Exception:
                pass
        self.core = None
        self.connected = False
        self.current_scene = "unknown"
        self._last_monitor_error = None
        self.btn_connect.setEnabled(False)
        self._connect_label_state = "busy"
        self._update_connect_button()
        self._set_conn_state("busy")
        self.scene_text.setText("")
        self.model.set_values({})
        self._update_enabled_states()
        self.add_status(tr("正在查找游戏进程并连接…", "Looking for the game process and connecting…"), "info")
        self.worker = ConnectWorker()
        self.worker.finished_signal.connect(self._on_connected)
        self.worker.start()

    def _on_connected(self, core, err):
        self.btn_connect.setEnabled(True)
        self._connect_label_state = "reconnect"
        self._update_connect_button()
        if err:
            self.core = None
            self.connected = False
            self.current_scene = "unknown"
            self._set_conn_state("off")
            self.scene_text.setText("")
            self.model.set_values({})
            self._update_enabled_states()
            self.add_status(tr("连接失败：{err}", "Connection failed: {err}", err=err), "err")
            return
        self.core = core
        self.connected = True
        self.current_scene = "unknown"
        self._set_conn_state("on", pid=core.pid)
        self.add_status(tr("已连接（PID {pid}），Mono 已就绪。",
                           "Connected (PID {pid}); Mono is ready.", pid=core.pid), "ok")
        self.refresh_monitor(force=True)
        self._update_enabled_states()

    def refresh_monitor(self, force=False):
        if not self.core or not self.core.ready or not self.connected:
            if force:
                self.model.set_values({})
                self.scene_text.setText("")
                self.model.set_connected(False)
                self._update_enabled_states()
            return
        try:
            kind = self.core.scene_kind()
            if kind != self.current_scene:
                self.apply_scene(kind)
            self.model.set_values(self.core.row_values())
            self._last_monitor_error = None
        except Exception as e:
            msg = tr("读取失败：{err}", "Read failed: {err}", err=e)
            if msg != self._last_monitor_error:
                self._last_monitor_error = msg
                self.add_status(msg, "err")

    # ---------- 操作 ----------
    def run_action(self, item_id):
        if not self.core or not self.core.ready or not self.connected:
            self.add_status(tr("失败：尚未连接游戏。", "Failed: not connected to the game."), "err")
            return
        item = self._item(item_id)
        if not item:
            self.add_status(tr("失败：未知项目。", "Failed: unknown item."), "err")
            return
        if not item_available(item_id, self.current_scene):
            self.add_status(tr("失败：{hint}。", "Failed: {hint}.", hint=row_hint(item_id)), "err")
            return
        if self.mode == "set" and item.kind in ("mutagen", "dark"):
            self.add_status(tr("失败：诱变剂 / 暗物质只支持「增加」。",
                               "Failed: Mutagen / Dark Matter only support \"Add\"."), "err")
            return
        text = self.edits[item_id].text()
        try:
            msg = self.core.execute(item_id, text, self.mode == "set")
            self._settings.setValue(f"input/{item_id}", text)
            self.add_status(msg, "ok")
            # Signature move: the changed channel stays lit until noticed.
            self.model.set_flash(item_id)
            self._sync_cell_wrap(item_id)
            QTimer.singleShot(3600, lambda iid=item_id: self._clear_flash(iid))
        except (TrainerError, ValueError, BridgeError) as e:
            self.add_status(tr("失败：{err}", "Failed: {err}", err=e), "err")
        except Exception as e:
            self.add_status(tr("失败（异常）：{err}", "Failed (exception): {err}", err=e), "err")
        self.refresh_monitor(force=True)

    def _clear_flash(self, item_id: str):
        if getattr(self, "_cleaned", False):
            return
        if self.model.flash_item == item_id:
            self.model.set_flash(None)
            self._sync_cell_wrap(item_id)

    def save_game(self, deep: bool):
        if not self.core or not self.core.ready or not self.connected:
            self.add_status(tr("失败：尚未连接游戏。", "Failed: not connected to the game."), "err")
            return
        try:
            self.add_status(self.core.save_game(deep), "ok")
        except Exception as e:
            self.add_status(tr("失败：{err}", "Failed: {err}", err=e), "err")

    def probe_once(self):
        if not self.core or not self.core.ready or not self.connected:
            self.add_status(tr("失败：尚未连接游戏。", "Failed: not connected to the game."), "err")
            return
        try:
            data = self.core.probe_data()
        except Exception as e:
            self.add_status(tr("探测失败：{err}", "Probe failed: {err}", err=e), "err")
            return
        if not data:
            self.add_status(tr("探测失败：尚未解析游戏数据。",
                               "Probe failed: game data not resolved."), "err")
            return
        self.probe_summary.setText(tr(
            "时间：{time} ｜ 场景：{scene} ｜ Logits：{logits} ｜ 达尔文元素：{darwinium}\n"
            "累计诱变剂（stat_science）：{science}",
            "Time: {time} | Scene: {scene} | Logits: {logits} | Darwinium: {darwinium}\n"
            "Total mutagen (stat_science): {science}",
            time=data["time"], scene=data["scene_text"], logits=data["logits"],
            darwinium=data["darwinium"], science=data["science"]))
        slots = data["slots"]
        self.probe_table.setRowCount(len(slots))
        for r, row in enumerate(slots):
            self.probe_table.setRowHeight(r, 28)
            for c, key in enumerate(("slot", "name", "value", "note")):
                cell = QTableWidgetItem(str(row[key]))
                cell.setFlags(cell.flags() & ~Qt.ItemIsEditable)
                if c in (0, 2):
                    cell.setTextAlignment(int(Qt.AlignCenter))
                self.probe_table.setItem(r, c, cell)
        lines = [
            tr("[{time}] 场景：{scene}  ｜  只读探测（未写入内存）",
               "[{time}] Scene: {scene}  |  Read-only probe (no memory writes)",
               time=data["time"], scene=data["scene_text"]),
            tr("Logits：{l}  ｜  达尔文元素：{d}", "Logits: {l}  |  Darwinium: {d}",
               l=data["logits"], d=data["darwinium"]),
            tr("ItemInfo[stat_science].owned（累计诱变剂，非知识）：{s}",
               "ItemInfo[stat_science].owned (total mutagen, not knowledge): {s}", s=data["science"]),
        ]
        for row in slots:
            lines.append(tr("槽位{slot} {name} = {value}  — {note}",
                            "Slot {slot} {name} = {value}  — {note}",
                            slot=row["slot"], name=row["name"], value=row["value"], note=row["note"]))
        self._last_probe_text = "\n".join(lines)
        self.btn_export.setEnabled(True)
        self.add_status(tr("已读取 Cry 槽位（只读）。", "Read Cry slots (read-only)."), "ok")

    def export_probe(self):
        text = self._last_probe_text
        if not text:
            self.add_status(tr("暂无探测记录可导出。", "No probe result to export."), "info")
            return
        try:
            with PROBE_LOG.open("a", encoding="utf-8") as f:
                f.write(text + "\n" + "-" * 60 + "\n")
            self.add_status(tr("已导出探测日志：{path}", "Probe log exported: {path}", path=PROBE_LOG), "ok")
        except Exception as e:
            self.add_status(tr("导出失败：{err}", "Export failed: {err}", err=e), "err")


def main():
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    try:
        app = QApplication(sys.argv)
        app.setApplicationName("CellToSingularityTrainer")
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
