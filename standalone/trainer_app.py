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
from PyQt5.QtGui import (QFont, QFontDatabase, QColor, QFontMetrics, QIcon, QPalette,
                         QPixmap, QPainter, QLinearGradient, QBrush, QPen, QPainterPath)
from PyQt5.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
                             QHBoxLayout, QLabel, QLineEdit, QPushButton,
                             QPlainTextEdit, QTableView, QHeaderView,
                             QAbstractItemView, QTabWidget, QMenu, QTableWidget,
                             QTableWidgetItem, QSystemTrayIcon, QSizePolicy,
                             QMessageBox, QFrame, QStyledItemDelegate, QScrollArea,
                             QToolButton, QDoubleSpinBox, QStyle, QStyleOption,
                             QLayout, QSpacerItem)

sys.path.insert(0, str(Path(__file__).resolve().parent))
import i18n
from i18n import tr
from bridge_client import MonoBridge, find_process_id, BridgeError
from trainer_core import (TrainerCore, TrainerError, ITEMS, ITEM_BY_ID, EXE_NAME,
                          BASE_ITEMS, EVENT_ITEM_TEMPLATES, ALL_ITEM_IDS,
                          item_by_id, GAME_VERSION, check_save_version, scene_name,
                          row_hint, item_label, item_available, parse_amount,
                          save_item_ids)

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
ROW_HEIGHT = 30
COMPACT_ROW_HEIGHT = 26
HEADER_HEIGHT = 24
DEFAULT_SIZE = (640, 620)
MIN_TABLE_ROWS = 5
LAYOUT_VERSION = 3  # 窗口布局版本：v3 起高度随可见货币行数自适应
APP_VERSION = "52_46"


def unlock_desc():
    return tr("开启后自动持续购买研究面板中买得起的进化 / 技术节点："
              "买下节点后新解锁出来的节点、以及货币增加后都会继续，"
              "没有可买节点时待命，直到再次点击关闭。"
              "走游戏原生购买流程，总花费不会超过当前货币。",
              "While on, keeps buying affordable evolution / tech nodes in the research panel: "
              "newly unlocked nodes and growing currency are picked up automatically, and it "
              "stands by when nothing is affordable until you click again to turn it off. "
              "Uses the game's own purchase flow; total cost never exceeds your currency.")


def upgrade_desc():
    return tr("在超越 / 中生代山谷等卡片玩法中，开启后自动持续升级已收集够且买得起的卡片："
              "卡片收集进度或货币增加后会自动继续，没有可升级卡片时待命，直到再次点击关闭。"
              "不会改变收集进度，也不模拟抽卡。",
              "In card-upgrade scenes such as Beyond / Mesozoic Valley, keeps upgrading cards "
              "that are ready and affordable: it resumes when new cards are collected or currency "
              "grows, and stands by when nothing is upgradable until you click again to turn it off. "
              "Does not change collection progress or simulate drawing cards.")


def flux_desc():
    return tr("点一次触发游戏内「时光流动」：可自定义模拟时长（0.1~24 小时，默认 1 小时），"
              "按设定时长结算一波产出，跳过达尔文元素花费与冷却（主模拟 / 中生代山谷可用；超越场景原版隐藏该入口，为避免锁住界面未开放）。"
              "结算期间游戏会播放原生动画并弹出收获窗口，在游戏里点「确定」后即可再次点击。",
              "Trigger the game's own Time Flux: choose the simulated duration (0.1–24 hours, "
              "default 1 hour) to settle one wave of production, skipping Darwinium cost and cooldown "
              "(Main Simulation / Mesozoic Valley only; the vanilla entry is hidden in Beyond and forcing it "
              "can lock the UI, so it is disabled there). "
              "The game plays its native animation and shows a reward popup; click OK in-game before triggering again.")


def flux_brief():
    return tr("可调模拟时长（默认 1 小时），按设定时长结算一次时光流动，免花费、免冷却（主模拟 / 中生代山谷）。",
              "Adjustable simulated duration (default 1 hour); settles one Time Flux payout "
              "for free and without cooldown (Main Simulation / Mesozoic Valley).")


def flux_reason_text(reason: str) -> str:
    if reason == "busy":
        return tr("上一次时光流动的结算窗口还开着，请先在游戏里点「确定」",
                  "The previous Time Flux reward popup is still open; click OK in-game first")
    if reason == "unsupported":
        return tr("当前游戏版本不支持时光流动入口", "This game version lacks the Time Flux entry")
    if reason == "no_effect":
        return tr("当前场景没有时光流动组件", "No Time Flux component in the current scene")
    if reason == "beyond_unsupported":
        return tr("超越场景原版隐藏了时光流动入口，为避免锁住界面未开放",
                  "Beyond hides the Time Flux entry; disabled there to avoid locking the UI")
    if reason == "stopped":
        return tr("已手动停止", "stopped manually")
    return str(reason)


def unlock_brief():
    return tr("自动买下研究面板中买得起的节点；新节点出现后会继续，再点一次按钮即可停止。",
              "Buys affordable research nodes for you and keeps going as new ones appear. "
              "Click the button again to stop.")


def upgrade_brief():
    return tr("自动升级已集齐且买得起的卡片；进度或货币增加后会继续，再点一次按钮即可停止。",
              "Keeps upgrading ready and affordable cards as progress or currency grows. "
              "Click the button again to stop.")


def faq_text():
    return tr(
        "Q：熵和星尘为什么分成两行？\n"
        "A：它们是不同场景里的同类资源（主模拟叫「熵」，超越叫「星尘」），分开显示更清楚，按场景自动启用对应一行。\n\n"
        "Q：诱变剂、暗物质为什么只能「增加」？\n"
        "A：这两种资源与游戏进度挂钩，直接覆盖成较小值可能影响进度，因此只允许增加。\n\n"
        "Q：探索活动货币有几种？\n"
        "A：由当前活动配置决定（1~4 种），只在活动场景出现，名称按活动图标自动生成；修改器只显示当前场景可用的货币。\n\n"
        "Q：「自动解锁」和直接改货币有什么区别？\n"
        "A：自动解锁走游戏自己的购买流程，开启后会自动把研究面板里买得起的节点逐个买下；买下前置节点后新解锁的节点、以及之后货币增加时都会自动继续，直到你再次点击关闭；不会凭空产钱，也不绕过购买力检测。\n\n"
        "Q：「自动升级」会帮我攒卡片吗？\n"
        "A：不会。它只自动升级已经收集够、且买得起的卡片，不改变收集进度，也不模拟抽卡；没有可升级卡片时会待命，再点一次关闭。\n\n"
        "Q：「时光流动」按钮做了什么？\n"
        "A：调用游戏自己的免费时光流动入口，模拟时长可自行调节（0.1~24 小时，默认 1 小时），按设定时长结算一波产出，不花达尔文元素、不等冷却（主模拟 / 中生代山谷可用；超越场景原版隐藏入口，强行启用会锁住界面，因此未开放）。游戏仍会播放动画并弹出收获窗口，点「确定」后即可再次触发。\n\n"
        "Q：修改后游戏里没生效？\n"
        "A：先确认已连接，再到「诊断」页点「立即保存」；若仍不显示，重启游戏让存档重新载入。",
        "Q: Why are Entropy and Stardust on separate rows?\n"
        "A: They are the same kind of resource in different scenes (Entropy in the Main Simulation, "
        "Stardust in Beyond). Splitting them is clearer; the matching row enables per scene.\n\n"
        "Q: Why are Mutagen / Dark Matter add-only?\n"
        "A: These tie to game progress; overwriting them with a smaller value could disrupt "
        "progress, so only adding is allowed.\n\n"
        "Q: How many event currencies are there?\n"
        "A: The current event decides (1–4); they only appear in event scenes and their "
        "labels are generated from the event's icons. Only currencies usable in the current "
        "scene are shown.\n\n"
        "Q: How is Auto Unlock different from editing currency directly?\n"
        "A: Auto Unlock uses the game's own purchase flow. Once turned on, it buys affordable "
        "research nodes automatically, keeps going as newly unlocked nodes appear or currency "
        "grows, and stays on until you click again to turn it off. It never creates currency "
        "or bypasses affordability checks.\n\n"
        "Q: Does Auto Upgrade collect cards for me?\n"
        "A: No. It only upgrades cards that are already ready and affordable; it never changes "
        "collection progress or simulates card draws, and stands by when nothing is upgradable "
        "until you click again to turn it off.\n\n"
        "Q: What does the Time Flux button do?\n"
        "A: It calls the game's own free Time Flux entry to settle one production payout for the "
        "simulated duration you choose (0.1–24 hours, default 1 hour), with no Darwinium cost "
        "and no cooldown (Main Simulation / Mesozoic Valley only; Beyond hides the entry and forcing "
        "it can lock the UI, so it is disabled there). The game still plays its animation "
        "and reward popup; click OK in-game "
        "before triggering it again.\n\n"
        "Q: Changes do not show up in the game?\n"
        "A: Confirm you are connected, then use \"Save Now\" on the Diagnostics tab. "
        "If it still does not appear, restart the game to reload the save.")


def bulk_reason_text(reason: str) -> str:
    """把批量操作结束原因翻译成玩家语言。"""
    if reason == "error":
        return tr("执行失败，请查看日志", "failed; see the log")
    if reason == "cannot_afford":
        return tr("货币不足，已停止", "not enough currency, stopped")
    if reason == "no_ready":
        return tr("卡片收集进度不足，先把卡片凑齐",
                  "cards not ready yet (collect enough duplicates first)")
    if reason in ("empty", "no_progress", "done"):
        return tr("已到当前可购买上限", "reached the current limit")
    if reason == "limit":
        return tr("达到本次操作上限", "reached this run's limit")
    if reason == "stopped":
        return tr("已手动停止", "stopped manually")
    if reason == "wrong_scene":
        return tr("仅主模拟研究面板支持自动解锁；卡片场景请用自动升级",
                  "Auto Unlock works only in the Main Simulation research panel; use Auto Upgrade for card scenes")
    if reason == "no_display":
        return tr("未找到研究面板显示列表，请先打开研究面板",
                  "Research panel list not found; open the research panel first")
    return str(reason)


def auto_standby_text(reason: str, op: str) -> str:
    """高级页状态胶囊的待命原因（玩家语言，一行以内）。"""
    if op == "upgrade":
        if reason == "wrong_scene":
            return tr("待命 · 切回卡片场景后继续", "Standby · returns in card scenes")
        if reason == "cannot_afford":
            return tr("待命 · 货币不足", "Standby · not enough currency")
        return tr("待命 · 等待可升级卡片", "Standby · waiting for upgradable cards")
    if reason == "wrong_scene":
        return tr("待命 · 切回主模拟后继续", "Standby · returns in Main Simulation")
    if reason == "no_display":
        return tr("待命 · 请打开研究面板", "Standby · open the research panel")
    if reason == "cannot_afford":
        return tr("待命 · 货币不足", "Standby · not enough currency")
    return tr("待命 · 等待可买节点", "Standby · waiting for affordable nodes")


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
        accent="#0a7369", accent_hover="#08635a", accent_soft="#d8f3ee",
        accent_text="#ffffff",
        scene_soft="#ebe6fc", scene_text="#5b3ec9",
        mode_soft="#fdf2d9", mode_text="#9a6400",
        ok="#126c33", err="#dc2626",
        dot_on="#0a7369", busy="#c47a06", off="#9aa4b8",
        channel_icon="#0a7369", channel_locked="#aab4c6",
        value_live="#0c4a44", value_locked="#9aa4b8",
        flash="#d8f3ee",
    )


