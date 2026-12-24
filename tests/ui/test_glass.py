"""玻璃背景接到小工具上的行為；抓畫面與 OpenGL 用假的代替（真的在 tests/windows_only）。"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

pytest.importorskip("pytestqt")
pytest.importorskip("PySide6.QtGui", exc_type=ImportError)

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, Qt, Signal
from PySide6.QtGui import QColor, QEnterEvent, QImage
from PySide6.QtWidgets import QApplication

from usage_monitor.ui import theme
from usage_monitor.ui.viewmodel import build_widget_vm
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

    def stop(self, wait: float = 0) -> None:
        self.calls.append("stop")

    def wake(self) -> None:
        self.calls.append("wake")


@pytest.fixture
def widget(qtbot, monkeypatch: pytest.MonkeyPatch) -> UsageWidget:
    monkeypatch.setattr(widget_module, "GlassBackdrop", FakeBackdrop)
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
    assert backdrop.calls[-1] == "stop"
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
