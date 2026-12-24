"""由 Windows 模糊視窗後面的畫面（ADR 0013）。

- `enable`：小工具和懸停卡折射做不到時的備援。用的是沒有文件的 SetWindowCompositionAttribute，
  因為公開的壓克力在無邊框視窗上只會變純灰
- `enable_titled`：有標題列的視窗（儀表板），用公開的壓克力
"""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes

THEME_KEY = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
WCA_ACCENT_POLICY = 19
ACCENT_DISABLED = 0
ACCENT_ACRYLIC = 4
DWMWA_DARK_MODE = 20
DWMWA_CORNER_PREFERENCE = 33
DWMWA_BORDER_COLOR = 34
DWMWA_BACKDROP_TYPE = 38
BACKDROP_ACRYLIC = 3
CORNER_DEFAULT = 0
CORNER_ROUND = 2
BORDER_DEFAULT = -1
BORDER_NONE = -2
TINT = 0x01000000
"""0xAABBGGRR；色調由 Qt 畫，但 alpha 是 0 時模糊會失效，所以給 1。"""


class _AccentPolicy(ctypes.Structure):
    _fields_ = [
        ("state", ctypes.c_int),
        ("flags", ctypes.c_int),
        ("color", ctypes.c_uint),
        ("animation", ctypes.c_int),
    ]


class _CompositionData(ctypes.Structure):
    _fields_ = [("attr", ctypes.c_int), ("data", ctypes.c_void_p), ("size", ctypes.c_size_t)]


def transparency_enabled() -> bool:
    """Windows 設定 → 個人化 → 色彩 → 透明效果；讀不到就當作開啟（Windows 的預設）。"""
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, THEME_KEY) as key:
            return bool(winreg.QueryValueEx(key, "EnableTransparency")[0])
    except OSError:
        return True


def _set_dwm(hwnd: int, attribute: int, value: int) -> bool:
    v = ctypes.c_int(value)
    dwmapi = ctypes.WinDLL("dwmapi")
    return (
        dwmapi.DwmSetWindowAttribute(
            wintypes.HWND(hwnd), attribute, ctypes.byref(v), ctypes.sizeof(v)
        )
        == 0
    )


def _set_accent(hwnd: int, state: int) -> bool:
    policy = _AccentPolicy(state, 0, TINT, 0)
    data = _CompositionData(WCA_ACCENT_POLICY, ctypes.addressof(policy), ctypes.sizeof(policy))
    user32 = ctypes.WinDLL("user32")
    return bool(user32.SetWindowCompositionAttribute(wintypes.HWND(hwnd), ctypes.byref(data)))


def enable(hwnd: int) -> bool:
    """回傳 False 時請用一般背景。圓角由 Windows 裁，裁不了（Windows 10）模糊會露出方角。"""
    if sys.platform != "win32" or not transparency_enabled():
        return False
    try:
        if _set_dwm(hwnd, DWMWA_CORNER_PREFERENCE, CORNER_ROUND) and _set_accent(
            hwnd, ACCENT_ACRYLIC
        ):
            _set_dwm(hwnd, DWMWA_BORDER_COLOR, BORDER_NONE)  # 邊框由 Qt 畫
            return True
    except (OSError, AttributeError):  # 沒有文件的函式，以後可能消失
        pass
    disable(hwnd)
    return False


def enable_titled(hwnd: int) -> bool:
    """有標題列的視窗整個變成深色壓克力；視窗要是透明的（WA_TranslucentBackground）。

    回傳 False（Windows 11 22H2 以前、透明效果關閉）時請用一般背景。
    視窗沒在使用時 Windows 會自動改成深灰色。
    """
    if sys.platform != "win32" or not transparency_enabled():
        return False
    try:
        if not _set_dwm(hwnd, DWMWA_BACKDROP_TYPE, BACKDROP_ACRYLIC):
            return False
        _set_dwm(hwnd, DWMWA_DARK_MODE, 1)
        margins = (ctypes.c_int * 4)(-1, -1, -1, -1)  # 不延伸的話只有標題列是壓克力，其他全黑
        dwmapi = ctypes.WinDLL("dwmapi")
        return dwmapi.DwmExtendFrameIntoClientArea(wintypes.HWND(hwnd), margins) == 0
    except (OSError, AttributeError):
        return False


def disable(hwnd: int) -> None:
    if sys.platform != "win32":
        return
    try:
        _set_accent(hwnd, ACCENT_DISABLED)
        _set_dwm(hwnd, DWMWA_CORNER_PREFERENCE, CORNER_DEFAULT)
        _set_dwm(hwnd, DWMWA_BORDER_COLOR, BORDER_DEFAULT)
    except (OSError, AttributeError):
        pass
