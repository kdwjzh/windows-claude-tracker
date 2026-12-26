"""浮動小工具視窗：處理滑鼠事件，繪製交給 painter。

視窗屬性：無邊框、置頂、Tool（不出現在工作列與 Alt+Tab）、半透明背景、顯示時不啟用、
WS_EX_NOACTIVATE（點擊不搶焦點）。
"""

from __future__ import annotations

import time
from contextlib import AbstractContextManager
from functools import partial

from PySide6.QtCore import QEasingCurve, QPoint, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QContextMenuEvent, QMouseEvent, QPainter, QPaintEvent
from PySide6.QtWidgets import QWidget

from usage_monitor.platform import topmost
from usage_monitor.ui import theme
from usage_monitor.ui.theme import Palette
from usage_monitor.ui.viewmodel import ColumnVM, WidgetVM
from usage_monitor.ui.widget import painter, placement, rings
from usage_monitor.ui.widget.glass import GlassBackdrop, WindowGlass
from usage_monitor.ui.widget.swap import Swap

DRAG_START_PX = 3


class UsageWidget(QWidget):
    refresh_requested = Signal()
    menu_requested = Signal(QPoint)
    drag_finished = Signal()
    spin_finished = Signal()
    hover_column = Signal(object, QPoint, bool)
    """(ColumnVM | None, 那一欄的中心（全域座標）, 懸停卡要不要放旁邊)：滑鼠停留 0.5 秒後送出；
    離開時送出 None。"""

    def __init__(
        self,
        vm: WidgetVM,
        palette: Palette,
        opacity: float = 0.9,
        layout: str = "bars",
        upright: bool = False,
    ) -> None:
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
        self._backdrop: GlassBackdrop | None = None
        self._glass = WindowGlass(self, main=True, adapt=True)
        self._mouse_over = False
        self._glow = 0.0
        self._glow_fade = QVariantAnimation(self)
        self._glow_fade.setDuration(theme.GLOW_FADE_MS)
        self._glow_fade.valueChanged.connect(self._set_glow)
        self._rings = layout == "rings"
        self._upright = upright
        self._spin: dict[str, tuple[float, float]] = {}
        """provider id → 外圈、內圈轉到幾度。"""
        self._spin_started: float | None = None
        self._spin_timer = QTimer(self)
        self._spin_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._spin_timer.timeout.connect(self._turn)
        self._swap: Swap | None = None
        """換順序，各欄正在流到新的位置。"""
        self._swap_ticked = 0.0
        self._swap_timer = QTimer(self)
        self._swap_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._swap_timer.timeout.connect(self._flow)
        self._layout = self._measure(vm)
        self._glass.set_radius(self._layout.radius)
        self._press: QPoint | None = None
        self._press_window: QPoint | None = None
        self._dragging = False
        self._cursor = self._held = QPoint()
        self._flip_timer = QTimer(self)
        self._flip_timer.setSingleShot(True)
        self._flip_timer.timeout.connect(self._flip)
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
        before = self._spans()
        self._vm = vm
        self._layout = self._measure(vm)
        self._swap_columns(before)
        self._glass.set_radius(self._layout.radius)
        old, new = (self.width(), self.height()), (self._layout.width, self._layout.height)
        if old != new:
            self.setFixedSize(self._layout.width, self._layout.height)
            if not self._dragging and self.screen() is not None:
                g = self.screen().availableGeometry()
                work = placement.Rect(g.x(), g.y(), g.width(), g.height())
                x, y = placement.keep_anchor((self.x(), self.y()), old, new, work)
                self.move(x, y)
        self.update()

    def _spans(self) -> dict[str, tuple[float, float]]:
        """每一欄從哪裡到哪裡；直向的圓環是上下。"""
        upright = self._rings and self._upright
        return {
            c.provider_id: (r.top(), r.top() + r.height())
            if upright
            else (r.left(), r.left() + r.width())
            for c, r in zip(self._vm.columns, self._layout.columns, strict=True)
        }

    def _swap_columns(self, before: dict[str, tuple[float, float]]) -> None:
        """同樣的服務換了順序：玻璃樣式讓各欄流過去；其他情況直接就位。"""
        after = self._spans()
        if before.keys() != after.keys() or not self._glass.active or not self.isVisible():
            self._stop_swap()
        elif self._swap is not None:
            self._swap.retarget(after)
        elif list(before) != list(after):
            if self._rings:
                m = theme.RING_METRICS
                gap = m.upright_gap if self._upright else m.col_gap
            else:
                gap = theme.METRICS.col_gap
            across = self._layout.width if self._rings and self._upright else self._layout.height
            self._swap = Swap(before, after, across, gap)
            self._swap_ticked = time.perf_counter()
            self._swap_timer.start(max(4, int(1000 / max(self.screen().refreshRate(), 30))))

    def _stop_swap(self) -> None:
        self._swap = None
        self._swap_timer.stop()

    def _flow(self) -> None:
        now = time.perf_counter()
        # 儀表板重排卡片會卡住一下；照實際時間算的話，動畫會在卡住時就播完
        passed = min(now - self._swap_ticked, theme.NAV_MAX_STEP)
        self._swap_ticked = now
        if self._swap is not None and not self._swap.step(passed):
            self._stop_swap()
        self.update()

    def _measure(self, vm: WidgetVM) -> painter.Layout:
        return rings.layout(vm, upright=self._upright) if self._rings else painter.layout(vm)

    def switching(self) -> AbstractContextManager[None]:
        """換版面（大小、位置）時包起來，中間的畫面才不會被看到。"""
        return self._glass.switching()

    @property
    def upright(self) -> bool:
        """圓環版是不是直向；長條版不受影響，只先記著。"""
        return self._upright

    def set_layout(self, layout: str, upright: bool = False) -> None:
        self._rings = layout == "rings"
        self._upright = upright
        self._cancel_hover()
        self._stop_swap()
        self.set_vm(self._vm)

    @property
    def spinning(self) -> bool:
        return self._spin_started is not None

    def spin(self) -> None:
        """圓環版：剛拿到新資料，所有圓環同時開始轉兩圈，越右邊轉得越慢，內圈比外圈快。

        各服務的資料差 0.3–1.4 秒到，所以第一筆到就一起轉，轉到一半才到的不重來。
        不用 QVariantAnimation：它固定約 60 格／秒，在 120 Hz 的螢幕上看起來一頓一頓。
        計時用 perf_counter：monotonic 在 Windows 約 16 毫秒才跳一次，角度會跟著跳。
        """
        if not self._rings or not self.isVisible() or self.spinning:
            return
        self._spin_started = time.perf_counter()
        self._spin_timer.start(max(4, int(1000 / max(self.screen().refreshRate(), 30))))

    def _turn(self) -> None:
        if self._spin_started is None:
            return
        curve = QEasingCurve(QEasingCurve.Type.InOutSine)
        passed = (time.perf_counter() - self._spin_started) * 1000
        done = True
        for i, column in enumerate(self._vm.columns):
            part = passed / (theme.RING_SPIN_MS + i * theme.RING_SPIN_STEP_MS)
            outer, inner = (
                360 * theme.RING_TURNS * curve.valueForProgress(min(1.0, p))
                for p in (part, part / theme.RING_INNER_SPIN)
            )
            self._spin[column.provider_id] = (outer, inner)
            done = done and part >= 1
        if done:
            self._spin_started = None
            self._spin_timer.stop()
            self.spin_finished.emit()
        self.update()

    def set_palette(self, palette: Palette) -> None:
        self._palette = palette
        self.update()

    def set_opacity(self, opacity: float) -> None:
        self._opacity = opacity
        self.update()

    # ---------------------------------------------------------------- 玻璃背景

    @property
    def backdrop(self) -> GlassBackdrop | None:
        """懸停卡也用這一個（所有玻璃要共用一個執行緒）。"""
        return self._backdrop

    def set_glass(self, enabled: bool) -> None:
        if enabled == (self._backdrop is not None):
            return
        if enabled:
            self._backdrop = GlassBackdrop(self)
            self._glass.attach(self._backdrop)
        else:
            self.close_glass()

    def close_glass(self) -> None:
        """關掉玻璃並等執行緒收拾完（結束程式前也要呼叫）。"""
        self._glass.attach(None)
        if self._backdrop is not None:
            self._backdrop.stop(wait=1)
            self._backdrop.deleteLater()
            self._backdrop = None

    def _set_glow(self, value: float) -> None:
        self._glow = value
        if self._glass.active:
            self.update()

    def _fade_glow(self) -> None:
        target = 1.0 if self._dragging else theme.GLOW_HOVER if self._mouse_over else 0.0
        self._glow_fade.stop()
        self._glow_fade.setStartValue(self._glow)
        self._glow_fade.setEndValue(target)
        self._glow_fade.start()

    @property
    def radius(self) -> float:
        """玻璃的圓角。"""
        return theme.GLASS_METRICS.radius if self._layout.radius is None else self._layout.radius

    @property
    def hwnd(self) -> int:
        return int(self.winId())

    def showEvent(self, event) -> None:  # noqa: N802 - Qt 的命名
        super().showEvent(event)
        topmost.make_noactivate(self.hwnd)
        topmost.reassert_topmost(self.hwnd)
        self._glass.shown()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._glass.hidden()
        self._stop_swap()
        self._mouse_over = False
        self._glow_fade.stop()
        self._glow = 0.0

    def moveEvent(self, event) -> None:  # noqa: N802
        super().moveEvent(event)
        self._glass.moved()

    # ---------------------------------------------------------------- 繪製

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        p = QPainter(self)
        palette = self._glass.palette if self._glass.active else self._palette
        paint = (
            partial(rings.paint, spin=self._spin, upright=self._upright)
            if self._rings
            else painter.paint
        )
        paint(
            p,
            self._vm,
            palette,
            opacity=self._opacity,
            dragging=self._dragging,
            glass=self._glass.image,
            blurred=self._glass.blurred,
            glow=self._glow,
            swap=self._swap,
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
            self._cursor = event.globalPosition().toPoint()
            delta = self._cursor - self._press
            if not self._dragging and delta.manhattanLength() >= DRAG_START_PX:
                self._dragging = True
                self._fade_glow()
                self.update()
            if self._dragging:
                self.move(self._press_window + delta)
                self._watch_flip()
            return
        self._track_hover(event.position().toPoint())

    def _work_area(self) -> placement.Rect:
        g = self.screen().availableGeometry()
        return placement.Rect(g.x(), g.y(), g.width(), g.height())

    def _watch_flip(self) -> None:
        """圓環版拖出螢幕邊緣：停住 FLIP_HOLD_MS 才換，還在移動就重新計時。"""
        rect = placement.Rect(self.x(), self.y(), self.width(), self.height())
        wanted = placement.is_upright(rect, self._work_area(), self._upright)
        if not self._rings or wanted == self._upright:
            self._flip_timer.stop()
            return
        moved = (self.pos() - self._held).manhattanLength()
        if not self._flip_timer.isActive() or moved > theme.FLIP_STILL_PX:
            self._held = self.pos()
            self._flip_timer.start(theme.FLIP_HOLD_MS)

    def _flip(self) -> None:
        """還按著就當場換方向，使用者放開前就看得到結果；之後從新的位置繼續拖。"""
        rect = placement.Rect(self.x(), self.y(), self.width(), self.height())
        work = self._work_area()
        with self.switching():
            self.set_layout("rings", not self._upright)
            size = (self.width(), self.height())
            # 貼好邊緣（滑鼠可能在外面）；還超出去的話，等一下又會想換回來
            self.move(QPoint(*placement.snap(placement.relayout(rect, size, work), size, work)))
        self._press, self._press_window = self._cursor, self.pos()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        was_dragging = self._dragging
        self._press = self._press_window = None
        self._dragging = False
        self._flip_timer.stop()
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
        center = self.mapToGlobal(self._layout.columns[self._hover_index].center())
        self.hover_column.emit(column, center, self._rings and self._upright)

    def _cancel_hover(self) -> None:
        self._hover_timer.stop()
        if self._hover_index is not None:
            self._hover_index = None
            self.hover_column.emit(None, QPoint(), False)
