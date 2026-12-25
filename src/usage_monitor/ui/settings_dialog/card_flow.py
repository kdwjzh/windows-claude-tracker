"""用量頁換順序時，卡片像液體一樣流到新的位置（只有玻璃樣式，ADR 0013）。

真正的卡片馬上就位；這個元件蓋在它們上面，用卡片的截圖演到結束。卡片很大，每一格重畫
真的卡片（圖表）會不順。
"""

from __future__ import annotations

import time
from collections.abc import Mapping, Sequence

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPixmap,
    QPolygonF,
    QRegion,
)
from PySide6.QtWidgets import QWidget

from usage_monitor.ui import theme
from usage_monitor.ui.settings_dialog.glass_panes import SKIP_FLAG, paint_glass
from usage_monitor.ui.widget.liquid import Edges, pour_step

_CORNER, _SIDE = 7, 8
"""每個角、每一邊用幾個點；太多的話一格畫不完。"""


def _smooth(t: float) -> float:
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def _drop(r: QRectF, radius: float, bow: float) -> QPolygonF:
    """四邊往外鼓的圓角矩形：最寬的地方剛好是 `r`，角往內縮 `bow`。"""
    i = r.adjusted(bow, bow, -bow, -bow)
    c = min(radius, i.width() / 2, i.height() / 2)
    flat_x, flat_y = i.width() - 2 * c, i.height() - 2 * c
    # 角的控制點順著兩邊的弧度走，接起來才不會有折角
    dx, dy = 4 * bow * c / max(flat_y, 1), 4 * bow * c / max(flat_x, 1)
    quarter: list[tuple[float, float]] = []  # 左上角＋上邊，座標從 i 的左上角算
    for k in range(_CORNER):
        t = k / _CORNER
        quarter.append((2 * t * (1 - t) * dx + t * t * c, (1 - t) ** 2 * c + 2 * t * (1 - t) * dy))
    top = [(c + flat_x * k / _SIDE, -4 * bow * k * (_SIDE - k) / _SIDE**2) for k in range(_SIDE)]
    side = [(-4 * bow * k * (_SIDE - k) / _SIDE**2, c + flat_y * k / _SIDE) for k in range(_SIDE)]
    w, h = i.width(), i.height()
    points = quarter + top
    points += [(w - x, y) for x, y in reversed(quarter[1:])] + [(w - x, y) for x, y in side]
    points += [(w - x, h - y) for x, y in quarter] + [(w - x, h - y) for x, y in top]
    points += [(x, h - y) for x, y in reversed(quarter[1:])]
    points += [(x, h - y) for x, y in side]
    return QPolygonF([QPointF(i.left() + x, i.top() + y) for x, y in points])


def melt(rects: Sequence[QRectF], strength: float) -> tuple[QPainterPath, float]:
    """卡片融在一起的形狀，每邊多長了一圈：(形狀, 多長了多少)。

    畫的時候再把多的那一圈擦掉，靠近的卡片就會黏住、凹角變圓。
    """
    reach, bow = theme.CARD_MERGE * strength, theme.CARD_BOW * strength
    radius = theme.PANE_RADIUS + (theme.CARD_ROUND - theme.PANE_RADIUS) * strength
    grown = QPainterPath()
    for r in rects:
        drop = QPainterPath()
        drop.addPolygon(_drop(r.adjusted(-reach, -reach, reach, reach), radius + reach, bow))
        drop.closeSubpath()
        grown = grown.united(drop)
    return grown, reach


def _over(below: QColor, top: QColor) -> QColor:
    """`below` 上面疊一層 `top` 之後的顏色。"""
    a, b = top.alphaF(), below.alphaF() * (1 - top.alphaF())
    return QColor.fromRgbF(
        (top.redF() * a + below.redF() * b) / (a + b),
        (top.greenF() * a + below.greenF() * b) / (a + b),
        (top.blueF() * a + below.blueF() * b) / (a + b),
        a + b,
    )


def _white(alpha: float) -> QColor:
    return QColor.fromRgbF(1, 1, 1, alpha)


