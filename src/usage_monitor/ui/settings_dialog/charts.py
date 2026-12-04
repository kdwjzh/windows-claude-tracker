"""儀表板「用量」頁的小圖：用 QPainter 自己畫（不引入 QtCharts，exe 才不會變大）。

只畫 ui.usage_vm 給的資料，不對資料做任何假設；沒有資料時顯示一行提示。
"""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QWidget

from usage_monitor.core.i18n import Lang, t
from usage_monitor.core.levels import Level
from usage_monitor.ui.theme import (
    CHART_HEIGHT,
    PACE_FUTURE_ALPHA,
    PACE_HEIGHT,
    DialogPalette,
    dialog_levels,
)
from usage_monitor.ui.usage_vm import BarVM, LineVM, PaceVM
from usage_monitor.ui.viewmodel import percent_text

_LEFT = 40
_BOTTOM = 22
_TOP = 18
_RIGHT = 8
_BAR_MAX_W = 36
_LEFT_MIDDLE = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
_RIGHT_MIDDLE = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter


class _Chart(QWidget):
    def __init__(self, palette: DialogPalette, empty_text: str) -> None:
        super().__init__()
        self._palette = palette
        self._empty_text = empty_text
        self.setMinimumHeight(CHART_HEIGHT)

    def set_palette(self, palette: DialogPalette) -> None:
        self._palette = palette
        self.update()

    def _plot(self) -> QRectF:
        return QRectF(_LEFT, _TOP, self.width() - _LEFT - _RIGHT, self.height() - _TOP - _BOTTOM)

    def _begin(self) -> QPainter:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = p.font()
        font.setPixelSize(11)
        p.setFont(font)
        return p

    def _grid(self, p: QPainter, plot: QRectF) -> None:
        """0%／50%／100% 三條橫線與刻度文字。"""
        for value in (0, 50, 100):
            y = plot.bottom() - plot.height() * value / 100
            p.setPen(QPen(QColor(self._palette.card_border), 1))
            p.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            p.setPen(QColor(self._palette.text_secondary))
            box = QRectF(0, y - 8, _LEFT - 6, 16)
            align = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            p.drawText(box, align, f"{value}%")

    def _empty(self, p: QPainter, plot: QRectF) -> None:
        p.setPen(QColor(self._palette.text_secondary))
        p.drawText(plot, Qt.AlignmentFlag.AlignCenter, self._empty_text)


class LineChart(_Chart):
    """過去 7 天的短週期（5h）用量折線。"""

    def __init__(self, palette: DialogPalette, empty_text: str) -> None:
        super().__init__(palette, empty_text)
        self.vm: LineVM | None = None

    def set_vm(self, vm: LineVM) -> None:
        self.vm = vm
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 - Qt 的命名
        p = self._begin()
        plot = self._plot()
        self._grid(p, plot)
        vm = self.vm
        span = (vm.end - vm.start).total_seconds() if vm else 0
        if vm is None or span <= 0:
            p.end()
            return

        def point(at: datetime, percent: float) -> QPointF:
            return QPointF(
                plot.left() + plot.width() * (at - vm.start).total_seconds() / span,
                plot.bottom() - plot.height() * min(max(percent, 0.0), 100.0) / 100,
            )

        p.setPen(QColor(self._palette.text_secondary))
        for at, label in vm.ticks:
            x = plot.left() + plot.width() * (at - vm.start).total_seconds() / span
            box = QRectF(x - 24, plot.bottom() + 4, 48, _BOTTOM - 4)
            if box.left() >= 0 and box.right() <= self.width():
                p.drawText(box, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, label)
        if not vm.segments:
            self._empty(p, plot)
            p.end()
            return
        accent = QColor(self._palette.accent)
        p.setPen(QPen(accent, 2))
        for seg in vm.segments:
            points = [point(at, percent) for at, percent in seg]
            if len(points) == 1:
                p.setBrush(accent)
                p.drawEllipse(points[0], 2.5, 2.5)
                p.setBrush(Qt.BrushStyle.NoBrush)
            else:
                p.drawPolyline(points)
        p.end()