def build_qss(dark: bool) -> str:
    return string.Template(QSS_TEMPLATE).substitute(theme_palette(dark))


QSS_TEMPLATE = r"""
QMainWindow { background: $window; }
QWidget { color: $text; }
QScrollArea { background: transparent; border: none; }
QScrollArea > QWidget > QWidget { background: transparent; }

/* ---- Header band: the console's core identity ---- */
QWidget#headerBand {
    background: $band;
    border: 1px solid $border;
    border-radius: 10px;
}
QLabel#appTitle { color: $text; font-weight: bold; font-size: 14px; }
QLabel#appSub { color: $muted; font-size: 10px; }
QLabel#versionChip {
    background: $elevated; color: $muted; border: 1px solid $border;
    border-radius: 5px; padding: 2px 6px; font-size: 10px; font-weight: bold;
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
QLabel#connText { color: $text; font-weight: bold; font-size: 12px; }
QLabel#sceneText {
    background: $scene_soft; color: $scene_text; border-radius: 5px;
    padding: 3px 9px; font-size: 11px; font-weight: bold;
}

/* ---- Tabs ---- */
QTabWidget::pane {
    border: 1px solid $border; border-radius: 10px; background: $surface; top: -1px;
}
QTabBar::tab { background: transparent; color: $muted; padding: 4px 14px; border: none; }
QTabBar::tab:selected { color: $accent; border-bottom: 2px solid $accent; font-weight: bold; }
QTabBar::tab:hover:!selected { color: $text; }

/* ---- Mode segmented control ---- */
QWidget#modeGroup {
    background: $elevated; border: 1px solid $border; border-radius: 8px; padding: 2px;
}
QLabel#modeLabel { color: $muted; font-weight: bold; font-size: 12px; }
QPushButton[seg="true"] {
    background: transparent; border: 1px solid transparent; border-radius: 6px;
    padding: 2px 11px; color: $muted; font-weight: bold;
}
QPushButton#headerBtn, QToolButton#headerBtn {
    background: $elevated; border: 1px solid $border; border-radius: 7px;
    padding: 3px 8px; font-size: 11px; color: $text;
}
QPushButton#headerBtn:hover, QToolButton#headerBtn:hover { background: $hover; }
QPushButton#headerBtn:pressed, QToolButton#headerBtn:pressed { background: $pressed; }
QPushButton#headerBtn:disabled, QToolButton#headerBtn:disabled {
    background: $disabled_bg; color: $disabled_text; border-color: $disabled_border;
}
QPushButton[seg="true"]:hover { color: $text; }
QPushButton[seg="true"]:checked {
    background: $accent; border-color: $accent; color: $accent_text;
}
QLabel#hintLabel, QLabel#diagHint, QLabel#probeSummary, QLabel#probeEmpty {
    color: $muted;
}
QLabel#probeEmpty { font-size: 10px; padding: 6px 2px; }
QLabel#sectionLabel { color: $muted; font-size: 11px; font-weight: bold; }
QLabel#sectionTitle { color: $text; font-size: 14px; font-weight: bold; }
QLabel#cardDesc { color: $muted; font-size: 12px; }
QLabel#autoPill {
    background: $elevated; border: 1px solid $border; border-radius: 5px;
    padding: 2px 7px; color: $muted; font-size: 10px;
}
QLabel#autoPill[state="running"] { background: $accent_soft; border-color: $accent; color: $accent; }
QLabel#autoPill[state="standby"] { background: $mode_soft; border-color: $mode_soft; color: $mode_text; }
QFrame#infoCard {
    background: $surface; border: 1px solid $border; border-radius: 10px;
}
QPushButton[bigAction="true"] { min-height: 36px; font-size: 13px; font-weight: bold; }
QPlainTextEdit {
    background: $input; border: 1px solid $border; border-radius: 7px;
    padding: 5px 7px; color: $text;
}
QPlainTextEdit#faqBox { color: $muted; }

/* ---- Scrollbars (subtle, theme-matched) ---- */
QScrollBar:vertical { background: transparent; border: none; width: 8px; margin: 2px; }
QScrollBar::handle:vertical { background: $border; border-radius: 4px; min-height: 18px; }
QScrollBar::handle:vertical:hover { background: $muted; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollBar:horizontal { background: transparent; border: none; height: 8px; margin: 2px; }
QScrollBar::handle:horizontal { background: $border; border-radius: 4px; min-width: 18px; }
QScrollBar::handle:horizontal:hover { background: $muted; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0px; }
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: transparent; }

/* ---- Cell backdrops (match delegate-painted channel strip) ---- */
QWidget#cellWrap { background: $row; }
QWidget#cellWrap[tone="alt"] { background: $row_alt; }
QWidget#cellWrap[tone="locked"] { background: $row_locked; }
QWidget#cellWrap[tone="flash"] { background: $flash; }
QLabel#headerEmblem { background: transparent; }

/* ---- Channel table ---- */
QTableView {
    background: $surface; color: $text; border: 1px solid $border;
    border-radius: 8px; gridline-color: $hairline;
}
QHeaderView::section {
    background: $header; color: $muted; border: none;
    border-bottom: 1px solid $border; padding: 4px 6px; font-size: 11px; font-weight: bold;
}
QHeaderView#vHeader::section { padding: 0px; border: none; }
QTableWidget {
    background: $surface; color: $text; border: 1px solid $border;
    border-radius: 8px; gridline-color: $hairline;
}

/* ---- Inputs ---- */
QLineEdit {
    background: $input; border: 1px solid $border; border-radius: 6px;
    padding: 1px 6px; color: $text;
    selection-background-color: $accent; selection-color: $accent_text;
}
QLineEdit:focus { border: 1px solid $accent; }
QLineEdit:disabled { background: $disabled_bg; color: $disabled_text; border-color: $disabled_border; }
QDoubleSpinBox {
    background: $input; border: 1px solid $border; border-radius: 6px;
    padding: 1px 6px; color: $text; min-height: 24px;
}
QDoubleSpinBox:focus { border: 1px solid $accent; }
QDoubleSpinBox:disabled { background: $disabled_bg; color: $disabled_text; border-color: $disabled_border; }

/* ---- Buttons ---- */
QPushButton {
    background: $elevated; border: 1px solid $border; border-radius: 7px;
    padding: 2px 9px; color: $text;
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
QPushButton[rowAction="true"] { padding: 2px 7px; font-weight: bold; }
QPushButton[hotkey="true"] { padding: 2px 5px; color: $muted; }
QPushButton[hotkey="true"][assigned="true"] { color: $accent; border-color: $accent; }
QPushButton:focus, QToolButton:focus { outline: 2px solid $accent; outline-offset: 1px; }
QPushButton[primary="true"]:focus { outline: 2px solid $text; outline-offset: 1px; }
QTabBar::tab:focus { color: $text; border-bottom: 2px solid $accent; }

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


class BulkWorker(QThread):
    """Run bulk unlock/upgrade off the GUI thread so the window stays responsive."""

    finished_signal = pyqtSignal(str, object, object)  # op, result dict or None, error str or None
    progress_signal = pyqtSignal(str, int)             # op, count so far

    def __init__(self, core, op: str, candidate_ids=None, limit: int = 1000):
        super().__init__()
        self.core = core
        self.op = op
        self.candidate_ids = candidate_ids or []
        self.limit = limit
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        def progress(count):
            self.progress_signal.emit(self.op, count)

        try:
            if self.op == "unlock":
                res = self.core.bulk_unlock(candidate_ids=self.candidate_ids,
                                            limit=self.limit,
                                            should_stop=lambda: self._stop,
                                            on_progress=progress)
            else:
                res = self.core.bulk_upgrade(self.candidate_ids, limit=self.limit,
                                             should_stop=lambda: self._stop,
                                             on_progress=progress)
            self.finished_signal.emit(self.op, res, None)
        except Exception as e:
            self.finished_signal.emit(self.op, None, str(e))


class TimeFluxWorker(QThread):
    """Run one Time Flux settlement off the GUI thread."""

    finished_signal = pyqtSignal(object, object)  # res dict or None, error str or None

    def __init__(self, core, hours=1.0):
        super().__init__()
        self.core = core
        self.hours = hours
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        try:
            res = self.core.trigger_time_flux(hours=self.hours, wait_timeout=0.5,
                                              should_stop=lambda: self._stop)
            if res.get("ok"):
                # 原生协程的动画时长约 inDuration + outDuration = 4s；
                # 之后弹出收获窗口，锁由玩家点「确定」清除，这里不再等待。
                self.core._pause(4.5, lambda: self._stop)
            self.finished_signal.emit(res, None)
        except Exception as e:
            self.finished_signal.emit(None, str(e))


class HotkeyFilter(QAbstractNativeEventFilter):
    WM_HOTKEY = 0x0312

    def __init__(self, callback):
        super().__init__()
        self.callback = callback

    def nativeEventFilter(self, event_type, message):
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
    """Table model for the currency rows (base rows + dynamic event currency rows)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.values: dict[str, str] = {}
        self.items = list(ITEMS)
        self.inputs = {it.id: it.default for it in self.items}
        self.hotkey_labels = {it.id: tr("未设置", "Not set") for it in self.items}
        self.labels = {it.id: item_label(it.id) for it in self.items}
        self.available = {it.id: True for it in self.items}
        self.connected = False
        self.scene = "unknown"
        self.mode = "add"
        self.flash_item = None

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.items)

    def set_items(self, items):
        """切换行集合（活动货币数量变化时由窗口调用）。保留已有行的输入/热键/标签。"""
        items = list(items)
        if [it.id for it in items] == [it.id for it in self.items]:
            return False
        self.beginResetModel()
        self.items = items
        for it in items:
            self.inputs.setdefault(it.id, it.default)
            self.hotkey_labels.setdefault(it.id, tr("未设置", "Not set"))
            self.labels.setdefault(it.id, item_label(it.id))
            self.available.setdefault(it.id, item_available(it.id, self.scene))
        self.endResetModel()
        return True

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
        return self.items[row] if 0 <= row < len(self.items) else None

    def action_text(self, item_id: str) -> str:
        item = item_by_id(item_id)
        if self.mode == "set" and item is not None and item.kind in ("mutagen", "dark"):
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
        self.available = {it.id: item_available(it.id, scene) for it in self.items}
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
            row = next((i for i, it in enumerate(self.items) if it.id == item_id), -1)
            if row >= 0:
                self.dataChanged.emit(self.index(row, COL_HOTKEY), self.index(row, COL_HOTKEY))


