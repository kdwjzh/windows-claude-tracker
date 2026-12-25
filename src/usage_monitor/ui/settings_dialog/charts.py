"""儀表板「用量」頁的圖表：用 QPainter 自己畫（不引入 QtCharts，exe 才不會變大）。

只畫 ui.usage_vm 給的資料，不對資料做任何假設；沒有資料時顯示一行提示。
"""

from __future__ import annotations

import html
from datetime import datetime

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QToolTip, QWidget

from usage_monitor.core.i18n import Lang, t
from usage_monitor.core.levels import Level, level_of
from usage_monitor.ui.theme import (
    HEAT_HEIGHT,
    HEAT_MIN_ALPHA,
    HOVER_CURRENT_WIDTH,
    HOVER_DIM_ALPHA,
    HOVER_DOT_RADIUS,
    HOVER_HIGHLIGHT,
    HOVER_PACE_WIDTH,
    HOVER_PAST_WIDTH,
    HOVER_TOLERANCE,
    OVERLAY_HEIGHT,
    OVERLAY_PAST_ALPHAS,
    PACE_FUTURE_ALPHA,
    PACE_HEIGHT,
    DialogPalette,
    dialog_levels,
)
from usage_monitor.ui.usage_vm import (
    CalendarVM,
    HeatVM,
    OverlayTip,
    OverlayVM,
    PaceVM,
    nearest_line,
    overlay_at,
    overlay_tip_text,
    pace_at,
    pace_tip_text,
)
from usage_monitor.ui.viewmodel import percent_text

_LEFT = 40
_BOTTOM = 22
_TOP = 18
_RIGHT = 8
_LEFT_MIDDLE = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
_RIGHT_MIDDLE = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter


class _Chart(QWidget):
    def __init__(self, palette: DialogPalette, empty_text: str, height: int) -> None:
        super().__init__()
        self._palette = palette
        self._empty_text = empty_text
        # 固定高度：沒有資料時空狀態也一樣高，同一列的卡片才對齊
        self.setFixedHeight(height)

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

    def _date(
        self, p: QPainter, box: QRectF, align: Qt.AlignmentFlag, text: str, today: bool
    ) -> None:
        """日期文字；今天的用主色藍粗體，一眼看得出是哪天（維護者 2026-12-17 選的）。"""
        if not today:
            p.drawText(box, align, text)
            return
        p.save()
        font = p.font()
        font.setBold(True)
        p.setFont(font)
        p.setPen(QColor(self._palette.accent))
        p.drawText(box, align, text)
        p.restore()

    def _empty(self, p: QPainter, plot: QRectF) -> None:
        p.setPen(QColor(self._palette.text_secondary))
        p.drawText(plot, Qt.AlignmentFlag.AlignCenter, self._empty_text)