class BarChart(_Chart):
    """長週期每一期的最高用量（綠／黃／紅與小工具相同）。"""

    def __init__(self, palette: DialogPalette, empty_text: str) -> None:
        super().__init__(palette, empty_text)
        self.bars: tuple[BarVM, ...] = ()

    def set_bars(self, bars: tuple[BarVM, ...]) -> None:
        self.bars = bars
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 - Qt 的命名
        p = self._begin()
        plot = self._plot()
        self._grid(p, plot)
        if not self.bars:
            self._empty(p, plot)
            p.end()
            return
        levels = dialog_levels(self._palette)
        slot = plot.width() / len(self.bars)
        width = min(_BAR_MAX_W, slot * 0.6)
        for i, bar in enumerate(self.bars):
            center = plot.left() + slot * (i + 0.5)
            height = plot.height() * min(max(bar.percent, 0.0), 100.0) / 100
            rect = QRectF(center - width / 2, plot.bottom() - height, width, height)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(levels.level_color(bar.level)))
            p.drawRoundedRect(rect, 2, 2)
            p.setPen(QColor(self._palette.text))
            above = QRectF(center - slot / 2, rect.top() - 16, slot, 14)
            p.drawText(above, Qt.AlignmentFlag.AlignCenter, percent_text(bar.percent))
            p.setPen(QColor(self._palette.text_secondary))
            below = QRectF(center - slot / 2, plot.bottom() + 4, slot, _BOTTOM - 4)
            p.drawText(below, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, bar.label)
        p.end()


class PaceChart(_Chart):
    """本期的 API 用量走勢、平均配速虛線、提前重置與用完時間推估。"""

    def __init__(self, palette: DialogPalette, empty_text: str, lang: Lang) -> None:
        super().__init__(palette, empty_text)
        self._lang = lang
        self.vm: PaceVM | None = None
        self.setMinimumHeight(PACE_HEIGHT)

    def set_vm(self, vm: PaceVM | None) -> None:
        self.vm = vm
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 - Qt 的命名
        p = self._begin()
        plot = self._plot()
        self._grid(p, plot)
        vm = self.vm
        span = (vm.end - vm.start).total_seconds() if vm else 0
        if vm is None or span <= 0:
            self._empty(p, plot)
            p.end()
            return

        def x_of(at: datetime) -> float:
            ratio = min(max((at - vm.start).total_seconds() / span, 0.0), 1.0)
            return plot.left() + plot.width() * ratio

        def point(at: datetime, percent: float) -> QPointF:
            return QPointF(
                x_of(at), plot.bottom() - plot.height() * min(max(percent, 0.0), 100.0) / 100
            )

        secondary = QColor(self._palette.text_secondary)
        accent = QColor(self._palette.accent)
        crit = QColor(dialog_levels(self._palette).level_color(Level.CRIT))
        future = QColor(secondary)
        future.setAlpha(PACE_FUTURE_ALPHA)
        now_x = x_of(vm.now)
        p.fillRect(QRectF(now_x, plot.top(), plot.right() - now_x, plot.height()), future)

        p.setPen(secondary)
        for at, label in vm.ticks:
            box = QRectF(x_of(at) - 24, plot.bottom() + 4, 48, _BOTTOM - 4)
            if box.left() >= 0 and box.right() <= self.width():
                p.drawText(box, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, label)
        p.setPen(QPen(secondary, 1, Qt.PenStyle.DashLine))
        p.drawLine(point(vm.start, 0), point(vm.end, 100))

        p.setPen(QPen(accent, 2))
        for seg in vm.segments:
            points = [point(at, percent) for at, percent in seg]
            if len(points) == 1:
                p.setBrush(accent)
                p.drawEllipse(points[0], 2.5, 2.5)
                p.setBrush(Qt.BrushStyle.NoBrush)
            elif points:
                p.drawPolyline(points)
        for before, after in zip(vm.segments, vm.segments[1:], strict=False):
            if not before or not after:
                continue
            p.setPen(QPen(accent, 1, Qt.PenStyle.DashLine))
            p.drawLine(point(*before[-1]), point(*after[0]))
        p.setPen(secondary)
        for reset in vm.early_resets:
            text = t(
                self._lang,
                "usage_early_reset",
                before=percent_text(reset.before),
                after=percent_text(reset.after),
            )
            anchor = point(reset.at, reset.before)
            box = p.boundingRect(QRectF(anchor.x() + 4, anchor.y() - 16, 0, 14), _LEFT_MIDDLE, text)
            # 字常常壓在走勢線上：先墊卡片底色才看得清楚
            p.fillRect(box.adjusted(-2, 0, 2, 0), QColor(self._palette.card))
            p.drawText(box, _LEFT_MIDDLE, text)

        now_point = point(vm.now, vm.now_percent)
        if vm.projected_full is not None:
            p.setPen(QPen(crit, 2, Qt.PenStyle.DotLine))
            p.drawLine(now_point, point(vm.projected_full, 100))
        p.setPen(QColor(self._palette.text))
        now_text = t(self._lang, "usage_pace_now", percent=percent_text(vm.now_percent))
        p.drawText(QRectF(now_point.x() - 80, now_point.y() - 18, 76, 14), _RIGHT_MIDDLE, now_text)
        if vm.note:
            p.setPen(crit if vm.projected_full is not None or vm.now_percent >= 100 else secondary)
            p.drawText(QRectF(plot.left(), 0, plot.width(), _TOP), _RIGHT_MIDDLE, vm.note)
        p.end()
