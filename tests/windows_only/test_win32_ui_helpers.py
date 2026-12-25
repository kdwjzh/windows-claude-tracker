"""真的呼叫 Win32：mutex、登錄檔讀取、前景視窗檢查。不改任何系統設定。"""

from __future__ import annotations

import ctypes
import threading
import uuid
from ctypes import wintypes

import pytest

from usage_monitor.platform import autostart, blur, fullscreen, power, topmost
from usage_monitor.platform.single_instance import SingleInstance

pytestmark = pytest.mark.windows


def test_blur_on_invalid_window_reports_failure() -> None:
    assert blur.enable(0) is False  # 不能丟例外，小工具會改用一般背景
    blur.disable(0)


def test_single_instance_blocks_second_copy() -> None:
    name = f"Local\\UsageMonitorTest_{uuid.uuid4().hex}"
    first, second = SingleInstance(name), SingleInstance(name)
    assert first.acquire() is True
    try:
        assert second.acquire() is False
    finally:
        first.release()
    third = SingleInstance(name)
    assert third.acquire() is True
    third.release()


def test_single_instance_waits_for_previous_copy() -> None:
    """「立即更新」：新版等舊版放掉 mutex 才接手。"""
    name = f"Local\\UsageMonitorTest_{uuid.uuid4().hex}"
    old, new = SingleInstance(name), SingleInstance(name)
    assert old.acquire() is True
    assert new.acquire(wait=0.3) is False  # 舊版還在：等不到就放棄
    threading.Timer(0.3, old.release).start()
    assert new.acquire(wait=5) is True
    new.release()


def test_fullscreen_check_runs() -> None:
    assert isinstance(fullscreen.is_foreground_fullscreen(), bool)


def test_autostart_is_enabled_reads_registry() -> None:
    assert isinstance(autostart.is_enabled(), bool)


@pytest.mark.parametrize(
    ("message", "wparam", "expected"),
    [
        (power.WM_POWERBROADCAST, power.PBT_APMRESUMEAUTOMATIC, True),
        (power.WM_POWERBROADCAST, 0x0004, False),  # PBT_APMSUSPEND：要睡了，不是醒來
        (0x0312, power.PBT_APMRESUMEAUTOMATIC, False),
    ],
)
def test_is_resume_message(message: int, wparam: int, expected: bool) -> None:
    from ctypes import wintypes

    msg = wintypes.MSG(None, message, wparam, 0)
    assert power.is_resume_message(ctypes.addressof(msg)) is expected


def test_topmost_stays_below_other_popups(monkeypatch: pytest.MonkeyPatch) -> None:
    """2026-12-25 bug：每 2 秒重新置頂，把 Windows 和其他程式的選單蓋住。

    直接建立 Win32 視窗：測試的 Qt 用 offscreen 平台，沒有真的視窗。
    """
    user32 = ctypes.WinDLL("user32")
    user32.CreateWindowExW.restype = ctypes.c_void_p
    user32.CreateWindowExW.argtypes = [
        wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
        *[ctypes.c_int] * 4, *[ctypes.c_void_p] * 4,
    ]  # fmt: skip
    user32.GetWindow.restype = ctypes.c_void_p
    user32.GetWindow.argtypes = [ctypes.c_void_p, wintypes.UINT]
    user32.DestroyWindow.argtypes = [ctypes.c_void_p]

    def create(x: int) -> int:
        """新建的置頂視窗會在最上面，跟剛打開的選單一樣。"""
        ex = topmost.WS_EX_TOPMOST | topmost.WS_EX_NOACTIVATE | topmost.WS_EX_TOOLWINDOW
        popup_visible = 0x80000000 | 0x10000000
        rest = (None, None, None, None)
        hwnd = user32.CreateWindowExW(ex, "Static", "", popup_visible, x, 100, 120, 60, *rest)
        assert hwnd
        return hwnd

    def raised_above(widget: int, popup: int) -> bool:
        topmost.reassert_topmost(widget)
        above = user32.GetWindow(widget, topmost.GW_HWNDPREV)
        while above and above != popup:
            above = user32.GetWindow(above, topmost.GW_HWNDPREV)
        return above != popup

    widget = create(100)
    menu, elsewhere = create(150), create(600)
    try:
        assert raised_above(widget, elsewhere) is False  # 只抬到選單正下方
        assert raised_above(widget, menu) is False
        monkeypatch.setattr(topmost, "TASKBARS", frozenset({"Static"}))
        assert raised_above(widget, menu)  # 工作列：要蓋過去
        monkeypatch.undo()
        user32.DestroyWindow(menu)
        assert raised_above(widget, elsewhere)  # 沒有重疊：照樣回到最上層
    finally:
        for hwnd in (widget, menu, elsewhere):
            user32.DestroyWindow(hwnd)