class _LineChart(_Chart):
    """線圖的滑鼠停留：跟著游標的垂直虛線、各線上的圓點與 QToolTip；離開繪圖區全部消失。"""

    def __init__(self, palette: DialogPalette, empty_text: str, height: int) -> None:
        super().__init__(palette, empty_text, height)
        self.setMouseTracking(True)
        self.mouse: QPointF | None = None

    def hover_ratio(self) -> float | None:
        """游標在繪圖區的橫向位置（0–1）；不在繪圖區 None。"""
        plot = self._plot()
        if self.mouse is None or not plot.contains(self.mouse) or plot.width() <= 0:
            return None
        return (self.mouse.x() - plot.left()) / plot.width()

    def tip_text(self) -> str | None:
        raise NotImplementedError

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt 的命名
        self.mouse = event.position()
        self.update()
        tip = self.tip_text()
        if tip:
            QToolTip.showText(event.globalPosition().toPoint(), tip, self)
        else:
            QToolTip.hideText()

    def leaveEvent(self, event: QEvent) -> None:  # noqa: N802 - Qt 的命名
        self.mouse = None
        self.update()
        QToolTip.hideText()
        super().leaveEvent(event)

    def _cursor(self, p: QPainter, plot: QRectF, x: float) -> None:
        p.setPen(QPen(QColor(self._palette.text_secondary), 1, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(x, plot.top()), QPointF(x, plot.bottom()))

    def _dot(self, p: QPainter, at: QPointF, color: QColor) -> None:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawEllipse(at, HOVER_DOT_RADIUS, HOVER_DOT_RADIUS)
        p.setBrush(Qt.BrushStyle.NoBrush)


class PaceChart(_LineChart):
    """本期的 API 用量走勢、平均配速虛線、提前重置與用完時間推估。"""

    def __init__(self, palette: DialogPalette, empty_text: str, lang: Lang) -> None:
        super().__init__(palette, empty_text, PACE_HEIGHT)
        self._lang = lang
        self.vm: PaceVM | None = None

    def tip_text(self) -> str | None:
        ratio = self.hover_ratio()
        tip = pace_at(self.vm, ratio) if self.vm is not None and ratio is not None else None
        return pace_tip_text(tip, None, self._lang) if tip is not None else None

    def on_line(self) -> bool:
        """游標停在藍色走勢線上（垂直距離 ≤ HOVER_TOLERANCE）。"""
        ratio = self.hover_ratio()
        tip = pace_at(self.vm, ratio) if self.vm is not None and ratio is not None else None
        if tip is None or tip.percent is None or self.mouse is None:
            return False
        plot = self._plot()
        y = plot.bottom() - plot.height() * min(max(tip.percent, 0.0), 100.0) / 100
        return abs(y - self.mouse.y()) <= HOVER_TOLERANCE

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
        today = vm.now.astimezone().date()
        for at, label in vm.ticks:
            box = QRectF(x_of(at) - 24, plot.bottom() + 4, 48, _BOTTOM - 4)
            if box.left() >= 0 and box.right() <= self.width():
                align = Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop
                self._date(p, box, align, label, at.astimezone().date() == today)
        p.setPen(QPen(secondary, 1, Qt.PenStyle.DashLine))
        p.drawLine(point(vm.start, 0), point(vm.end, 100))

        p.setPen(QPen(accent, HOVER_PACE_WIDTH if self.on_line() else 2))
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
        ratio = self.hover_ratio()
        tip = pace_at(vm, ratio) if ratio is not None else None
        if tip is not None:
            self._cursor(p, plot, x_of(tip.at))
            self._dot(p, point(tip.at, tip.even), secondary)
            if tip.percent is not None:
                self._dot(p, point(tip.at, tip.percent), accent)
        p.end()


class _DayGrid(_Chart):
    """8 天 × 24 小時的格子：左邊日期、下面小時、右邊（熱力圖）當天合計；滑鼠停留顯示說明。"""

    _GRID_LEFT = 44
    _GRID_RIGHT = 44
    _GRID_TOP = 4
    _GRID_BOTTOM = 18

    def __init__(self, palette: DialogPalette, empty_text: str, lang: Lang) -> None:
        super().__init__(palette, empty_text, HEAT_HEIGHT)
        self._lang = lang
        self.setMouseTracking(True)

    def set_empty_text(self, text: str) -> None:
        self._empty_text = text
        self.update()

    def _plot(self) -> QRectF:
        return QRectF(
            self._GRID_LEFT,
            self._GRID_TOP,
            self.width() - self._GRID_LEFT - self._GRID_RIGHT,
            self.height() - self._GRID_TOP - self._GRID_BOTTOM,
        )

    def _rows(self, p: QPainter, plot: QRectF, days: tuple[str, ...]) -> float:
        """畫日期與小時刻度，回傳每列高度。"""
        row_h = plot.height() / max(len(days), 1)
        p.setPen(QColor(self._palette.text_secondary))
        for row, day in enumerate(days):
            box = QRectF(0, plot.top() + row * row_h, self._GRID_LEFT - 6, row_h)
            self._date(p, box, _RIGHT_MIDDLE, day, row == len(days) - 1)  # 最後一列是今天
        for hour in (0, 6, 12, 18, 24):
            x = plot.left() + plot.width() * hour / 24
            box = QRectF(x - 14, plot.bottom() + 2, 28, self._GRID_BOTTOM - 2)
            p.drawText(box, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, str(hour))
        return row_h

    def cell_at(self, pos: QPointF, rows: int) -> tuple[int, float] | None:
        """滑鼠位置 → (列, 小時 0–24)；格子外 None。"""
        plot = self._plot()
        if not plot.contains(pos) or rows <= 0:
            return None
        row = min(int((pos.y() - plot.top()) / (plot.height() / rows)), rows - 1)
        return row, (pos.x() - plot.left()) / plot.width() * 24

    def tip_at(self, pos: QPointF) -> str | None:
        raise NotImplementedError

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt 的命名
        tip = self.tip_at(event.position())
        if tip:
            QToolTip.showText(event.globalPosition().toPoint(), tip, self)
        else:
            QToolTip.hideText()


class HeatChart(_DayGrid):
    """每小時的長週期增量（越深用越多）、被擋時間（格子底部紅線）、當天合計。"""

    def __init__(self, palette: DialogPalette, empty_text: str, lang: Lang) -> None:
        super().__init__(palette, empty_text, lang)
        self.vm: HeatVM | None = None

    def set_vm(self, vm: HeatVM | None) -> None:
        self.vm = vm
        self.update()

    def tip_at(self, pos: QPointF) -> str | None:
        vm = self.vm
        cell = self.cell_at(pos, len(vm.days)) if vm else None
        if vm is None or cell is None or vm.empty:
            return None
        row, hour_f = cell
        hour = min(int(hour_f), 23)
        text = t(
            self._lang,
            "usage_heat_tip",
            day=vm.days[row],
            hour=f"{hour:02d}",
            next=f"{hour + 1:02d}",
            percent=percent_text(vm.cells[row][hour]),
        )
        if vm.blocked[row][hour]:
            text += " · " + t(self._lang, "usage_heat_tip_blocked", minutes=vm.blocked[row][hour])
        return text

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 - Qt 的命名
        p = self._begin()
        plot = self._plot()
        vm = self.vm
        if vm is None or vm.empty:
            self._empty(p, plot)
            p.end()
            return
        row_h = self._rows(p, plot, vm.days)
        cell_w = plot.width() / 24
        levels = dialog_levels(self._palette)
        accent = QColor(self._palette.accent)
        crit = QColor(levels.level_color(Level.CRIT))
        idle = QColor(self._palette.heat_idle)
        p.setPen(Qt.PenStyle.NoPen)
        for row, values in enumerate(vm.cells):
            top = plot.top() + row * row_h
            for hour, value in enumerate(values):
                rect = QRectF(plot.left() + hour * cell_w + 1, top + 1, cell_w - 2, row_h - 2)
                color = idle
                if value > 0:
                    color = QColor(accent)
                    ratio = min(value / vm.scale_max, 1.0)
                    color.setAlpha(round(HEAT_MIN_ALPHA + (255 - HEAT_MIN_ALPHA) * ratio))
                p.fillRect(rect, color)
                minutes = vm.blocked[row][hour]
                if minutes:
                    p.fillRect(
                        QRectF(rect.left(), rect.bottom() - 2, rect.width() * minutes / 60, 2),
                        crit,
                    )
        warn = QColor(levels.level_color(Level.WARN))
        for row, total in enumerate(vm.day_totals):
            p.setPen(warn if total > vm.daily_budget else QColor(self._palette.text_secondary))
            box = QRectF(plot.right() + 4, plot.top() + row * row_h, self._GRID_RIGHT - 4, row_h)
            p.drawText(box, _LEFT_MIDDLE, percent_text(total))
        p.end()


class WindowCalendarChart(_DayGrid):
    """每個 5h 視窗：灰框（開始到結束），框內依 5h % 畫階梯色塊（綠／黃／紅）。"""

    def __init__(self, palette: DialogPalette, empty_text: str, lang: Lang) -> None:
        super().__init__(palette, empty_text, lang)
        self.vm: CalendarVM | None = None

    def set_vm(self, vm: CalendarVM | None) -> None:
        self.vm = vm
        self.update()

    def tip_at(self, pos: QPointF) -> str | None:
        vm = self.vm
        cell = self.cell_at(pos, len(vm.days)) if vm else None
        if vm is None or cell is None:
            return None
        row, hour = cell
        return next((b.tip for b in vm.bars if b.row == row and b.start <= hour < b.end), None)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 - Qt 的命名
        p = self._begin()
        plot = self._plot()
        vm = self.vm
        if vm is None or not vm.bars:
            self._empty(p, plot)
            p.end()
            return
        row_h = self._rows(p, plot, vm.days)
        levels = dialog_levels(self._palette)

        def x_of(hour: float) -> float:
            return plot.left() + plot.width() * min(max(hour, 0.0), 24.0) / 24

        for bar in vm.bars:
            top = plot.top() + bar.row * row_h + 1
            inner = row_h - 2
            p.setPen(Qt.PenStyle.NoPen)
            ends = [h for h, _ in bar.steps[1:]] + [bar.end]
            # 跨午夜、午夜前還沒有紀錄的那段沒有數值（ends 會多一個），只畫灰框
            for (start, percent), end in zip(bar.steps, ends, strict=False):
                height = inner * min(max(percent, 0.0), 100.0) / 100
                rect = QRectF(x_of(start), top + inner - height, x_of(end) - x_of(start), height)
                # 對齊像素：相鄰色塊之間才不會有反鋸齒造成的細縫
                p.fillRect(rect.toAlignedRect(), QColor(levels.level_color(level_of(percent))))
            p.setPen(QPen(QColor(self._palette.text_secondary), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(QRectF(x_of(bar.start), top, x_of(bar.end) - x_of(bar.start), inner))
        p.end()


class OverlayChart(_LineChart):
    """本期與前幾期的實際累積用量疊在一起（橫軸是這期過了多久）；100% 上限與平均配速虛線。"""

    def __init__(self, palette: DialogPalette, empty_text: str, lang: Lang) -> None:
        super().__init__(palette, empty_text, OVERLAY_HEIGHT)
        self._lang = lang
        self.vm: OverlayVM | None = None

    def set_vm(self, vm: OverlayVM | None) -> None:
        self.vm = vm
        self.update()

    def _y(self, plot: QRectF, percent: float) -> float:
        y_max = self.vm.y_max if self.vm is not None else 0
        if y_max <= 0:
            return plot.bottom()
        return plot.bottom() - plot.height() * min(max(percent, 0.0), y_max) / y_max

    def hover(self) -> tuple[OverlayTip, int | None] | None:
        """游標時間點各期的值，和亮起的那條線（游標附近最近的；沒有 None）。"""
        ratio = self.hover_ratio()
        tip = overlay_at(self.vm, ratio) if self.vm is not None and ratio is not None else None
        if tip is None or self.mouse is None:
            return None
        plot = self._plot()
        ys = [None if v is None else self._y(plot, v) for v in tip.values]
        return tip, nearest_line(ys, self.mouse.y(), HOVER_TOLERANCE)

    def tip_text(self) -> str | None:
        hover = self.hover()
        if hover is None or self.vm is None:
            return None
        tip, selected = hover
        text = overlay_tip_text(self.vm, tip, selected, self._lang)
        if selected is None:
            return text
        # 富文字：「▶」那一行用亮起那條線的顏色加粗，一眼對得上圖上的線
        current = self.vm.lines[selected].current
        color = self._palette.accent if current else HOVER_HIGHLIGHT
        rows = [
            f"<b style='color:{color}'>{html.escape(row)}</b>"
            if row.startswith("▶")
            else html.escape(row)
            for row in text.splitlines()
        ]
        return "<p style='white-space:pre'>" + "<br>".join(rows) + "</p>"

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 - Qt 的命名
        p = self._begin()
        plot = self._plot()
        vm = self.vm
        if vm is None or not vm.lines or vm.length_hours <= 0 or vm.y_max <= 0:
            self._empty(p, plot)
            p.end()
            return

        def point(hours: float, percent: float) -> QPointF:
            x = plot.left() + plot.width() * min(max(hours / vm.length_hours, 0.0), 1.0)
            y = plot.bottom() - plot.height() * min(max(percent, 0.0), vm.y_max) / vm.y_max
            return QPointF(x, y)

        secondary = QColor(self._palette.text_secondary)
        for value in range(0, int(vm.y_max) + 1, 50):
            y = point(0, value).y()
            p.setPen(QPen(QColor(self._palette.card_border), 1))
            p.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            p.setPen(secondary)
            p.drawText(QRectF(0, y - 8, _LEFT - 6, 16), _RIGHT_MIDDLE, f"{value}%")
        p.setPen(QPen(secondary, 1, Qt.PenStyle.DashLine))
        p.drawLine(point(0, 0), point(vm.length_hours, 100))
        limit = point(0, 100)
        p.drawLine(limit, QPointF(plot.right(), limit.y()))
        p.setPen(secondary)
        label = t(self._lang, "usage_overlay_limit")
        p.drawText(QRectF(plot.left() + 4, limit.y() - 16, 80, 14), _LEFT_MIDDLE, label)

        hover = self.hover()
        selected = hover[1] if hover is not None else None
        past = [i for i, line in enumerate(vm.lines) if not line.current]
        alphas = dict(zip(past, OVERLAY_PAST_ALPHAS[-len(past) :] if past else (), strict=False))
        styles: dict[int, tuple[QColor, float]] = {}
        for i, line in enumerate(vm.lines):
            if line.current:
                color, width = QColor(self._palette.accent), 2.5
            else:
                color, width = QColor(secondary), 1.2
                color.setAlpha(alphas.get(i, OVERLAY_PAST_ALPHAS[0]))
            if i == selected:
                if line.current:
                    width = HOVER_CURRENT_WIDTH
                else:
                    color, width = QColor(HOVER_HIGHLIGHT), HOVER_PAST_WIDTH
            elif selected is not None:
                color.setAlpha(min(color.alpha(), HOVER_DIM_ALPHA))
            styles[i] = (color, width)
        # 舊的在前、本期在後；亮起的那條最後畫，壓在最上層
        order = sorted(range(len(vm.lines)), key=lambda i: (i == selected, vm.lines[i].current))
        for i in order:
            line = vm.lines[i]
            color, width = styles[i]
            self._line(p, [point(*xy) for xy in line.points], color, width, line.points[-1][1])
        if hover is not None:
            tip = hover[0]
            self._cursor(p, plot, point(tip.hours, 0).x())
            for i, value in enumerate(tip.values):
                if value is not None:
                    self._dot(p, point(tip.hours, value), styles[i][0])
        p.end()

    def _line(
        self, p: QPainter, points: list[QPointF], color: QColor, width: float, last: float
    ) -> None:
        """一期的線，線尾標百分比（擠到圖外時往內縮）。"""
        if not points:
            return
        p.setPen(QPen(color, width))
        if len(points) == 1:
            p.setBrush(color)
            p.drawEllipse(points[0], 2.5, 2.5)
            p.setBrush(Qt.BrushStyle.NoBrush)
        else:
            p.drawPolyline(points)
        end = points[-1]
        box = QRectF(min(end.x() + 4, self.width() - 40), end.y() - 8, 40, 16)
        p.drawText(box, _LEFT_MIDDLE, percent_text(last))