class ElidedLabel(QLabel):
    """长文字省略号化，同时保留完整文本供日志与无障碍读取。"""

    def paintEvent(self, event):
        text = self.text()
        fm = QFontMetrics(self.font())
        avail = max(20, self.width() - 12)
        if self.wordWrap() or fm.horizontalAdvance(text) <= avail:
            super().paintEvent(event)
            return
        opt = QStyleOption()
        opt.initFrom(self)
        painter = QPainter(self)
        self.style().drawPrimitive(QStyle.PE_Widget, opt, painter, self)
        painter.setPen(self.palette().color(QPalette.WindowText))
        painter.drawText(QRect(6, 0, avail, self.height()),
                         int(Qt.AlignVCenter | Qt.AlignLeft | Qt.TextSingleLine),
                         fm.elidedText(text, Qt.ElideRight, avail))


class SceneChip(ElidedLabel):
    """场景芯片：无场景时整体隐藏，避免留下空白胶囊。"""

    def setText(self, text):
        super().setText(text)
        self.setVisible(bool(text))


class StatusLabel(ElidedLabel):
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
        self.bulk_worker = None
        self.flux_worker = None
        self._flux_running = False
        self._bulk_active_op = None
        self.auto_unlock = False
        self.auto_upgrade = False
        self._auto_run = False
        self._auto_last_reason = None
        self._auto_last_upgrade_reason = None
        self._auto_counts = {"unlock": 0, "upgrade": 0}
        self._auto_live_count = {"unlock": 0, "upgrade": 0}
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
        self._auto_unlock_timer = QTimer(self)
        self._auto_unlock_timer.setSingleShot(True)
        self._auto_unlock_timer.timeout.connect(self._auto_unlock_tick)
        self._auto_upgrade_timer = QTimer(self)
        self._auto_upgrade_timer.setSingleShot(True)
        self._auto_upgrade_timer.timeout.connect(self._auto_upgrade_tick)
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
        self.app_title.setText(tr("Cell to Singularity 修改器", "Cell to Singularity"))
        self.app_sub.setText(tr("进化核心控制台", "Evolution console"))
        self._refresh_conn_text()
        self._update_conn_tooltip()
        self._update_connect_button()
        self._sync_tool_menu()
        self._refresh_scene_text()
        self.btn_topmost.setText(tr("置顶", "Top"))
        self.btn_topmost.setToolTip(tr("窗口置顶显示", "Keep window on top"))
        self.btn_compact.setText(tr("紧凑", "Compact"))
        self.btn_compact.setToolTip(tr("紧凑模式：缩小行高并隐藏高级页与诊断页",
                                       "Compact mode: smaller rows, advanced & diagnostics hidden"))
        self.btn_hide.setText(tr("隐藏", "Hide"))
        self.btn_hide.setToolTip(tr("隐藏到系统托盘（Ctrl+Alt+H 可再次显示）",
                                    "Hide to tray (Ctrl+Alt+H to show again)"))
        self.btn_lang.setText(i18n.language_name())
        self.btn_lang.setToolTip(tr("当前语言：简体中文，点击切换为 English",
                                    "Current language: English, click to switch to 简体中文"))
        main_idx = self.tabs.indexOf(self.main_page)
        if main_idx >= 0:
            self.tabs.setTabText(main_idx, tr("修改器", "Trainer"))
        adv_idx = self.tabs.indexOf(self.advanced_page)
        if adv_idx >= 0:
            self.tabs.setTabText(adv_idx, tr("高级", "Advanced"))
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
        self.hint_label.setText(tr("填数字 → 点「增加」；覆盖原值选「设为」",
                                   "Enter a number → click Add; Set overwrites"))
        for edit in self.edits.values():
            edit.setToolTip(tr("输入数值后按回车执行；右键可快捷填充",
                               "Enter a value and press Enter; right-click for quick fill"))
        self.btn_connect.setToolTip(tr("查找游戏进程并连接 Mono 桥",
                                       "Find the game process and connect to the Mono bridge"))
        self.btn_backup_quick.setText(tr("先备份", "Back Up First"))
        self.btn_backup_quick.setToolTip(tr("修改前备份存档，建议先点一下",
                                            "Back up your save before editing (recommended)"))
        self.btn_save_quick.setText(tr("立即保存", "Save Now"))
        self.btn_save_quick.setToolTip(tr("让游戏马上保存当前进度",
                                          "Ask the game to save your progress now"))
        self.btn_save.setText(tr("立即保存", "Save Now"))
        self.btn_save.setToolTip(tr("请求游戏立即写入存档（WriteSaveFile）",
                                    "Ask the game to write the save file now (WriteSaveFile)"))
        self.btn_backup.setText(tr("深度备份", "Deep Backup"))
        self.btn_backup.setToolTip(tr("执行 SaveDeepBackup，修改前先备份",
                                      "Run SaveDeepBackup before making changes"))
        self.btn_clear_hotkeys.setText(tr("清除热键", "Clear Hotkeys"))
        self.btn_clear_hotkeys.setToolTip(tr("清除全部已设置的热键", "Clear all configured hotkeys"))
        self.btn_reset_inputs.setText(tr("重置输入", "Reset Inputs"))
        self.btn_reset_inputs.setToolTip(tr("把所有输入框恢复为默认值", "Restore all input boxes to their defaults"))
        self.adv_hint.setText(tr("开启后自动持续进行；买不起时待命，货币或卡片增加后会继续，再点一次按钮即可停止。",
                                 "Turn on to keep running; stands by when nothing is affordable and resumes as "
                                 "currency or cards grow. Click the button again to stop."))
        self.adv_unlock_title.setText(tr("自动解锁研究", "Auto Unlock Research"))
        self.adv_unlock_desc.setText(unlock_brief())
        self.adv_upgrade_title.setText(tr("自动升级卡片", "Auto Upgrade Cards"))
        self.adv_upgrade_desc.setText(upgrade_brief())
        self.adv_flux_title.setText(tr("时光流动", "Time Flux"))
        self.adv_flux_desc.setText(flux_brief())
        self.adv_flux_hours_label.setText(tr("模拟时长（小时）", "Simulated hours"))
        self.flux_hours.setToolTip(flux_desc())
        self._sync_bulk_buttons(self._bulk_active_op)
        self.diag_save_label.setText(tr("保存与备份", "Save & Backup"))
        self.diag_faq_label.setText(tr("常见疑问", "Common Questions"))
        self.faq_box.setPlainText(faq_text())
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
        self.probe_empty.setText(tr("点击「探测一次」查看 8 个 Cry 槽位（只读，不会写入内存）。",
                                    "Click \"Probe Now\" to inspect the 8 Cry slots (read-only)."))
        self.log_label.setText(tr("操作日志", "Operation Log"))
        self.status.setPlaceholderText(tr("操作记录会显示在这里。", "Operation records appear here."))
        self.status_label.setToolTip(tr("点击查看完整操作日志", "Click to view the full action log"))
        self.btn_log.setText(tr("日志", "Log"))
        self.btn_log.setToolTip(tr("查看完整操作日志", "View the full operation log"))
        if not self._last_probe_text:
            self.probe_summary.setText(tr("尚未探测。", "Not probed yet."))
        if self.tray is not None:
            self.tray.setToolTip(tr("Cell to Singularity 修改器", "Cell to Singularity Trainer"))
            self.tray_act_toggle.setText(tr("显示 / 隐藏", "Show / Hide"))
            self.tray_act_quit.setText(tr("退出", "Quit"))
        self.model.headerDataChanged.emit(Qt.Horizontal, 0, len(table_headers()) - 1)
        self.apply_scene(self.current_scene)
        for item in self.model.items:
            label = self.core.label_for(item, self.current_scene) if self.core else item_label(item.id)
            self.model.set_label(item.id, label)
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
        try:
            return 100 + ALL_ITEM_IDS.index(item_id)
        except ValueError:
            return 0

    def _item(self, item_id):
        return item_by_id(item_id)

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
        for item_id in ALL_ITEM_IDS:
            raw = self._settings.value(f"hotkey/{item_id}", "", type=str)
            spec = self._parse_hotkey_spec(raw)
            if spec:
                if not self._register_hotkey(item_id, spec[0], spec[1], persist=False):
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
        for item_id in list(self.hotkey_specs):
            self.clear_hotkey(item_id, announce=False)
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
            if target not in self.edits:
                return  # 当前活动未启用该货币行（例如 2 货币活动下的 event3/event4）
            if not self.connected or not self.core or not self.core.ready:
                self.add_status(tr("失败：尚未连接游戏。", "Failed: not connected to the game."), "err")
                return
            if not item_available(target, self.current_scene):
                self.add_status(tr("失败：{hint}。", "Failed: {hint}.", hint=row_hint(target)), "err")
                return
            self.run_action(target)

    @staticmethod
    def _retire_worker(worker):
        """等待 QThread 完全退出后再释放引用，避免 Qt5 的 qFatal。

        finished_signal 在 run() 末尾发出，此时线程可能尚未真正结束；
        若立即把 self.bulk_worker 置 None，Python GC 可能销毁仍在运行的
        QThread，Qt5Core 会直接 abort（0xc0000409 / BEX64）。
        """
        if worker is None:
            return
        try:
            if worker.isRunning():
                worker.wait(5000)
        except RuntimeError:
            pass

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
        if hasattr(self, "_auto_unlock_timer"):
            self._auto_unlock_timer.stop()
        if hasattr(self, "_auto_upgrade_timer"):
            self._auto_upgrade_timer.stop()
        self.auto_unlock = False
        self.auto_upgrade = False
        if self.bulk_worker is not None:
            if self.bulk_worker.isRunning():
                self.bulk_worker.stop()
            self._retire_worker(self.bulk_worker)
        if self._flux_running and self.flux_worker is not None:
            self.flux_worker.stop()
            self._retire_worker(self.flux_worker)
        self._flux_running = False
        self._bulk_active_op = None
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
        if hasattr(self, "header_emblem"):
            self.header_emblem.setPixmap(make_core_emblem(18, theme_palette(dark)))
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
        if on and not getattr(self, "compact", False):
            self._pre_compact_size = (self.width(), self.height())
        self.compact = on
        self.btn_compact.blockSignals(True)
        self.btn_compact.setChecked(on)
        self.btn_compact.blockSignals(False)
        self._apply_row_metrics()
        self.hint_label.setVisible(not on)
        if on:
            for page in (self.diag_page, self.advanced_page):
                idx = self.tabs.indexOf(page)
                if idx != -1:
                    self.tabs.removeTab(idx)
        else:
            if self.tabs.indexOf(self.advanced_page) == -1:
                self.tabs.insertTab(1, self.advanced_page, tr("高级", "Advanced"))
            if self.tabs.indexOf(self.diag_page) == -1:
                self.tabs.addTab(self.diag_page, tr("诊断", "Diagnostics"))
        if persist:
            self._settings.setValue("compact", on)
            self._activate_layouts()
            QTimer.singleShot(0, self._fit_window_height)

    @staticmethod
    def _available_screen_size():
        """当前主屏可用区域（逻辑像素），用于限制窗口不要超出屏幕。"""
        app = QApplication.instance()
        screen = app.primaryScreen() if app is not None else None
        if screen is None:
            return (1280, 720)
        geo = screen.availableGeometry()
        return (max(320, geo.width()), max(240, geo.height()))

    def _clamp_to_screen(self):
        sw, sh = self._available_screen_size()
        w = min(self.width(), sw - 16)
        h = min(self.height(), sh - 16)
        if w != self.width() or h != self.height():
            self.resize(w, h)

    def _center_on_screen(self):
        app = QApplication.instance()
        screen = app.primaryScreen() if app is not None else None
        if screen is None:
            return
        geo = screen.availableGeometry()
        x = geo.x() + max(0, (geo.width() - self.width()) // 2)
        y = geo.y() + max(0, (geo.height() - self.height()) // 2)
        self.move(x, y)

    def _desired_height(self):
        """按当前可见行数计算窗口高度：表高随行数变化，其余框架高度保持恒定。"""
        self._activate_layouts()
        rows = max(MIN_TABLE_ROWS, self.model.rowCount())
        table_h = HEADER_HEIGHT + rows * self._row_height() + 4
        main_lay = self.main_page.layout()
        mm = main_lay.contentsMargins()
        rm = self.root_layout.contentsMargins()
        header = self.findChild(QWidget, "headerBand")
        chrome = (
            self.statusBar().sizeHint().height()
            + rm.top() + rm.bottom() + self.root_layout.spacing() * 2
            + (header.sizeHint().height() if header else 48)
            + self.tabs.tabBar().sizeHint().height() + 2
            + mm.top() + mm.bottom() + main_lay.spacing() * 2
            + main_lay.itemAt(0).sizeHint().height()
            + main_lay.itemAt(2).sizeHint().height()
        )
        _, sh = self._available_screen_size()
        return min(max(320, chrome + table_h), sh - 16)

    def _fit_window_height(self):
        self._activate_layouts()
        sw, sh = self._available_screen_size()
        w = min(max(self.width(), self.minimumSizeHint().width()), sw - 16)
        self.resize(w, self._desired_height())

    def _fit_initial_height(self):
        if getattr(self, "_had_geometry", False):
            return
        self._activate_layouts()
        sw, sh = self._available_screen_size()
        need_w = self.minimumSizeHint().width()
        w = min(max(DEFAULT_SIZE[0], need_w), sw - 16)
        h = min(self._desired_height(), sh - 16)
        self.resize(w, h)
        self._center_on_screen()

    def _activate_layouts(self):
        for lay in (self.root_layout,
                    self.main_page.layout() if hasattr(self, "main_page") else None,
                    self.advanced_page.layout() if hasattr(self, "advanced_page") else None,
                    self.advanced_page.widget().layout()
                    if hasattr(self, "advanced_page") and self.advanced_page.widget() else None,
                    self.diag_page.layout() if hasattr(self, "diag_page") else None,
                    self.diag_page.widget().layout()
                    if hasattr(self, "diag_page") and self.diag_page.widget() else None):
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
        for item_id in ALL_ITEM_IDS:
            edit = self.edits.get(item_id)
            if edit is not None:
                s.setValue(f"input/{item_id}", edit.text())
        s.setValue("mode", self.mode)
        s.setValue("topmost", self.btn_topmost.isChecked())
        s.setValue("compact", self.compact)
        s.setValue("theme", self.theme_mode)
        idx = self.tabs.currentIndex()
        if idx < 0 or not self.tabs.isTabVisible(idx):
            idx = 0
        s.setValue("tab", idx)
        s.setValue("geometry", self.saveGeometry())
        s.setValue("ui_layout_version", LAYOUT_VERSION)
        s.sync()

    def _restore_settings(self):
        s = self._settings
        self._apply_theme(s.value("theme", "auto", type=str), persist=False)
        self.set_topmost(self._as_bool(s.value("topmost", False)), persist=False)
        self.set_compact(self._as_bool(s.value("compact", False)), persist=False)
        mode = s.value("mode", "add", type=str)
        self.set_mode(mode if mode in ("add", "set") else "add", persist=False)
        geo = s.value("geometry")
        layout_ver = s.value("ui_layout_version", 0, type=int)
        # 旧版本保存的窗口几何可能远大于屏幕（旧默认 963x898），升级后丢弃一次。
        self._had_geometry = bool(geo) and layout_ver == LAYOUT_VERSION
        if self._had_geometry:
            self.restoreGeometry(geo)
            self._clamp_to_screen()
        else:
            self._activate_layouts()
            sw, sh = self._available_screen_size()
            w = min(max(DEFAULT_SIZE[0], self.minimumSizeHint().width()), sw - 16)
            self.resize(w, min(self._desired_height(), sh - 16))
        for item_id in ALL_ITEM_IDS:
            raw = s.value(f"input/{item_id}", "", type=str)
            if raw and item_id in self.edits:
                self.edits[item_id].setText(raw)
                self.model.set_input(item_id, raw)
        tab = s.value("tab", 0, type=int)
        if 0 <= tab < self.tabs.count() and self.tabs.isTabVisible(tab):
            self.tabs.setCurrentIndex(tab)

    # ---------- UI ----------
    def _build_ui(self):
        root = QWidget()
        self.setCentralWidget(root)
        self.root_layout = QVBoxLayout(root)
        self.root_layout.setContentsMargins(10, 8, 10, 8)
        self.root_layout.setSpacing(6)

        # ---- Header band: identity + core connection module + utilities ----
        pal = theme_palette(self.dark_theme)
        header = QWidget()
        header.setObjectName("headerBand")
        hl = QHBoxLayout(header)
        hl.setContentsMargins(10, 6, 8, 6)
        hl.setSpacing(8)

        self.header_emblem = QLabel()
        self.header_emblem.setObjectName("headerEmblem")
        self.header_emblem.setFixedSize(24, 24)
        self.header_emblem.setPixmap(make_core_emblem(18, pal))
        hl.addWidget(self.header_emblem)

        brand = QVBoxLayout()
        brand.setSpacing(1)
        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        self.app_title = QLabel(tr("Cell to Singularity 修改器", "Cell to Singularity"))
        self.app_title.setObjectName("appTitle")
        title_row.addWidget(self.app_title)
        self.version_chip = QLabel(f"v{APP_VERSION}")
        self.version_chip.setObjectName("versionChip")
        title_row.addWidget(self.version_chip)
        title_row.addStretch(1)
        brand.addLayout(title_row)
        self.app_sub = QLabel(tr("进化核心控制台", "Evolution console"))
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
        self.connText = ElidedLabel(tr("未连接", "Not connected"))
        self.connText.setObjectName("connText")
        self.connText.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.connText.setMinimumWidth(60)
        self.scene_text = SceneChip("")
        self.scene_text.setObjectName("sceneText")
        self.scene_text.setVisible(False)
        self.scene_text.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.scene_text.setMinimumWidth(88)
        cl.addWidget(self.connDot)
        cl.addWidget(self.connText)
        cl.addWidget(self.scene_text)
        hl.addWidget(core_box, 1)

        self.btn_topmost = QPushButton(tr("置顶", "Top"))
        self.btn_topmost.setObjectName("headerBtn")
        self.btn_topmost.setCheckable(True)
        self.btn_topmost.setToolTip(tr("窗口置顶显示", "Keep window on top"))
        self.btn_topmost.toggled.connect(self._on_topmost_toggled)
        self.btn_compact = QPushButton(tr("紧凑", "Compact"))
        self.btn_compact.setObjectName("headerBtn")
        self.btn_compact.setCheckable(True)
        self.btn_compact.setToolTip(tr("紧凑模式：缩小行高并隐藏高级页与诊断页",
                                       "Compact mode: smaller rows, advanced & diagnostics hidden"))
        self.btn_compact.toggled.connect(self._on_compact_toggled)
        self.btn_theme = QPushButton(tr("浅色", "Light"))
        self.btn_theme.setObjectName("headerBtn")
        self.btn_theme.setCheckable(True)
        self.btn_theme.toggled.connect(self._on_theme_toggled)
        self.btn_lang = QPushButton(i18n.language_name())
        self.btn_lang.setObjectName("headerBtn")
        self.btn_lang.setToolTip(tr("当前语言：简体中文，点击切换为 English",
                                    "Current language: English, click to switch to 简体中文"))
        self.btn_lang.clicked.connect(self.toggle_language)
        self.btn_hide = QPushButton(tr("隐藏", "Hide"))
        self.btn_hide.setObjectName("headerBtn")
        self.btn_hide.setToolTip(tr("隐藏到系统托盘（Ctrl+Alt+H 可再次显示）",
                                    "Hide to tray (Ctrl+Alt+H to show again)"))
        self.btn_hide.clicked.connect(self.hide_panel)
        self.root_layout.addWidget(header)

        # ---- Tabs ----
        self.tabs = QTabWidget()
        self.main_page = QWidget()
        self.advanced_page = QScrollArea()
        self.advanced_page.setWidgetResizable(True)
        self.advanced_page.setFrameShape(QFrame.NoFrame)
        self.advanced_page.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.diag_page = QScrollArea()
        self.diag_page.setWidgetResizable(True)
        self.diag_page.setFrameShape(QFrame.NoFrame)
        self.diag_page.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.tabs.addTab(self.main_page, tr("修改器", "Trainer"))
        self.tabs.addTab(self.advanced_page, tr("高级", "Advanced"))
        self.tabs.addTab(self.diag_page, tr("诊断", "Diagnostics"))
        self.root_layout.addWidget(self.tabs, 1)

        # ---- Main page ----
        main_lay = QVBoxLayout(self.main_page)
        main_lay.setContentsMargins(8, 8, 8, 6)
        main_lay.setSpacing(6)

        mode_row = QHBoxLayout()
        mode_row.setSpacing(10)
        mode_group = QWidget()
        mode_group.setObjectName("modeGroup")
        mode_group.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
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
        self.hint_label = QLabel(tr("填数字 → 点「增加」；覆盖原值选「设为」",
                                    "Enter a number → click Add; Set overwrites"))
        self.hint_label.setObjectName("hintLabel")
        self.hint_label.setWordWrap(True)
        self.hint_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        mode_row.addWidget(self.hint_label)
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
        self.table.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.table.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        vh = self.table.verticalHeader()
        vh.setObjectName("vHeader")
        vh.setVisible(False)
        vh.setMinimumSectionSize(20)
        vh.setDefaultSectionSize(ROW_HEIGHT)
        vh.setSectionResizeMode(QHeaderView.Fixed)
        hh = self.table.horizontalHeader()
        hh.setFixedHeight(HEADER_HEIGHT)
        hh.setSectionResizeMode(COL_NAME, QHeaderView.Interactive)
        hh.setSectionResizeMode(COL_VALUE, QHeaderView.Stretch)
        hh.setSectionResizeMode(COL_INPUT, QHeaderView.Fixed)
        hh.setSectionResizeMode(COL_ACTION, QHeaderView.Fixed)
        hh.setSectionResizeMode(COL_HOTKEY, QHeaderView.Fixed)
        self.table.setColumnWidth(COL_NAME, 176)
        self.table.setColumnWidth(COL_INPUT, 96)
        self.table.setColumnWidth(COL_ACTION, 72)
        self.table.setColumnWidth(COL_HOTKEY, 108)
        self.table.setMinimumHeight(HEADER_HEIGHT + MIN_TABLE_ROWS * ROW_HEIGHT + 4)
        self.cell_wraps: dict[str, list] = {}
        self._populate_rows()
        main_lay.addWidget(self.table, 1)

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
        self.btn_backup_quick = QPushButton(tr("先备份", "Back Up First"))
        self.btn_backup_quick.setProperty("modeBtn", True)
        self.btn_backup_quick.setToolTip(tr("修改前备份存档，建议先点一下",
                                            "Back up your save before editing (recommended)"))
        self.btn_backup_quick.clicked.connect(lambda: self.save_game(True))
        bottom.addWidget(self.btn_backup_quick)
        self.btn_save_quick = QPushButton(tr("立即保存", "Save Now"))
        self.btn_save_quick.setToolTip(tr("让游戏马上保存当前进度",
                                          "Ask the game to save your progress now"))
        self.btn_save_quick.clicked.connect(lambda: self.save_game(False))
        bottom.addWidget(self.btn_save_quick)
        bottom.addStretch(1)
        main_lay.addLayout(bottom)

        # ---- Advanced page: one-click helpers (lightweight, no technical门槛) ----
        adv_inner = QWidget()
        adv_lay = QVBoxLayout(adv_inner)
        adv_lay.setContentsMargins(10, 10, 10, 8)
        adv_lay.setSpacing(12)
        self.adv_hint = QLabel(tr("开启后自动持续进行；买不起时待命，货币或卡片增加后会继续，再点一次按钮即可停止。",
                                  "Turn on to keep running; stands by when nothing is affordable and resumes as "
                                  "currency or cards grow. Click the button again to stop."))
        self.adv_hint.setObjectName("hintLabel")
        self.adv_hint.setWordWrap(True)
        adv_lay.addWidget(self.adv_hint)

        def _action_card(title, desc, button, on_click, extra=None, pill=None):
            card = QFrame()
            card.setObjectName("infoCard")
            row = QVBoxLayout(card)
            row.setContentsMargins(16, 14, 16, 14)
            row.setSpacing(10)
            t = QLabel(title)
            t.setObjectName("sectionTitle")
            d = QLabel(desc)
            d.setObjectName("cardDesc")
            d.setWordWrap(True)
            row.addWidget(t)
            row.addWidget(d)
            if extra is not None:
                row.addLayout(extra, 0)
            button.setProperty("bigAction", True)
            button.setMinimumWidth(160)
            button.setMaximumWidth(220)
            button.clicked.connect(on_click)
            row.addWidget(button, 0, Qt.AlignLeft)
            if pill is not None:
                row.addWidget(pill, 0, Qt.AlignLeft)
            adv_lay.addWidget(card)
            return t, d

        self.adv_unlock_pill = QLabel()
        self.adv_unlock_pill.setObjectName("autoPill")
        self.adv_unlock_pill.setProperty("state", "off")
        self.btn_bulk_unlock = QPushButton(tr("自动解锁", "Auto Unlock"))
        self.btn_bulk_unlock.setProperty("primary", True)
        self.adv_unlock_title, self.adv_unlock_desc = _action_card(
            tr("自动解锁研究", "Auto Unlock Research"), unlock_brief(),
            self.btn_bulk_unlock, self.bulk_unlock, pill=self.adv_unlock_pill)

        self.adv_upgrade_pill = QLabel()
        self.adv_upgrade_pill.setObjectName("autoPill")
        self.adv_upgrade_pill.setProperty("state", "off")
        self.btn_bulk_upgrade = QPushButton(tr("自动升级", "Auto Upgrade"))
        self.btn_bulk_upgrade.setProperty("primary", True)
        self.adv_upgrade_title, self.adv_upgrade_desc = _action_card(
            tr("自动升级卡片", "Auto Upgrade Cards"), upgrade_brief(),
            self.btn_bulk_upgrade, self.bulk_upgrade, pill=self.adv_upgrade_pill)

        flux_row = QHBoxLayout()
        flux_row.setSpacing(8)
        self.adv_flux_hours_label = QLabel(tr("模拟时长（小时）", "Simulated hours"))
        self.flux_hours = QDoubleSpinBox()
        self.flux_hours.setRange(0.1, 24.0)
        self.flux_hours.setSingleStep(0.5)
        self.flux_hours.setDecimals(1)
        self.flux_hours.setValue(1.0)
        self.flux_hours.setSuffix(" h")
        self.flux_hours.setFixedWidth(110)
        self.flux_hours.setToolTip(flux_desc())
        flux_row.addWidget(self.adv_flux_hours_label)
        flux_row.addWidget(self.flux_hours)
        flux_row.addStretch(1)

        self.btn_time_flux = QPushButton(tr("时光流动", "Time Flux"))
        self.btn_time_flux.setProperty("primary", True)
        self.adv_flux_title, self.adv_flux_desc = _action_card(
            tr("时光流动", "Time Flux"), flux_brief(),
            self.btn_time_flux, self.trigger_time_flux, extra=flux_row)
        adv_lay.addStretch(1)
        self.advanced_page.setWidget(adv_inner)

        # ---- Diagnostics page: save/backup, log, probe, FAQ, reset ----
        diag_inner = QWidget()
        diag_lay = QVBoxLayout(diag_inner)
        diag_lay.setContentsMargins(8, 8, 8, 6)
        diag_lay.setSpacing(6)

        # 1/2. 保存与备份 + 重置工具入口
        self.diag_save_label = QLabel(tr("保存与备份", "Save & Backup"))
        self.diag_save_label.setObjectName("sectionLabel")
        diag_lay.addWidget(self.diag_save_label)
        save_row = QHBoxLayout()
        save_row.setSpacing(8)
        self.btn_save = QPushButton(tr("立即保存", "Save Now"))
        self.btn_save.setToolTip(tr("请求游戏立即写入存档（WriteSaveFile）",
                                    "Ask the game to write the save file now (WriteSaveFile)"))
        self.btn_save.clicked.connect(lambda: self.save_game(False))
        self.btn_backup = QPushButton(tr("深度备份", "Deep Backup"))
        self.btn_backup.setProperty("modeBtn", True)
        self.btn_backup.setToolTip(tr("执行 SaveDeepBackup，修改前先备份",
                                      "Run SaveDeepBackup before making changes"))
        self.btn_backup.clicked.connect(lambda: self.save_game(True))
        save_row.addWidget(self.btn_save)
        save_row.addWidget(self.btn_backup)
        save_row.addStretch(1)
        diag_lay.addLayout(save_row)
        sep = QFrame()
        sep.setObjectName("sep")
        diag_lay.addWidget(sep)

        # 只读探针（诊断）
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
        pvh.setObjectName("vHeader")
        pvh.setVisible(False)
        pvh.setMinimumSectionSize(18)
        pvh.setDefaultSectionSize(24)
        pvh.setSectionResizeMode(QHeaderView.Fixed)
        ph = self.probe_table.horizontalHeader()
        ph.setFixedHeight(26)
        ph.setSectionResizeMode(0, QHeaderView.Fixed)
        ph.setSectionResizeMode(1, QHeaderView.Fixed)
        ph.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        ph.setSectionResizeMode(3, QHeaderView.Stretch)
        self.probe_table.setColumnWidth(0, 46)
        self.probe_table.setColumnWidth(1, 88)
        self.probe_table.setFixedHeight(26 + 8 * 24 + 8)
        self.probe_empty = QLabel(tr("点击「探测一次」查看 8 个 Cry 槽位（只读，不会写入内存）。",
                                     "Click \"Probe Now\" to inspect the 8 Cry slots (read-only)."))
        self.probe_empty.setObjectName("probeEmpty")
        self.probe_empty.setWordWrap(True)
        diag_lay.addWidget(self.probe_table)
        diag_lay.addWidget(self.probe_empty)
        self._sync_probe_empty()

        # 1. 操作日志
        self.log_label = QLabel(tr("操作日志", "Operation Log"))
        self.log_label.setObjectName("sectionLabel")
        diag_lay.addWidget(self.log_label)
        self.status = QPlainTextEdit()
        self.status.setReadOnly(True)
        self.status.setMaximumBlockCount(500)
        self.status.setFixedHeight(72)
        self.status.setFont(self._font(10))
        self.status.setPlaceholderText(tr("操作记录会显示在这里。", "Operation records appear here."))
        diag_lay.addWidget(self.status)

        # 3. 常见疑问说明（玩家语言，不暴露底层字段）
        self.diag_faq_label = QLabel(tr("常见疑问", "Common Questions"))
        self.diag_faq_label.setObjectName("sectionLabel")
        diag_lay.addWidget(self.diag_faq_label)
        self.faq_box = QPlainTextEdit()
        self.faq_box.setObjectName("faqBox")
        self.faq_box.setReadOnly(True)
        self.faq_box.setFixedHeight(84)
        self.faq_box.setFont(self._font(10))
        self.faq_box.setPlainText(faq_text())
        diag_lay.addWidget(self.faq_box)

        # 4. 重置工具
        reset_label = QLabel(tr("重置工具", "Reset Tools"))
        reset_label.setObjectName("sectionLabel")
        diag_lay.addWidget(reset_label)
        reset_row = QHBoxLayout()
        reset_row.setSpacing(8)
        self.btn_clear_hotkeys = QPushButton(tr("清除热键", "Clear Hotkeys"))
        self.btn_clear_hotkeys.setToolTip(tr("清除全部已设置的热键", "Clear all configured hotkeys"))
        self.btn_clear_hotkeys.clicked.connect(self.clear_all_hotkeys)
        self.btn_reset_inputs = QPushButton(tr("重置输入", "Reset Inputs"))
        self.btn_reset_inputs.setToolTip(tr("把所有输入框恢复为默认值", "Restore all input boxes to their defaults"))
        self.btn_reset_inputs.clicked.connect(self.reset_inputs)
        reset_row.addWidget(self.btn_clear_hotkeys)
        reset_row.addWidget(self.btn_reset_inputs)
        reset_row.addStretch(1)
        diag_lay.addLayout(reset_row)
        diag_lay.addStretch(0)
        self.diag_page.setWidget(diag_inner)

        # ---- Status bar ----
        self.status_label = StatusLabel(tr("就绪", "Ready"))
        self.status_label.setObjectName("statusLabel")
        self.status_label.setProperty("level", "info")
        self.status_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.status_label.setMinimumWidth(60)
        self.status_label.clicked.connect(self.show_log)
        sb = self.statusBar()
        sb.setSizeGripEnabled(False)
        sb.addWidget(self.status_label, 1)
        self.status_label.setToolTip(tr("点击查看完整操作日志", "Click to view the full action log"))
        # 工具按钮统一收纳到「工具」下拉菜单，状态栏只留状态文字与一个入口
        self.btn_tools = QToolButton(self)
        self.btn_tools.setObjectName("headerBtn")
        self.btn_tools.setPopupMode(QToolButton.InstantPopup)
        self.tools_menu = QMenu(self)
        self.btn_tools.setMenu(self.tools_menu)
        self._tool_buttons = (
            ("topmost", self.btn_topmost), ("compact", self.btn_compact),
            ("theme", self.btn_theme), ("lang", self.btn_lang),
            ("hide", self.btn_hide),
        )
        self._tool_actions = {}
        for key, b in self._tool_buttons:
            act = self.tools_menu.addAction(b.text())
            act.setCheckable(b.isCheckable())
            act.setChecked(b.isChecked())
            act.triggered.connect(lambda _checked=False, btn=b: btn.click())
            self._tool_actions[key] = act
        self.tools_menu.aboutToShow.connect(self._sync_tool_menu)
        self._sync_tool_menu()
        self.btn_log = QPushButton(tr("日志", "Log"))
        self.btn_log.setObjectName("headerBtn")
        self.btn_log.setToolTip(tr("查看完整操作日志", "View the full operation log"))
        self.btn_log.clicked.connect(self.show_log)
        sb.addPermanentWidget(self.btn_log)
        sb.addPermanentWidget(self.btn_tools)

        # ---- Keyboard Tab order ----
        self._rebuild_tab_order()

    def _sync_tool_menu(self):
        self.btn_tools.setText(tr("工具 ▾", "Tools ▾"))
        for key, b in self._tool_buttons:
            act = self._tool_actions[key]
            act.setText(b.text())
            if act.isCheckable():
                act.setChecked(b.isChecked())

    def _rebuild_tab_order(self):
        chain = [self.btn_connect, self.btn_backup_quick, self.btn_save_quick,
                 self.btn_add, self.btn_set]
        for item in self.model.items:
            chain += [self.edits[item.id], self.action_buttons[item.id], self.hotkey_buttons[item.id]]
        chain += [self.btn_bulk_unlock, self.btn_bulk_upgrade,
                  self.flux_hours, self.btn_time_flux,
                  self.btn_save, self.btn_backup,
                  self.btn_probe, self.btn_export,
                  self.btn_clear_hotkeys, self.btn_reset_inputs,
                  self.btn_topmost, self.btn_compact, self.btn_theme, self.btn_lang, self.btn_hide]
        for a, b in zip(chain, chain[1:]):
            self.setTabOrder(a, b)

    def _row_height(self):
        return COMPACT_ROW_HEIGHT if self.compact else ROW_HEIGHT

    def _apply_row_metrics(self):
        """按当前行数与紧凑状态同步行高、最小/最大表高。"""
        row_h = self._row_height()
        self.table.verticalHeader().setDefaultSectionSize(row_h)
        for r in range(self.model.rowCount()):
            self.table.setRowHeight(r, row_h)
        self.table.setMinimumHeight(HEADER_HEIGHT + min(MIN_TABLE_ROWS, self.model.rowCount()) * row_h + 4)
        self.table.setMaximumHeight(HEADER_HEIGHT + self.model.rowCount() * row_h + 4)

    def _populate_rows(self):
        """为 self.model.items 的每一行创建输入框 / 操作按钮 / 热键按钮。"""
        self.cell_wraps = {}
        self.edits = {}
        self.action_buttons = {}
        self.hotkey_buttons = {}
        row_h = self._row_height()
        for row, item in enumerate(self.model.items):
            self.table.setRowHeight(row, row_h)
            edit = AmountEdit(self.model.inputs.get(item.id, item.default))
            edit.setToolTip(tr("输入数值后按回车执行；右键可快捷填充",
                               "Enter a value and press Enter; right-click for quick fill"))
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
            self._update_hotkey_button(item.id)
        self._apply_row_metrics()

    def _clear_row_widgets(self):
        for row in range(self.model.rowCount()):
            for col in (COL_INPUT, COL_ACTION, COL_HOTKEY):
                self.table.setIndexWidget(self.model.index(row, col), None)

    def _rebuild_rows(self, items):
        """行集合变化（场景切换 / 活动货币数量变化）时重建表格行，保留已有输入 / 热键 / 标签。"""
        self._clear_row_widgets()
        self.model.set_items(items)
        self._populate_rows()
        self._refresh_row_labels()
        self.model.set_scene(self.current_scene)
        self._rebuild_tab_order()
        self._update_enabled_states()
        QTimer.singleShot(0, self._fit_window_height)

    def _ensure_rows(self, items):
        """若行集合与 items 不同则重建表格；返回是否重建。"""
        if [it.id for it in items] != [it.id for it in self.model.items]:
            self._rebuild_rows(items)
            return True
        return False

    def _display_items(self):
        """当前应显示的货币行：仅显示当前场景可用货币；未连接 / 未知场景显示全部。"""
        if self.core and self.core.ready:
            if self.current_scene not in ("unknown", "other"):
                return self.core.visible_items(self.current_scene)
            return self.core.active_items()
        return list(ITEMS)

    def _refresh_row_labels(self, update_hotkeys=True):
        """按当前活动配置刷新动态行名称；标签变化时返回 True。"""
        changed = False
        for item in self.model.items:
            label = self.core.label_for(item, self.current_scene) if self.core else item_label(item.id)
            if self.model.labels.get(item.id) != label:
                self.model.set_label(item.id, label)
                changed = True
            if update_hotkeys:
                self._update_hotkey_button(item.id)
        if changed and hasattr(self, "table"):
            self.model._emit_all()
        return changed

    def _sync_rows_with_core(self):
        """读取活动配置（带节流），按当前场景同步应显示的行；行集合变化时重建表格。"""
        if not self.core or not self.core.ready:
            return False
        try:
            self.core.refresh_event_config()
            items = self._display_items()
        except Exception:
            return False
        if self._ensure_rows(items):
            return True
        self._refresh_row_labels(update_hotkeys=False)
        return False

    def _sync_probe_empty(self):
        """未探测时折叠空表格，改为一行引导文案，避免占满诊断页。"""
        probed = self.probe_table.rowCount() > 0
        self.probe_table.setVisible(probed)
        self.probe_empty.setVisible(not probed)

    @staticmethod
    def _wrap_cell(widget):
        box = QWidget()
        lay = QHBoxLayout(box)
        lay.setContentsMargins(3, 0, 3, 0)
        lay.setSpacing(0)
        lay.addWidget(widget)
        return box

    def _sync_cell_wrap(self, item_id: str):
        """Match the widget-cell backdrop to the delegate-painted channel strip."""
        wraps = self.cell_wraps.get(item_id, ())
        row = next((i for i, it in enumerate(self.model.items) if it.id == item_id), 0)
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
        self.btn_save_quick.setEnabled(connected)
        self.btn_backup_quick.setEnabled(connected)
        self._sync_bulk_buttons(self._bulk_active_op)
        self.btn_probe.setEnabled(not self._bulk_busy() and connected)
        self.btn_export.setEnabled(bool(self._last_probe_text))
        self.btn_clear_hotkeys.setEnabled(bool(self.hotkey_specs))
        for item in self.model.items:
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
        self.scene_text.setVisible(bool(self.scene_text.text()))

    def apply_scene(self, kind):
        old = self.current_scene
        self.current_scene = kind
        self._refresh_scene_text()
        if self.core and self.core.ready:
            self._sync_rows_with_core()
        else:
            self._ensure_rows(list(ITEMS))
        self._refresh_row_labels()
        self.model.set_scene(kind)
        self._update_enabled_states()
        if kind != old and kind not in ("unknown", "other"):
            self.add_status(tr("场景切换：{scene}", "Scene changed: {scene}", scene=scene_name(kind)), "info")

    # ---------- 连接 ----------
    def _conn_text(self):
        if self._conn_state == "on":
            return tr("已连接", "Connected")
        if self._conn_state == "busy":
            return tr("连接中…", "Connecting…")
        return tr("未连接", "Not connected")

    def _update_conn_tooltip(self):
        if self._conn_state == "on" and self._conn_pid:
            self.connText.setToolTip(tr("游戏进程 PID：{pid}", "Game process PID: {pid}",
                                        pid=self._conn_pid))
        else:
            self.connText.setToolTip("")

    def _refresh_conn_text(self):
        self.connText.setText(self._conn_text())
        self._update_conn_tooltip()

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
        self._update_conn_tooltip()

    def connect_game(self):
        if self.worker is not None and self.worker.isRunning():
            return
        if self.auto_unlock:
            self._stop_auto_unlock(quiet=True)
        if self.auto_upgrade:
            self._stop_auto_upgrade(quiet=True)
        if self._bulk_busy() or self._flux_running:
            self.add_status(tr("请等待当前一键操作结束。", "Wait for the current bulk action to finish."), "info")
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
        self._ensure_rows(list(ITEMS))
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
            self._ensure_rows(list(ITEMS))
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
        if self._bulk_busy():
            return  # 后台一键操作独占桥接管道，避免命令交错串包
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
            else:
                self._sync_rows_with_core()
            self.model.set_values(self.core.row_values())
            self._last_monitor_error = None
        except Exception as e:
            msg = tr("读取失败：{err}", "Read failed: {err}", err=e)
            if msg != self._last_monitor_error:
                self._last_monitor_error = msg
                self.add_status(msg, "err")

    # ---------- 操作 ----------
    def run_action(self, item_id):
        if self._bulk_busy():
            self.add_status(tr("请等待当前一键操作结束。", "Wait for the current bulk action to finish."), "info")
            return
        if not self.core or not self.core.ready or not self.connected:
            self.add_status(tr("失败：尚未连接游戏。", "Failed: not connected to the game."), "err")
            return
        item = self._item(item_id)
        if not item or item_id not in self.edits:
            self.add_status(tr("失败：当前场景未启用该项目。",
                               "Failed: this item is not enabled in the current scene."), "err")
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
        if self._bulk_busy():
            self.add_status(tr("请等待当前一键操作结束。", "Wait for the current bulk action to finish."), "info")
            return
        if not self.core or not self.core.ready or not self.connected:
            self.add_status(tr("失败：尚未连接游戏。", "Failed: not connected to the game."), "err")
            return
        try:
            self.add_status(self.core.save_game(deep), "ok")
        except Exception as e:
            self.add_status(tr("失败：{err}", "Failed: {err}", err=e), "err")

    def _bulk_busy(self):
        return self._bulk_active_op is not None

    def _sync_bulk_buttons(self, active_op=None):
        """同步自动解锁 / 自动升级 / 时光流动三个高级页按钮的文案与可用状态。"""
        busy = self._bulk_busy()
        flux_running = self._flux_running
        op = active_op if active_op is not None else self._bulk_active_op
        connected = bool(self.core and self.core.ready and self.connected)
        btn = self.btn_bulk_unlock
        if busy and op == "unlock":
            btn.setText(tr("停止自动解锁", "Stop Auto Unlock") if self.auto_unlock
                        else tr("正在停止…", "Stopping…"))
            btn.setProperty("primary", False)
            btn.setProperty("modeBtn", True)
            btn.setEnabled(bool(self.auto_unlock))
        elif self.auto_unlock:
            btn.setText(tr("停止自动解锁", "Stop Auto Unlock"))
            btn.setProperty("primary", False)
            btn.setProperty("modeBtn", True)
            btn.setEnabled(connected)
        else:
            btn.setText(tr("自动解锁", "Auto Unlock"))
            btn.setProperty("modeBtn", False)
            btn.setProperty("primary", True)
            btn.setEnabled(connected and not busy and not flux_running and not self.auto_upgrade)
        self._repolish(btn)
        btn.setToolTip(unlock_desc())

        up = self.btn_bulk_upgrade
        if busy and op == "upgrade":
            up.setText(tr("停止自动升级", "Stop Auto Upgrade") if self.auto_upgrade
                       else tr("正在停止…", "Stopping…"))
            up.setProperty("primary", False)
            up.setProperty("modeBtn", True)
            up.setEnabled(bool(self.auto_upgrade))
        elif self.auto_upgrade:
            up.setText(tr("停止自动升级", "Stop Auto Upgrade"))
            up.setProperty("primary", False)
            up.setProperty("modeBtn", True)
            up.setEnabled(connected)
        else:
            up.setText(tr("自动升级", "Auto Upgrade"))
            up.setProperty("modeBtn", False)
            up.setProperty("primary", True)
            up.setEnabled(connected and not busy and not flux_running and not self.auto_unlock)
        self._repolish(up)
        up.setToolTip(upgrade_desc())

        fx = self.btn_time_flux
        fx.setText(tr("结算中…", "Settling…") if flux_running
                   else tr("时光流动", "Time Flux"))
        fx.setEnabled(connected and not busy and not flux_running
                      and not self.auto_unlock and not self.auto_upgrade)
        self._repolish(fx)
        fx.setToolTip(flux_desc())
        self.flux_hours.setEnabled(fx.isEnabled())
        self._sync_auto_pills()

    def _sync_auto_pills(self, op=None):
        """高级页卡片状态胶囊：运行中 / 待命原因 / 已停止，给出即时可见反馈。"""
        pills = getattr(self, "adv_unlock_pill", None)
        if pills is None:
            return
        for key, flag, reason in (("unlock", self.auto_unlock, self._auto_last_reason),
                                  ("upgrade", self.auto_upgrade, self._auto_last_upgrade_reason)):
            pill = self.adv_unlock_pill if key == "unlock" else self.adv_upgrade_pill
            total = self._auto_counts.get(key, 0)
            if flag and self._bulk_active_op == key:
                n = total + (self._auto_live_count.get(key, 0) if op == key else 0)
                text = tr("运行中 · 已处理 {n}", "Running · {n} processed", n=n)
                state = "running"
            elif flag:
                text = auto_standby_text(reason or "", key)
                if total:
                    text += tr(" · 累计 {n}", " · {n} total", n=total)
                state = "standby"
            elif total:
                text = tr("已停止 · 累计处理 {n}", "Stopped · {n} processed", n=total)
                state = "off"
            else:
                text = tr("未开启", "Off")
                state = "off"
            pill.setText(text)
            pill.setProperty("state", state)
            self._repolish(pill)

    def _start_bulk(self, op, candidates=None, auto=False):
        # 再次点击运行中的同一按钮即停止
        if self._bulk_busy():
            if (not auto and self.bulk_worker is not None
                    and self.bulk_worker.op == op):
                self.bulk_worker.stop()
                self.add_status(tr("正在停止…", "Stopping…"), "info")
            else:
                self.add_status(tr("请等待当前一键操作结束。", "Wait for the current bulk action to finish."), "info")
            return
        if not self.core or not self.core.ready or not self.connected:
            self.add_status(tr("失败：尚未连接游戏。", "Failed: not connected to the game."), "err")
            if auto:
                if op == "unlock":
                    self.auto_unlock = False
                else:
                    self.auto_upgrade = False
                self._sync_bulk_buttons()
            return
        self._auto_run = bool(auto and op in ("unlock", "upgrade"))
        self.bulk_worker = BulkWorker(self.core, op, candidate_ids=candidates, limit=1000)
        self.bulk_worker.progress_signal.connect(self._on_bulk_progress)
        self.bulk_worker.finished_signal.connect(self._on_bulk_finished)
        self._bulk_active_op = op
        self._sync_bulk_buttons(op)
        if not auto:
            self.add_status(tr("正在解锁研究…（再次点击可停止）",
                               "Unlocking research… (click again to stop)")
                           if op == "unlock" else
                           tr("正在升级卡片…（再次点击可停止）",
                              "Upgrading cards… (click again to stop)"), "info")
        self.bulk_worker.start()

    def _on_bulk_progress(self, op, count):
        if count % 5 == 1 or count == 1:
            if op == "unlock":
                text = (tr("已自动解锁 {count} 个研究节点…", "Auto-unlocked {count} research node(s)…", count=count)
                        if self._auto_run else
                        tr("已解锁 {count} 个研究节点…", "Unlocked {count} research node(s)…", count=count))
            else:
                text = (tr("已自动升级 {count} 张卡片…", "Auto-upgraded {count} card(s)…", count=count)
                        if self._auto_run else
                        tr("已升级 {count} 张卡片…", "Upgraded {count} card(s)…", count=count))
            self.status_label.setText(text)
            self.status_label.setProperty("level", "info")
            self._repolish(self.status_label)
        if self._auto_run and op in ("unlock", "upgrade"):
            self._auto_live_count[op] = count
            self._sync_auto_pills(op)

    def _auto_idle_status(self, reason, op="unlock", detail=""):
        """自动解锁 / 自动升级待命提示：同一原因只记一次日志，避免每 2 秒刷屏。"""
        if op == "upgrade":
            if reason == self._auto_last_upgrade_reason:
                return
            self._auto_last_upgrade_reason = reason
            self._sync_auto_pills()
            if reason == "wrong_scene":
                text = tr("自动升级待命中：仅卡片玩法（中生代山谷 / 超越）可用，切回后自动继续。",
                          "Auto Upgrade standing by: only available in card scenes (Mesozoic Valley / Beyond); "
                          "it resumes when you return.")
            elif reason == "cannot_afford":
                text = tr("自动升级待命中：货币不足，获得货币后自动继续。",
                          "Auto Upgrade standing by: not enough currency; it resumes when currency grows.")
            else:
                text = tr("自动升级待命中：当前没有可升级卡片，集齐卡片或获得货币后自动继续。",
                          "Auto Upgrade standing by: nothing to upgrade right now; "
                          "it resumes when cards are collected or currency grows.")
            if detail:
                text += tr("（已跳过异常卡片：{detail}）", " (skipped problematic card(s): {detail})",
                           detail=detail)
            self.add_status(text, "info")
            return
        if reason == self._auto_last_reason:
            return
        self._auto_last_reason = reason
        self._sync_auto_pills()
        if reason == "cannot_afford":
            text = tr("自动解锁待命中：货币不足，获得货币后自动继续。",
                      "Auto Unlock standing by: not enough currency; it resumes when currency grows.")
        elif reason == "no_display":
            text = tr("自动解锁待命中：未找到研究面板显示列表，请先打开研究面板。",
                      "Auto Unlock standing by: research panel list not found; open the research panel.")
        elif reason == "wrong_scene":
            text = tr("自动解锁待命中：仅主模拟研究面板可用，切回后自动继续。",
                      "Auto Unlock standing by: only available in the Main Simulation; it resumes when you return.")
        else:
            text = tr("自动解锁待命中：当前没有可购买节点，解锁新节点或获得货币后自动继续。",
                      "Auto Unlock standing by: nothing to buy right now; it resumes when new nodes or currency appear.")
        self.add_status(text, "info")

    def _finish_auto_run(self, op, res, err):
        """自动解锁 / 自动升级运行结束后的统一收尾与待命调度。"""
        active = self.auto_unlock if op == "unlock" else self.auto_upgrade
        timer = self._auto_unlock_timer if op == "unlock" else self._auto_upgrade_timer
        label = tr("自动解锁", "Auto Unlock") if op == "unlock" else tr("自动升级", "Auto Upgrade")
        unit = (tr("{count} 个研究节点", "{count} research node(s)", count=res["count"])
                if op == "unlock" else
                tr("{count} 张卡片", "{count} card(s)", count=res["count"]))
        if not active:
            if err:
                self.add_status(tr("{label}已停止：{err}", "{label} stopped: {err}",
                                   label=label, err=err), "err")
            elif res and res.get("count"):
                self.add_status(
                    tr("已停止{label}（本轮已处理 {unit}）。",
                       "{label} stopped ({unit} processed this run).",
                       label=label, unit=unit), "ok")
            else:
                self.add_status(tr("已关闭{label}。", "{label} turned off.", label=label), "info")
            self._sync_bulk_buttons()
            self.refresh_monitor(force=True)
            return
        if err:
            if op == "unlock":
                self.auto_unlock = False
            else:
                self.auto_upgrade = False
            self._sync_bulk_buttons()
            self.add_status(tr("{label}失败：{err}", "{label} failed: {err}",
                               label=label, err=err), "err")
            self.refresh_monitor(force=True)
            return
        res = res or {}
        count = int(res.get("count") or 0)
        if count:
            self._auto_counts[op] = self._auto_counts.get(op, 0) + count
        self._auto_live_count[op] = 0
        reason = res.get("reason", "")
        detail = str(res.get("error") or "")
        if not detail and res.get("skipped"):
            detail = "; ".join(str(x) for x in res["skipped"][:3])
            if len(res["skipped"]) > 3:
                detail += f" (+{len(res['skipped']) - 3})"
        if count:
            if op == "unlock":
                self._auto_last_reason = None
            else:
                self._auto_last_upgrade_reason = None
            self.add_status(
                tr("已{verb} {unit}（{why}）。", "Auto-{verb} {unit} ({why}).",
                   verb=tr("自动解锁", "unlocked") if op == "unlock" else tr("自动升级", "upgraded"),
                   unit=unit, why=bulk_reason_text(reason)), "ok")
        elif (op == "unlock" and reason in ("cannot_afford", "done", "no_display", "wrong_scene")) or \
                (op == "upgrade" and reason in ("cannot_afford", "no_ready", "done", "wrong_scene")):
            self._auto_idle_status(
                reason, op,
                detail=detail if op == "upgrade" and reason == "no_ready" else "")
        else:
            why = bulk_reason_text(reason)
            if detail:
                why = f"{why}: {detail}"
            self.add_status(tr("{label}：{why}。", "{label}: {why}.",
                               label=label, why=why), "info")
        self._sync_bulk_buttons()
        self.refresh_monitor(force=True)
        if (self.auto_unlock if op == "unlock" else self.auto_upgrade):
            timer.start((1200 if count else 2000) if op == "unlock"
                        else (450 if count else 1000))

    def _on_bulk_finished(self, op, res, err):
        was_auto = bool(self._auto_run and op in ("unlock", "upgrade"))
        self._auto_run = False
        self._bulk_active_op = None
        worker = self.bulk_worker
        self._retire_worker(worker)
        self.bulk_worker = None
        if was_auto:
            self._finish_auto_run(op, res, err)
            return
        self._sync_bulk_buttons()
        if err:
            self.add_status(tr("失败：{err}", "Failed: {err}", err=err), "err")
        elif res is not None:
            why = res.get("error") or bulk_reason_text(res.get("reason", ""))
            if res.get("count"):
                self.add_status(
                    tr("已解锁 {count} 个研究节点（{why}）。",
                       "Unlocked {count} research node(s) ({why}).",
                       count=res["count"], why=why)
                    if op == "unlock" else
                    tr("已升级 {count} 张卡片（{why}）。",
                       "Upgraded {count} card(s) ({why}).",
                       count=res["count"], why=why), "ok")
            else:
                self.add_status(
                    tr("没有可解锁节点：{why}。", "Nothing to unlock: {why}.", why=why)
                    if op == "unlock" else
                    tr("没有可升级卡片：{why}。", "No cards ready to upgrade: {why}.", why=why), "info")
        self.refresh_monitor(force=True)

    def _start_auto_unlock(self):
        if not self.core or not self.core.ready or not self.connected:
            self.auto_unlock = False
            self._sync_bulk_buttons()
            self.add_status(tr("失败：尚未连接游戏。", "Failed: not connected to the game."), "err")
            return
        self.auto_unlock = True
        self._auto_last_reason = None
        self._auto_counts["unlock"] = 0
        self._auto_live_count["unlock"] = 0
        self.add_status(tr("已开启自动解锁：将自动购买买得起的节点，新节点解锁或货币增加后继续（再次点击可停止）。",
                           "Auto Unlock is on: affordable nodes are bought automatically and it keeps going "
                           "as new nodes unlock or currency grows (click again to stop)."), "ok")
        self._sync_bulk_buttons()
        self._auto_unlock_tick()

    def _stop_auto_unlock(self, quiet=False):
        was = self.auto_unlock
        self.auto_unlock = False
        if hasattr(self, "_auto_unlock_timer"):
            self._auto_unlock_timer.stop()
        if (self._bulk_busy() and self.bulk_worker is not None
                and self.bulk_worker.op == "unlock" and self._auto_run):
            self.bulk_worker.stop()
            if not quiet:
                self.add_status(tr("正在停止自动解锁…", "Stopping Auto Unlock…"), "info")
        elif was and not quiet:
            self.add_status(tr("已关闭自动解锁。", "Auto Unlock turned off."), "info")
        self._sync_bulk_buttons()

    def _auto_unlock_tick(self):
        if not self.auto_unlock:
            return
        if not self.core or not self.core.ready or not self.connected:
            self._stop_auto_unlock(quiet=True)
            return
        if self._bulk_busy():
            return
        if self.current_scene not in ("main", "unknown"):
            self._auto_idle_status("wrong_scene", "unlock")
            self._auto_unlock_timer.start(2000)
            return
        cnt = None
        try:
            cnt = self.core.research_unlockable_count()
        except Exception:
            cnt = None
        if cnt == 0:
            self._auto_idle_status("idle", "unlock")
            self._auto_unlock_timer.start(2000)
            return
        self._start_bulk("unlock", auto=True)

    def bulk_unlock(self):
        """自动解锁开关：开启后持续自动购买买得起的节点，再次点击关闭。"""
        if self._bulk_busy():
            if (self.bulk_worker is not None and self.bulk_worker.op == "unlock"
                    and self._auto_run):
                self._stop_auto_unlock()
            else:
                self.add_status(tr("请等待当前一键操作结束。", "Wait for the current bulk action to finish."), "info")
            return
        if self.auto_unlock:
            self._stop_auto_unlock()
            return
        self._start_auto_unlock()

    def _start_auto_upgrade(self):
        if not self.core or not self.core.ready or not self.connected:
            self.auto_upgrade = False
            self._sync_bulk_buttons()
            self.add_status(tr("失败：尚未连接游戏。", "Failed: not connected to the game."), "err")
            return
        self.auto_upgrade = True
        self._auto_last_upgrade_reason = None
        self._auto_counts["upgrade"] = 0
        self._auto_live_count["upgrade"] = 0
        self.add_status(tr("已开启自动升级：在中生代山谷 / 超越中自动升级已集齐且买得起的卡片，"
                           "进度或货币增加后继续（再次点击可停止）。",
                           "Auto Upgrade is on: keeps upgrading ready and affordable cards "
                           "in Mesozoic Valley / Beyond as progress or currency grows "
                           "(click again to stop)."), "ok")
        self._sync_bulk_buttons()
        self._auto_upgrade_tick()

    def _stop_auto_upgrade(self, quiet=False):
        was = self.auto_upgrade
        self.auto_upgrade = False
        if hasattr(self, "_auto_upgrade_timer"):
            self._auto_upgrade_timer.stop()
        if (self._bulk_busy() and self.bulk_worker is not None
                and self.bulk_worker.op == "upgrade" and self._auto_run):
            self.bulk_worker.stop()
            if not quiet:
                self.add_status(tr("正在停止自动升级…", "Stopping Auto Upgrade…"), "info")
        elif was and not quiet:
            self.add_status(tr("已关闭自动升级。", "Auto Upgrade turned off."), "info")
        self._sync_bulk_buttons()

    def _auto_upgrade_tick(self):
        if not self.auto_upgrade:
            return
        if not self.core or not self.core.ready or not self.connected:
            self._stop_auto_upgrade(quiet=True)
            return
        if self._bulk_busy():
            return
        if self.current_scene not in ("dino", "beyond"):
            self._auto_idle_status("wrong_scene", "upgrade")
            self._auto_upgrade_timer.start(1000)
            return
        cnt = None
        try:
            cnt = self.core.card_upgradeable_count()
        except Exception:
            cnt = None
        if cnt == 0:
            self._auto_idle_status("idle", "upgrade")
            self._auto_upgrade_timer.start(1000)
            return
        self._start_bulk("upgrade", auto=True)

    def bulk_upgrade(self):
        """自动升级开关：只自动化点升级，不改收集进度、不模拟抽卡。"""
        if self.auto_unlock:
            self.add_status(tr("请先关闭自动解锁。", "Turn off Auto Unlock first."), "info")
            return
        if self._bulk_busy():
            if (self.bulk_worker is not None and self.bulk_worker.op == "upgrade"
                    and self._auto_run):
                self._stop_auto_upgrade()
            else:
                self.add_status(tr("请等待当前一键操作结束。", "Wait for the current bulk action to finish."), "info")
            return
        if self.auto_upgrade:
            self._stop_auto_upgrade()
            return
        self._start_auto_upgrade()

    def trigger_time_flux(self):
        """一键触发游戏内时光流动（免达尔文元素花费、免冷却，走原生产出链路）。"""
        if self._flux_running:
            self.add_status(tr("时光流动结算中，请稍候。", "Time Flux is settling; please wait."), "info")
            return
        if not self.core or not self.core.ready or not self.connected:
            self.add_status(tr("失败：尚未连接游戏。", "Failed: not connected to the game."), "err")
            return
        if self.auto_unlock or self.auto_upgrade or self._bulk_busy():
            self.add_status(tr("请先关闭或等待当前自动操作。",
                               "Turn off or wait for the current auto action first."), "info")
            return
        hours = float(self.flux_hours.value())
        self.flux_worker = TimeFluxWorker(self.core, hours=hours)
        self.flux_worker.finished_signal.connect(self._on_time_flux_finished)
        self._flux_running = True
        self._sync_bulk_buttons()
        self.add_status(tr("正在触发时光流动（{hours:g} 小时）…",
                           "Triggering Time Flux ({hours:g}h)…", hours=hours), "info")
        self.flux_worker.start()

    def _on_time_flux_finished(self, res, err):
        worker = self.flux_worker
        self._retire_worker(worker)
        self.flux_worker = None
        self._flux_running = False
        self._sync_bulk_buttons()
        if err:
            self.add_status(tr("时光流动失败：{err}", "Time Flux failed: {err}", err=err), "err")
        elif res is not None and res.get("ok"):
            hours = float(res.get("hours") or 1.0)
            note = (tr("；当前版本不支持自定义时长，已按 1 小时结算",
                       "; custom duration unavailable, settled 1 hour")
                    if res.get("hours_unsupported") else "")
            self.add_status(
                tr("时光流动已结算 {hours:g} 小时产出{note}（在游戏里点「确定」关闭收获窗口后可再次触发）。",
                   "Time Flux settled {hours:g}h of payout{note} (click OK in-game to close the reward popup before triggering again).",
                   hours=hours, note=note),
                "ok")
        else:
            why = flux_reason_text((res or {}).get("reason", ""))
            detail = (res or {}).get("error")
            if detail:
                why = f"{why}: {detail}"
            self.add_status(tr("未能触发时光流动：{why}", "Could not trigger Time Flux: {why}", why=why),
                            "err" if (res or {}).get("reason") == "error" else "info")
        self.refresh_monitor(force=True)

    def reset_inputs(self):
        """把所有输入框恢复为默认值（不影响游戏或热键）。"""
        for item in self.model.items:
            edit = self.edits.get(item.id)
            if edit is not None:
                edit.setText(item.default)
                self._settings.remove(f"input/{item.id}")
        self.add_status(tr("已重置全部输入值为默认值。", "All inputs reset to defaults."), "ok")

    def probe_once(self):
        if self._bulk_busy():
            self.add_status(tr("请等待当前一键操作结束。", "Wait for the current bulk action to finish."), "info")
            return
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
        self._sync_probe_empty()
        for r, row in enumerate(slots):
            self.probe_table.setRowHeight(r, 24)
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
