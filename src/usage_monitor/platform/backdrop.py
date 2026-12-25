"""抓小工具後面的畫面（玻璃效果用，ADR 0013）。

用 Windows 放大鏡 API：只有這次抓取會略過小工具自己，使用者截圖時照樣拍得到。
畫面只留在記憶體裡，不寫檔、不進 log。

`MagSetImageScalingCallback` 早就標示為不建議使用，以後可能失效；失敗時丟 OSError，
由呼叫端退回一般的背景。
"""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes
from dataclasses import dataclass
from typing import Any

WS_POPUP = 0x80000000
WS_CHILD_VISIBLE = 0x50000000
HOST_EX_STYLE = 0x08080080  # NOACTIVATE | LAYERED | TOOLWINDOW
LWA_ALPHA = 0x2
SWP_FLAGS = 0x16  # NOMOVE | NOZORDER | NOACTIVATE
MW_FILTERMODE_EXCLUDE = 0
PM_REMOVE = 1


@dataclass(frozen=True)
class Frame:
    """由上到下、每像素 4 bytes（BGRX）的畫面。"""

    data: bytes
    width: int
    height: int
    stride: int


class _MagImageHeader(ctypes.Structure):
    _fields_ = [
        ("width", ctypes.c_uint),
        ("height", ctypes.c_uint),
        ("format", ctypes.c_ubyte * 16),
        ("stride", ctypes.c_uint),
        ("offset", ctypes.c_uint),
        ("size", ctypes.c_size_t),
    ]


def _user32() -> Any:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    hwnd, integer = wintypes.HWND, ctypes.c_int
    user32.CreateWindowExW.restype = hwnd
    user32.CreateWindowExW.argtypes = [
        wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
        integer, integer, integer, integer,
        hwnd, wintypes.HANDLE, wintypes.HANDLE, ctypes.c_void_p,
    ]  # fmt: skip
    user32.DestroyWindow.argtypes = [hwnd]
    user32.SetWindowPos.argtypes = [hwnd, hwnd, integer, integer, integer, integer, wintypes.UINT]
    user32.SetLayeredWindowAttributes.argtypes = [
        hwnd, wintypes.DWORD, ctypes.c_ubyte, wintypes.DWORD,
    ]  # fmt: skip
    user32.GetWindowRect.argtypes = [hwnd, ctypes.POINTER(wintypes.RECT)]
    user32.GetDpiForWindow.argtypes = [hwnd]
    user32.PeekMessageW.argtypes = [
        ctypes.POINTER(wintypes.MSG), hwnd, wintypes.UINT, wintypes.UINT, wintypes.UINT,
    ]  # fmt: skip
    user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
    return user32


class BackdropCapture:
    """建立、使用、關閉都要在同一個執行緒；`hwnd` 要已經顯示在畫面上。

    視窗還沒顯示就設「略過」會回報成功卻沒效果，玻璃會抓到自己、越疊越暗。
    """

    def __init__(self, hwnd: int) -> None:
        if sys.platform != "win32":
            raise OSError("只支援 Windows")
        self._hwnd = hwnd
        self._user32 = _user32()
        self._mag = ctypes.WinDLL("Magnification", use_last_error=True)
        callback_type = ctypes.WINFUNCTYPE(
            wintypes.BOOL,
            wintypes.HWND,
            ctypes.c_void_p,
            ctypes.POINTER(_MagImageHeader),  # x64 會把大結構改傳指標
            *[ctypes.c_void_p] * 5,
        )
        self._mag.MagSetWindowSource.argtypes = [wintypes.HWND, wintypes.RECT]
        self._mag.MagSetWindowFilterList.argtypes = [
            wintypes.HWND, wintypes.DWORD, ctypes.c_int, ctypes.c_void_p,
        ]  # fmt: skip
        self._mag.MagSetImageScalingCallback.argtypes = [wintypes.HWND, callback_type]
        self._frame: Frame | None = None
        self._size = (0, 0)
        self._host: int | None = None
        self._callback = callback_type(self._on_image)  # 要留著，不然會被回收
        if not self._mag.MagInitialize():
            raise OSError("MagInitialize 失敗")
        try:
            self._create()
        except OSError:
            self.close()
            raise

    def _create(self) -> None:
        create = self._user32.CreateWindowExW
        # 母視窗從不顯示；放大鏡控制項要有母視窗才能用
        self._host = create(
            HOST_EX_STYLE, "Static", "", WS_POPUP, 0, 0, 1, 1, None, None, None, None
        )
        self._user32.SetLayeredWindowAttributes(self._host, 0, 255, LWA_ALPHA)
        self._control = create(
            0, "Magnifier", "", WS_CHILD_VISIBLE, 0, 0, 1, 1, self._host, None, None, None
        )
        if not self._host or not self._control:
            raise OSError("建立放大鏡視窗失敗")
        self.skip()
        if not self._mag.MagSetImageScalingCallback(self._control, self._callback):
            raise OSError("MagSetImageScalingCallback 失敗")

    def skip(self, *others: int) -> None:
        """除了自己，也略過這些疊在上面的視窗。"""
        windows = (self._hwnd, *others)
        excluded = (wintypes.HWND * len(windows))(*windows)
        if not self._mag.MagSetWindowFilterList(
            self._control, MW_FILTERMODE_EXCLUDE, len(windows), excluded
        ):
            raise OSError("MagSetWindowFilterList 失敗")

    def _on_image(self, _hwnd: int, data: int, header: Any, *_rest: object) -> int:
        h = header.contents
        self._frame = Frame(
            ctypes.string_at(data + h.offset, h.stride * h.height), h.width, h.height, h.stride
        )
        return 1

    def window_rect(self) -> tuple[int, int, int, int]:
        """小工具的 (x, y, 寬, 高)，實體像素；混用不同縮放的多螢幕也正確。"""
        r = wintypes.RECT()
        self._user32.GetWindowRect(self._hwnd, ctypes.byref(r))
        return r.left, r.top, r.right - r.left, r.bottom - r.top

    def scale(self) -> float:
        return (self._user32.GetDpiForWindow(self._hwnd) or 96) / 96

    def grab(self, x: int, y: int, width: int, height: int) -> Frame | None:
        """會等到下一次螢幕更新（約 10 ms），不要在介面執行緒呼叫。"""
        if self._size != (width, height):
            for window in (self._host, self._control):
                self._user32.SetWindowPos(window, None, 0, 0, width, height, SWP_FLAGS)
            self._size = (width, height)
        self._frame = None
        self._mag.MagSetWindowSource(self._control, wintypes.RECT(x, y, x + width, y + height))
        return self._frame

    def pump(self) -> None:
        """處理這個執行緒的視窗訊息；不處理的話，其他程式對所有視窗廣播時會被卡住。"""
        msg = wintypes.MSG()
        while self._user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, PM_REMOVE):
            self._user32.DispatchMessageW(ctypes.byref(msg))

    def close(self) -> None:
        if self._host:
            self._user32.DestroyWindow(self._host)
            self._host = None
        self._mag.MagUninitialize()
