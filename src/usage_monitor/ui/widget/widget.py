"""浮動小工具視窗：處理滑鼠事件，繪製交給 painter。

視窗屬性：無邊框、置頂、Tool（不出現在工作列與 Alt+Tab）、半透明背景、顯示時不啟用、
WS_EX_NOACTIVATE（點擊不搶焦點）。
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QContextMenuEvent, QImage, QMouseEvent, QPainter, QPaintEvent
from PySide6.QtWidgets import QWidget

from usage_monitor.platform import blur, topmost
from usage_monitor.ui import theme
from usage_monitor.ui.theme import Palette
from usage_monitor.ui.viewmodel import ColumnVM, WidgetVM
from usage_monitor.ui.widget import painter, placement
from usage_monitor.ui.widget.glass import GlassBackdrop

DRAG_START_PX = 3
GLASS_START_MS = 50
"""等視窗真的顯示出來才開始抓畫面，不然「略過自己」會沒效（platform/backdrop.py）。"""


class UsageWidget(QWidget):
    refresh_requested = Signal()
    menu_requested = Signal(QPoint)
    drag_finished = Signal()
    hover_column = Signal(object, QRect)
    """(ColumnVM | None, 該欄的全域範圍)：滑鼠停留 0.5 秒後送出；離開時送出 None。"""

    def __init__(self, vm: WidgetVM, palette: Palette, opacity: float = 0.9) -> None:
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMouseTracking(True)
        self.setWindowTitle("用量監控")

        self._vm = vm
        self._palette = palette
        self._opacity = opacity
        self._glass: GlassBackdrop | None = None
        self._glass_image: QImage | None = None
        self._blurred = False
        """折射做不到，改由 Windows 模糊後面的畫面。"""
        self._glass_timer = QTimer(self)
        self._glass_timer.setSingleShot(True)
        self._glass_timer.setInterval(GLASS_START_MS)
        self._glass_timer.timeout.connect(self._start_glass)
        self._mouse_over = False
        self._glow = 0.0
        self._glow_fade = QVariantAnimation(self)
        self._glow_fade.setDuration(theme.GLOW_FADE_MS)
        self._glow_fade.valueChanged.connect(self._set_glow)
        self._layout = painter.layout(vm)
        self._press: QPoint | None = None
        self._press_window: QPoint | None = None
        self._dragging = False
        self._hover_index: int | None = None
        self._hover_timer = QTimer(self)
        self._hover_timer.setSingleShot(True)
        self._hover_timer.setInterval(theme.HOVER_DELAY_MS)
        self._hover_timer.timeout.connect(self._emit_hover)
        self.setFixedSize(self._layout.width, self._layout.height)

    # ---------------------------------------------------------------- 狀態

    @property
    def vm(self) -> WidgetVM:
        return self._vm

    def set_vm(self, vm: WidgetVM) -> None:
        self._vm = vm
        self._layout = painter.layout(vm)
        old_width = self.width()
        if (old_width, self.height()) != (self._layout.width, self._layout.height):
            self.setFixedSize(self._layout.width, self._layout.height)
            if not self._dragging and self.screen() is not None:
                g = self.screen().availableGeometry()
                work = placement.Rect(g.x(), g.y(), g.width(), g.height())
                x, y = placement.keep_anchor(
                    (self.x(), self.y()), old_width, self._layout.width, work
                )
                self.move(x, y)
        self.update()

    def set_palette(self, palette: Palette) -> None:
        self._palette = palette
        self.update()

    def set_opacity(self, opacity: float) -> None:
        self._opacity = opacity
        self.update()

    # ---------------------------------------------------------------- 玻璃背景

    def set_glass(self, enabled: bool) -> None:
        if enabled == (self._glass is not None):
            return
        if enabled:
            self._glass = GlassBackdrop(self)
            self._glass.ready.connect(self._on_glass)
            self._glass.failed.connect(self._on_glass_failed)
            if self.isVisible():
                self._glass_timer.start()
        else:
            self.close_glass()

    def close_glass(self) -> None:
        """關掉玻璃並等執行緒收拾完（結束程式前也要呼叫）。"""
        self._glass_timer.stop()
        if self._glass is not None:
            self._glass.stop(wait=1)
            self._glass.deleteLater()
            self._glass = None
        self._drop_glass()

    def _start_glass(self) -> None:
        if self._glass is not None and self.isVisible():
            self._glass.start(self.hwnd)

    def _on_glass(self, image: QImage) -> None:
        if self._glass is not None and self.isVisible():  # 停掉之後可能還有一張在路上
            self._stop_blur()
            self._glass_image = image
            self.update()

    def _on_glass_failed(self) -> None:
        """退到模糊版；模糊也不行就用一般背景。下次顯示時會再試一次折射。"""
        if self._glass is not None:
            self._glass_image = None
            self._blurred = blur.enable(self.hwnd)
            self.update()

    def _stop_blur(self) -> None:
        if self._blurred:
            blur.disable(self.hwnd)
            self._blurred = False

    def _drop_glass(self) -> None:
        self._stop_blur()
        self._glass_image = None
        self.update()

    def _set_glow(self, value: float) -> None:
        self._glow = value
        if self._glass_image is not None or self._blurred:
            self.update()

    def _fade_glow(self) -> None:
        target = 1.0 if self._dragging else theme.GLOW_HOVER if self._mouse_over else 0.0
        self._glow_fade.stop()
        self._glow_fade.setStartValue(self._glow)
        self._glow_fade.setEndValue(target)
        self._glow_fade.start()

    @property
    def hwnd(self) -> int:
        return int(self.winId())

    def showEvent(self, event) -> None:  # noqa: N802 - Qt 的命名
        super().showEvent(event)
        topmost.make_noactivate(self.hwnd)
        topmost.reassert_topmost(self.hwnd)
        if self._glass is not None:
            self._glass_timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._glass_timer.stop()
        if self._glass is not None:
            self._glass.pause()  # 看不到時不抓畫面；圖留著，再顯示時才不會閃出深色底
        self._mouse_over = False
        self._glow_fade.stop()
        self._glow = 0.0

    def moveEvent(self, event) -> None:  # noqa: N802
        super().moveEvent(event)
        if self._glass is not None:
            self._glass.wake()

    # ---------------------------------------------------------------- 繪製

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        p = QPainter(self)
        glass = self._glass_image
        painter.paint(
            p,
            self._vm,
            theme.GLASS if glass is not None or self._blurred else self._palette,
            opacity=self._opacity,
            dragging=self._dragging,
            glass=glass,
            blurred=self._blurred,
            glow=self._glow,
        )
        p.end()

    # ---------------------------------------------------------------- 滑鼠

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and not self._vm.locked:
            self._press = event.globalPosition().toPoint()
            self._press_window = self.pos()
        self._cancel_hover()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._press is not None and self._press_window is not None:
            delta = event.globalPosition().toPoint() - self._press
            if not self._dragging and delta.manhattanLength() >= DRAG_START_PX:
                self._dragging = True
                self._fade_glow()
                self.update()
            if self._dragging:
                self.move(self._press_window + delta)
            return
        self._track_hover(event.position().toPoint())

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        was_dragging = self._dragging
        self._press = self._press_window = None
        self._dragging = False
        if was_dragging:
            self._fade_glow()
            self.update()
            self.drag_finished.emit()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.refresh_requested.emit()

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:  # noqa: N802
        self._cancel_hover()
        self.menu_requested.emit(event.globalPos())

    def enterEvent(self, event) -> None:  # noqa: N802
        self._mouse_over = True
        self._fade_glow()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._mouse_over = False
        self._fade_glow()
        self._cancel_hover()
        super().leaveEvent(event)

    # ---------------------------------------------------------------- 懸停

    def column_at(self, pos: QPoint) -> int | None:
        for i, rect in enumerate(self._layout.columns):
            if rect.adjusted(-6, 0, 6, 0).contains(pos):
                return i
        return None

    def _track_hover(self, pos: QPoint) -> None:
        index = self.column_at(pos)
        if index == self._hover_index:
            return
        self._cancel_hover()
        self._hover_index = index
        if index is not None:
            self._hover_timer.start()

    def _emit_hover(self) -> None:
        if self._hover_index is None or self._hover_index >= len(self._vm.columns):
            return
        column: ColumnVM = self._vm.columns[self._hover_index]
        rect = self._layout.columns[self._hover_index]
        top_left = self.mapToGlobal(QPoint(rect.x() - 12, 0))
        self.hover_column.emit(column, QRect(top_left, self.size()))

    def _cancel_hover(self) -> None:
        self._hover_timer.stop()
        if self._hover_index is not None:
            self._hover_index = None
            self.hover_column.emit(None, QRect())
