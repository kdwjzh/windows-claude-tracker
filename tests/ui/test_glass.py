"""玻璃背景接到小工具上的行為；抓畫面與 OpenGL 用假的代替（真的在 tests/windows_only）。"""

from __future__ import annotations

import threading
import time
from datetime import UTC, datetime

import pytest

pytest.importorskip("pytestqt")
pytest.importorskip("PySide6.QtGui", exc_type=ImportError)

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, Qt, Signal
from PySide6.QtGui import QColor, QEnterEvent, QImage, QPainter
from PySide6.QtWidgets import QApplication

from usage_monitor.core.models import ProviderState, Usage, Window
from usage_monitor.platform.backdrop import Frame
from usage_monitor.ui import theme
from usage_monitor.ui.viewmodel import build_widget_vm
from usage_monitor.ui.widget import glass as glass_module
from usage_monitor.ui.widget import painter
from usage_monitor.ui.widget import widget as widget_module
from usage_monitor.ui.widget.widget import UsageWidget

pytestmark = pytest.mark.qt

NOW = datetime(2026, 12, 25, tzinfo=UTC)


class FakeBackdrop(QObject):
    ready = Signal(QImage)
    failed = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.calls: list[str] = []

    def start(self, hwnd: int) -> None:
        self.calls.append("start")

    def pause(self) -> None:
        self.calls.append("pause")

    def stop(self, wait: float = 0) -> None:
        self.calls.append("stop")

    def wake(self) -> None:
        self.calls.append("wake")


@pytest.fixture
def widget(qtbot, monkeypatch: pytest.MonkeyPatch) -> UsageWidget:
    monkeypatch.setattr(widget_module, "GlassBackdrop", FakeBackdrop)
    monkeypatch.setattr(widget_module.blur, "enable", lambda hwnd: False)
    w = UsageWidget(build_widget_vm([("claude", "Claude")], {}, NOW), theme.DARK, 1.0)
    qtbot.addWidget(w)
    return w


def glass_image(w: UsageWidget) -> QImage:
    image = QImage(w.size(), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QColor("#ff00ff"))
    return image


def backdrop_of(w: UsageWidget) -> FakeBackdrop:
    found = w.findChild(FakeBackdrop)
    assert isinstance(found, FakeBackdrop)
    return found


def corner(w: UsageWidget) -> str:
    """右下角內側：沒有文字，只看得到背景。"""
    return w.grab().toImage().pixelColor(w.width() - 12, w.height() - 4).name()


def test_glass_is_off_by_default(widget: UsageWidget, qtbot) -> None:
    widget.show()
    qtbot.wait(widget_module.GLASS_START_MS + 50)
    assert widget.findChild(FakeBackdrop) is None


def test_glass_runs_only_while_visible(widget: UsageWidget, qtbot) -> None:
    widget.set_glass(True)
    backdrop = backdrop_of(widget)
    assert backdrop.calls == []  # 還沒顯示就抓，「略過自己」會沒效
    widget.show()
    qtbot.waitUntil(lambda: "start" in backdrop.calls)
    backdrop.calls.clear()
    widget.move(widget.x() + 5, widget.y())
    assert "wake" in backdrop.calls
    widget.hide()
    assert backdrop.calls[-1] == "pause"
    backdrop.calls.clear()
    widget.show()
    qtbot.waitUntil(lambda: "start" in backdrop.calls)


def test_glass_image_replaces_background_and_failure_restores_it(widget: UsageWidget) -> None:
    widget.show()
    plain = corner(widget)
    widget.set_glass(True)
    assert corner(widget) == plain  # 第一張圖來之前照舊
    backdrop = backdrop_of(widget)
    backdrop.ready.emit(glass_image(widget))
    assert corner(widget) == "#ff00ff"
    backdrop.failed.emit()
    assert corner(widget) == plain


def test_failed_glass_falls_back_to_blur_until_glass_works(
    widget: UsageWidget, monkeypatch: pytest.MonkeyPatch
) -> None:
    disabled: list[int] = []
    monkeypatch.setattr(widget_module.blur, "enable", lambda hwnd: True)
    monkeypatch.setattr(widget_module.blur, "disable", disabled.append)
    widget.show()
    plain = corner(widget)
    widget.set_glass(True)
    backdrop = backdrop_of(widget)
    backdrop.failed.emit()
    assert corner(widget) != plain
    assert disabled == []
    backdrop.ready.emit(glass_image(widget))  # 之後又能折射了
    assert corner(widget) == "#ff00ff"
    assert disabled == [widget.hwnd]

    backdrop.failed.emit()
    widget.set_glass(False)
    assert corner(widget) == plain
    assert len(disabled) == 2
    backdrop.failed.emit()  # 關掉之後才到的失敗不能再打開模糊
    assert corner(widget) == plain


def test_reshown_widget_keeps_last_glass_until_new_image(widget: UsageWidget) -> None:
    """2026-12-25 bug：按快捷鍵隱藏再顯示，新圖來之前露出深色底，看起來閃黑一下。"""
    widget.show()
    widget.set_glass(True)
    backdrop_of(widget).ready.emit(glass_image(widget))
    widget.hide()
    widget.show()
    assert corner(widget) == "#ff00ff"