class CardFlow(QWidget):
    """蓋滿整個用量格子；`cards`：目前順序的（監控對象代碼, 卡片），已經在新的位置。"""

    def __init__(
        self,
        parent: QWidget,
        cards: Sequence[tuple[str, QWidget]],
        before: Mapping[str, QRect],
        background: QColor,
    ) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)  # 下面真的卡片不用跟著重畫
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._background = background
        self._cards = dict(cards)
        self._now: dict[str, tuple[Edges, Edges]] = {}
        self._speed: dict[str, tuple[Edges, Edges]] = {}
        far: dict[str, tuple[int, int]] = {}
        was = list(before)
        for i, (pid, card) in enumerate(cards):
            # 從舊的位置開始，但用新的高度：換了一列，高度可能不一樣
            start = QRect(before[pid].topLeft(), card.size())
            self._now[pid] = self._edges(start)
            self._speed[pid] = ((0, 0), (0, 0))
            distance = (start.topLeft() - card.pos()).manhattanLength()
            far[pid] = (abs(i - was.index(pid)), distance)
        self._order = sorted(self._cards, key=lambda p: far[p])
        """由下往上畫：跳過最多張的（使用者移的那一張）在最上面。"""
        view = parent.visibleRegion().boundingRect()
        self._pictures = {
            pid: self._picture(card)
            for pid, card in cards
            if view.intersects(QRect(before[pid].topLeft(), card.size()).united(card.geometry()))
        }
        self.finished = False
        self._age = 0.0
        self._ticked = time.perf_counter()
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._tick)
        self.setGeometry(parent.rect())
        self.show()
        self.raise_()
        # 不能用 self.screen()：這個元件刪掉時，Python 這邊的 QScreen 會跟著失效
        self._timer.start(max(4, int(1000 / max(parent.screen().refreshRate(), 30))))

    @staticmethod
    def _edges(r: QRect) -> tuple[Edges, Edges]:
        return (r.x(), r.x() + r.width()), (r.y(), r.y() + r.height())

    def _picture(self, card: QWidget) -> QPixmap:
        """卡片的內容，不含底下那塊玻璃。"""
        ratio = self.devicePixelRatioF()
        picture = QPixmap(card.size() * ratio)
        picture.setDevicePixelRatio(ratio)
        picture.fill(Qt.GlobalColor.transparent)
        card.setProperty(SKIP_FLAG, True)
        card.render(picture, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
        card.setProperty(SKIP_FLAG, False)
        return picture

    def rect_of(self, pid: str) -> QRectF:
        (left, right), (top, bottom) = self._now[pid]
        return QRectF(left, top, right - left, bottom - top)

    def _tick(self) -> None:
        now = time.perf_counter()
        # 圖表重畫會卡住一下；照實際時間算的話，動畫會在卡住時就播完
        self.advance(min(now - self._ticked, theme.NAV_MAX_STEP))
        self._ticked = now

    def advance(self, seconds: float) -> None:
        self._age += seconds
        moving = False
        for pid, card in self._cards.items():
            ends = self._edges(card.geometry())
            x, y = (
                pour_step(at, v, end, seconds, theme.CARD_POUR)
                for at, v, end in zip(self._now[pid], self._speed[pid], ends, strict=True)
            )
            self._now[pid], self._speed[pid] = (x[0], y[0]), (x[1], y[1])
            moving = moving or self._now[pid] != ends
        if moving:
            self.update()
        else:
            self.stop()

    def stop(self) -> None:
        self.finished = True
        self._timer.stop()
        self.hide()
        self.deleteLater()

    @property
    def strength(self) -> float:
        """多像液體（0–1）：開始時融化，快到的時候變回一張一張的卡片。"""
        left = max(
            abs(a - b)
            for pid, card in self._cards.items()
            for at, end in zip(self._now[pid], self._edges(card.geometry()), strict=True)
            for a, b in zip(at, end, strict=True)
        )
        return min(_smooth(self._age / 0.15), _smooth(left / theme.CARD_SPLIT))

    def shown(self) -> dict[str, float]:
        """內容多清楚（0–1）：被上面看得見的卡片蓋到就淡掉，字才不會疊在一起。"""
        seen: dict[str, float] = {}
        for pid in reversed(self._order):
            mine, covered = self.rect_of(pid), 0.0
            for other, clear in seen.items():
                both = mine.intersected(self.rect_of(other))
                part = both.width() * both.height() / (mine.width() * mine.height())
                covered = max(covered, part * clear)
            seen[pid] = 1 - _smooth(covered / theme.CARD_COVERED)
        return seen

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 - Qt 的命名
        p = QPainter(self)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        p.fillRect(event.rect(), self._background)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        strength = self.strength
        rects = [self.rect_of(pid).adjusted(1, 1, -1, -1) for pid in self._order]
        self._paint_glass(p, rects, strength)
        if strength < 1:
            p.setOpacity(1 - strength)
            for r in rects:
                paint_glass(p, r, theme.PANE_CARD)
        shown = self.shown()
        for pid in self._order:
            if pid in self._pictures:
                p.setOpacity(shown[pid])
                end, r = self._cards[pid].geometry(), self.rect_of(pid)
                at = QPointF(end.topLeft()) + r.center() - QRectF(end).center()
                p.drawPixmap(at, self._pictures[pid])
        p.end()

    def _paint_glass(self, p: QPainter, rects: Sequence[QRectF], strength: float) -> None:
        """融在一起的玻璃。直接換掉顏色，不疊上去：多長的那一圈才擦得乾淨。

        不用 QPainterPath 算縮回來的形狀：那樣一格要 0.1 秒（2026-12-26 量到）。
        """
        path, reach = melt(rects, strength)
        base = _over(self._background, QColor(theme.DIALOG_GLASS.card))
        box = path.boundingRect()
        fill = QLinearGradient(box.topLeft(), box.bottomLeft())
        for at, white in theme.PANE_FILL:
            fill.setColorAt(at, _over(base, _white(white * theme.PANE_CARD * strength)))
        p.save()
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        p.fillPath(path, fill)
        p.setClipPath(path)
        for width, white in theme.CARD_EDGE:
            p.strokePath(
                path, self._pen(_over(base, _white(white * strength)), 2 * (reach + width))
            )
        p.setClipping(False)
        p.strokePath(path, self._pen(self._background, 2 * reach))
        p.restore()

    @staticmethod
    def _pen(color: QColor, width: float) -> QPen:
        return QPen(
            color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap, Qt.PenJoinStyle.RoundJoin
        )
