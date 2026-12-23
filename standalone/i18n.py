"""界面多语言支持（简体中文 / English）。

用法：``tr("中文", "English")`` 按当前语言返回文案；带占位符时传关键字参数：
``tr("已连接（PID {pid}）。", "Connected (PID {pid}).", pid=123)``。
"""
from __future__ import annotations

import ctypes
import sys

SUPPORTED = ("zh", "en")
LANGUAGE_NAMES = {"zh": "简体中文", "en": "English"}

_current = "zh"


def detect_system_language() -> str:
    """按系统界面语言选择默认语言：中文系统用 zh，其余用 en。"""
    try:
        if sys.platform == "win32":
            lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            if (lang_id & 0x3FF) == 0x04:  # LANG_CHINESE
                return "zh"
            return "en"
    except Exception:
        pass
    return "zh"


def normalize_language(lang: str | None) -> str | None:
    if lang in SUPPORTED:
        return lang
    return None


def set_language(lang: str) -> str:
    global _current
    _current = lang if lang in SUPPORTED else "zh"
    return _current


def get_language() -> str:
    return _current


def language_name(lang: str | None = None) -> str:
    """返回语言的自称（用于按钮显示当前语言）。"""
    return LANGUAGE_NAMES.get(lang or _current, LANGUAGE_NAMES["zh"])


def tr(zh: str, en: str, **kw) -> str:
    """按当前语言返回文案；kw 用于填充 ``{name}`` 占位符。"""
    s = zh if _current == "zh" else en
    return s.format(**kw) if kw else s