def edge(w: UsageWidget) -> QColor:
    return w.grab().toImage().pixelColor(w.width() // 2, 1)


def test_glass_glows_on_hover_and_brighter_while_dragging(widget: UsageWidget, qtbot) -> None:
    widget.show()
    widget.set_glass(True)
    backdrop = backdrop_of(widget)
    black = glass_image(widget)
    black.fill(QColor("#000000"))
    backdrop.ready.emit(black)
    assert edge(widget).lightness() == 0

    p = QPointF(20, 20)
    QApplication.sendEvent(widget, QEnterEvent(p, p, p))
    qtbot.wait(theme.GLOW_FADE_MS + 60)
    hover = edge(widget)
    assert hover.lightness() > 60

    start = QPoint(20, 20)
    qtbot.mousePress(widget, Qt.MouseButton.LeftButton, pos=start)
    qtbot.mouseMove(widget, start + QPoint(10, 0))
    qtbot.wait(theme.GLOW_FADE_MS + 60)
    drag = edge(widget)
    assert drag.lightness() > hover.lightness()
    assert drag.red() == drag.green() == drag.blue()  # 玻璃不用藍框
    qtbot.mouseRelease(widget, Qt.MouseButton.LeftButton, pos=start)

    QApplication.sendEvent(widget, QEvent(QEvent.Type.Leave))
    qtbot.wait(theme.GLOW_FADE_MS + 60)
    assert edge(widget).lightness() == 0


@pytest.mark.parametrize("on_glass", [True, False])
def test_empty_segments_show_the_glass_inside_an_edge(on_glass: bool) -> None:
    """2026-12-25：填黑色的話，暗背景上看不見、亮背景上又很突兀。"""
    usage = Usage(Window(True, 50, None, "5h"), Window(True, 0, None, "7d"), NOW)
    vm = build_widget_vm(
        [("claude", "Claude")], {"claude": ProviderState("claude", usage, None, False, None)}, NOW
    )
    lay = painter.layout(vm)
    scale = 2  # 格子上緣在半個像素上，1 倍大小時細邊會分攤到兩列
    image = QImage(lay.width * scale, lay.height * scale, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QColor("#404040"))
    glass = image.copy() if on_glass else None
    palette = theme.GLASS if on_glass else theme.DARK
    image.setDevicePixelRatio(scale)
    p = QPainter(image)
    painter.paint(p, vm, palette, glass=glass)
    p.end()
    m = theme.METRICS
    top = int((m.pad_t + m.title_h + (m.row_h - m.seg_h) / 2) * scale)  # 第一列格子的上緣
    x0 = lay.columns[0].x() + painter.label_width(vm.columns[0], m) + m.seg_w // 2
    step = m.seg_w + m.seg_gap

    def segment(i: int) -> tuple[QColor, QColor]:
        x = (x0 + i * step) * scale
        return image.pixelColor(x, top), image.pixelColor(x, top + m.seg_h)

    lit_edge, _ = segment(2)
    edge, inside = segment(7)
    assert lit_edge.name() == palette.ok  # 亮的格子沒有白邊
    if on_glass:
        assert inside.name() == "#404040"
        assert edge.lightness() > inside.lightness() + 40
    else:
        assert edge.name() == inside.name() == palette.seg_empty


class FakeCapture:
    """跟真的放大鏡元件一樣：同時只能有一個，而且收拾要一點時間。"""

    lock = threading.Lock()
    alive = 0
    overlapped = False
    grabs = 0

    def __init__(self, hwnd: int) -> None:
        with self.lock:
            FakeCapture.overlapped |= FakeCapture.alive > 0
            FakeCapture.alive += 1

    def scale(self) -> float:
        return 1.0

    def window_rect(self) -> tuple[int, int, int, int]:
        return 0, 0, 10, 10

    def grab(self, x: int, y: int, width: int, height: int) -> Frame:
        FakeCapture.grabs += 1
        return Frame(bytes(width * height * 4), width, height, width * 4)

    def pump(self) -> None: ...

    def close(self) -> None:
        time.sleep(0.15)
        with self.lock:
            FakeCapture.alive -= 1


class FakeRenderer:
    def __init__(self, surface: object) -> None: ...

    def render(self, frame: Frame, width: int, height: int, scale: float) -> QImage:
        image = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(QColor("#ff00ff"))
        return image

    def close(self) -> None: ...


def test_fast_hide_and_show_never_uses_two_captures(qtbot, monkeypatch) -> None:
    """2026-12-25 bug：快速隱藏再顯示，新舊執行緒同時用放大鏡元件，之後折射就一直失敗。"""
    monkeypatch.setattr(FakeCapture, "overlapped", False)
    monkeypatch.setattr(glass_module, "BackdropCapture", FakeCapture)
    monkeypatch.setattr(glass_module, "GlassRenderer", FakeRenderer)
    w = UsageWidget(build_widget_vm([("claude", "Claude")], {}, NOW), theme.DARK, 1.0)
    qtbot.addWidget(w)
    w.move(200, 200)  # 離開虛擬滑鼠的位置 (0, 0)，不然邊緣會亮光暈
    w.set_glass(True)
    for _ in range(4):
        w.show()
        qtbot.wait(widget_module.GLASS_START_MS + 40)
        w.hide()
    qtbot.wait(50)
    grabs = FakeCapture.grabs
    qtbot.wait(300)
    assert FakeCapture.grabs == grabs  # 隱藏時不抓畫面
    w.show()
    qtbot.waitUntil(lambda: FakeCapture.grabs > grabs)
    qtbot.waitUntil(lambda: corner(w) == "#ff00ff")
    w.set_glass(False)
    assert FakeCapture.alive == 0
    assert not FakeCapture.overlapped


def test_turning_glass_off_ignores_late_images(widget: UsageWidget) -> None:
    widget.show()
    plain = corner(widget)
    widget.set_glass(True)
    backdrop = backdrop_of(widget)
    backdrop.ready.emit(glass_image(widget))
    widget.set_glass(False)
    assert backdrop.calls[-1] == "stop"
    backdrop.ready.emit(glass_image(widget))
    assert corner(widget) == plain
