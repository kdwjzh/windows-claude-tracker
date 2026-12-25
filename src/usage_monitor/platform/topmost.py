"""視窗的 Win32 細節：小工具不搶焦點、維持在最上層；儀表板換視窗時先隱形。"""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes

GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TOPMOST = 0x00000008
WS_EX_TRANSPARENT = 0x00000020
GW_HWNDPREV = 3
HWND_TOPMOST = -1
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_NOOWNERZORDER = 0x0200
DWMWA_CLOAK = 13
DWMWA_CLOAKED = 14
TASKBARS = frozenset({"Shell_TrayWnd", "Shell_SecondaryTrayWnd"})
"""點一下就會蓋過小工具，小工具要能回到它上面。"""
MAX_WINDOWS = 1000
"""往上找的時候視窗順序可能正在變，避免繞不出來。"""


def _user32() -> ctypes.WinDLL:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
    user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
    user32.GetWindow.restype = ctypes.c_void_p
    user32.GetWindow.argtypes = [ctypes.c_void_p, wintypes.UINT]
    user32.IsWindowVisible.argtypes = [ctypes.c_void_p]
    user32.GetWindowRect.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.RECT)]
    user32.GetClassNameW.argtypes = [ctypes.c_void_p, wintypes.LPWSTR, ctypes.c_int]
    user32.SetWindowPos.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p, *[ctypes.c_int] * 4, wintypes.UINT,
    ]  # fmt: skip
    return user32


def make_noactivate(hwnd: int) -> None:
    """點擊小工具不會讓正在打字的視窗失去焦點，也不出現在 Alt+Tab。"""
    if sys.platform != "win32":
        return
    user32 = _user32()
    style = user32.GetWindowLongPtrW(ctypes.c_void_p(hwnd), GWL_EXSTYLE)
    user32.SetWindowLongPtrW(
        ctypes.c_void_p(hwnd), GWL_EXSTYLE, style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
    )


def set_cloaked(hwnd: int, cloaked: bool) -> None:
    """隱形：視窗照常顯示和繪製，只是螢幕上看不到。做不到就維持看得到。"""
    if sys.platform != "win32":
        return
    value = ctypes.c_int(cloaked)
    ctypes.WinDLL("dwmapi").DwmSetWindowAttribute(
        ctypes.c_void_p(hwnd), DWMWA_CLOAK, ctypes.byref(value), ctypes.sizeof(value)
    )


def _popup_above(user32: ctypes.WinDLL, hwnd: int) -> int | None:
    """蓋在上面、跟 hwnd 重疊的置頂視窗（別的程式或系統的選單）裡最下面的那個。"""
    mine, rect, common = wintypes.RECT(), wintypes.RECT(), wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(mine)):
        return None
    dwmapi = ctypes.WinDLL("dwmapi")
    above = user32.GetWindow(hwnd, GW_HWNDPREV)
    for _ in range(MAX_WINDOWS):
        if not above:
            break
        style = user32.GetWindowLongPtrW(above, GWL_EXSTYLE)
        if (
            user32.IsWindowVisible(above)
            and style & WS_EX_TOPMOST
            and not style & WS_EX_TRANSPARENT  # 陰影、滑鼠點得穿的覆蓋層
            and user32.GetWindowRect(above, ctypes.byref(rect))
            and user32.IntersectRect(ctypes.byref(common), ctypes.byref(mine), ctypes.byref(rect))
        ):
            cloaked = ctypes.c_int()
            dwmapi.DwmGetWindowAttribute(
                ctypes.c_void_p(above), DWMWA_CLOAKED, ctypes.byref(cloaked), 4
            )
            name = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(above, name, 256)
            if not cloaked.value and name.value not in TASKBARS:
                return above
        above = user32.GetWindow(above, GW_HWNDPREV)
    return None


def reassert_topmost(hwnd: int) -> None:
    """點擊工作列會蓋過其他置頂視窗，定期重新設回最上層（不移動、不改大小、不啟用）。

    有選單蓋在上面時，只抬到它的正下方，才不會把選單蓋住（2026-12-25 bug）。
    """
    if sys.platform != "win32":
        return
    user32 = _user32()
    user32.SetWindowPos(
        hwnd,
        _popup_above(user32, hwnd) or HWND_TOPMOST,
        0,
        0,
        0,
        0,
        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOOWNERZORDER,
    )
