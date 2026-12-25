"""用量頁換順序時，卡片像液體一樣流到新的位置（只有玻璃樣式，ADR 0013）。

跟小工具的欄一樣：靠近時縮小、一上一下錯身，再長回原本的大小。沒動的卡片不參與，
完全照原樣。真正的卡片馬上就位；這個元件蓋在它們上面，用卡片的截圖演到結束。卡片很大，每一格重畫
真的卡片（圖表）會不順。
"""

from __future__ import annotations

import math
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QBrush,
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPixmap,
    QPolygonF,
    QRegion,
    QTransform,
)
from PySide6.QtWidgets import QWidget

from usage_monitor.ui import theme
from usage_monitor.ui.settings_dialog.glass_panes import SKIP_FLAG, paint_glass
from usage_monitor.ui.widget.liquid import Edges, pour_step

_CORNER, _SIDE = 7, 8
"""每個角、每一邊用幾個點；太多的話一格畫不完。"""
_BEYOND = 30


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


@dataclass
class _Drop:
    """一張正在流動的卡片。只演看得到的那一段：卡片比視窗高，整張縮小的話會跑出畫面。"""

    x: Edges
    y: Edges
    offset: float
    """卡片頂端在這一段上面多遠（負的）。"""
    far: float = 0.0
    """這一次總共要走多遠。"""
    side: tuple[float, float] = (0, 0)
    """錯身時往哪一邊讓。"""
    speed_x: Edges = (0, 0)
    speed_y: Edges = (0, 0)
    near: float = 0.0
    """跟交錯的卡片靠多近（0–1）：越近越小、讓得越開。"""
    shift: tuple[float, float] = (0, 0)

    @property
    def center(self) -> tuple[float, float]:
        return sum(self.x) / 2, sum(self.y) / 2

    @property
    def scale(self) -> float:
        return 1 - (1 - theme.CARD_SMALL) * self.near

    def rect(self) -> QRectF:
        """現在畫在哪裡、多大（含拉長的部分）。"""
        cx, cy = self.center
        w, h = (self.x[1] - self.x[0]) * self.scale, (self.y[1] - self.y[0]) * self.scale
        return QRectF(cx + self.shift[0] - w / 2, cy + self.shift[1] - h / 2, w, h)


class CardFlow(QWidget):
    """蓋滿整個用量格子；`cards`：目前順序的（監控對象代碼, 卡片），已經在新的位置。
    `before`：換之前的位置；`view`：捲動區現在看得到哪裡；`previous`：上一次還沒流完，就從它現在的樣子繼續。"""

    def __init__(
        self,
        parent: QWidget,
        cards: Sequence[tuple[str, QWidget]],
        before: Mapping[str, QRect],
        background: QColor,
        view: QRect,
        previous: CardFlow | None = None,
    ) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)  # 下面真的卡片不用跟著重畫
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._background = background
        self._cards = dict(cards)
        self._view = view.adjusted(0, -_BEYOND, 0, _BEYOND)
        self.drops: dict[str, _Drop] = {}
        """正在移動的卡片。"""
        still: list[tuple[str, QWidget]] = []
        self._pictures: dict[str, tuple[QPixmap, QPixmap]] = {}
        far: dict[str, tuple[int, float]] = {}
        was = list(before)
        crossing: int | None = None
        for i, (pid, card) in enumerate(cards):
            # 從舊的位置開始，但用新的高度：換了一列，高度可能不一樣
            start = QRect(before[pid].topLeft(), card.size())
            going = previous.drops.get(pid) if previous else None
            if (
                going is None
                and not self._view.intersects(start)
                and not self._view.intersects(card.geometry())
            ):
                continue  # 從頭到尾都看不到
            if going is None and start.topLeft() == card.pos():
                still.append((pid, card))
                continue
            drop = going or self._slice(start)
            end = self._slice(card.geometry())
            dx, dy = (e - n for e, n in zip(end.center, drop.center, strict=True))
            drop.side, drop.far = (0, 0), math.hypot(dx, dy)
            if abs(dx) + abs(dy) > 1:
                # 都靠自己的右手邊走，對向的兩張就會一上一下（上下交換時一左一右）
                rows = abs(dy) > abs(dx) or start.y() != card.y()
                drop.side = (-math.copysign(1, dy), 0) if rows else (0, math.copysign(1, dx))
                if rows:
                    crossing = max(start.y(), card.y())
            self.drops[pid] = drop
            far[pid] = (abs(i - was.index(pid)), abs(dx) + abs(dy))
            self._pictures[pid] = self._picture(card)
        if crossing is not None:
            # 有卡片換列：同一列裡移動的讓到另外半邊
            away = 1 if crossing <= view.center().y() - view.height() / 2 else -1
            for drop in self.drops.values():
                if drop.side[1]:
                    drop.side = (0, away)
        self._still = [self._slice(card.geometry()) for _, card in still]
        self._order = sorted(self.drops, key=lambda p: far[p])
        """由下往上畫：跳過最多張的（使用者移的那一張）在最上面。"""
        self.finished = False
        self._age = 0.0
        self._ticked = time.perf_counter()
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._tick)
        self.setGeometry(parent.rect())
        self._behind = self._backdrop([card for _, card in still])
        self.show()
        self.raise_()
        # 不能用 self.screen()：這個元件刪掉時，Python 這邊的 QScreen 會跟著失效
        self._timer.start(max(4, int(1000 / max(parent.screen().refreshRate(), 30))))

    def _slice(self, card: QRect) -> _Drop:
        """卡片看得到的那一段（上下多留 _BEYOND，邊緣才不會突然出現在畫面裡）。"""
        height = min(card.height(), self._view.height())
        lowest = card.y() + card.height() - height
        top = min(max(self._view.y(), card.y()), lowest)
        shown = top
        # 看不到的放在畫面邊緣外就好；照真的距離的話，中間會有一段畫面是空的
        if card.y() > self._view.bottom():
            top = self._view.bottom()
        elif card.bottom() < self._view.top():
            top = self._view.top() - height
        return _Drop((card.x(), card.x() + card.width()), (top, top + height), card.y() - shown)

    def _backdrop(self, still: Sequence[QWidget]) -> QPixmap:
        """移動的卡片後面：底色和沒動的卡片（整張照原樣，含玻璃）。只有看得到的範圍。"""
        ratio = self.devicePixelRatioF()
        behind = QPixmap(self._view.size() * ratio)
        behind.setDevicePixelRatio(ratio)
        behind.fill(self._background)
        for card in still:
            picture = QPixmap(card.size() * ratio)
            picture.setDevicePixelRatio(ratio)
            picture.fill(Qt.GlobalColor.transparent)
            card.render(picture, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
            p = QPainter(behind)
            p.drawPixmap(card.pos() - self._view.topLeft(), picture)
            p.end()
        return behind

    def _picture(self, card: QWidget) -> tuple[QPixmap, QPixmap]:
        """卡片的內容，不含底下那塊玻璃：(原寸, 一半大小；縮小時用，才清楚又快)。"""
        ratio = self.devicePixelRatioF()
        picture = QPixmap(card.size() * ratio)
        picture.setDevicePixelRatio(ratio)
        picture.fill(Qt.GlobalColor.transparent)
        card.setProperty(SKIP_FLAG, True)
        card.render(picture, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
        card.setProperty(SKIP_FLAG, False)
        half = picture.scaled(
            picture.size() / 2,
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        half.setDevicePixelRatio(ratio / 2)
        return picture, half

    def _tick(self) -> None:
        now = time.perf_counter()
        # 圖表重畫會卡住一下；照實際時間算的話，動畫會在卡住時就播完
        self.advance(min(now - self._ticked, theme.NAV_MAX_STEP))
        self._ticked = now

    def advance(self, seconds: float) -> None:
        self._age += seconds
        moving = False
        ends = {pid: self._slice(self._cards[pid].geometry()) for pid in self.drops}
        run = seconds * _smooth(0.2 + self._age / 0.35)  # 先縮小再走，不然還沒讓開就撞上
        for pid, drop in self.drops.items():
            end = ends[pid]
            left = math.dist(drop.center, end.center)
            drop.x, drop.speed_x = pour_step(drop.x, drop.speed_x, end.x, run, theme.CARD_POUR)
            drop.y, drop.speed_y = pour_step(drop.y, drop.speed_y, end.y, run, theme.CARD_POUR)
            part = 1 - math.dist(drop.center, end.center) / left if left > 1 else 1
            drop.offset += (end.offset - drop.offset) * min(1.0, max(0.0, part))
            moving = moving or (drop.x, drop.y) != (end.x, end.y)
        ease = 1 - math.exp(-theme.CARD_EASE * seconds)
        for pid, drop in self.drops.items():
            # 走了多少（0–1）。快到的時候一定放開：停在畫面外的卡片會疊在同一個地方
            left = math.dist(drop.center, ends[pid].center) / drop.far if drop.far > 1 else 0.0
            near = self._near(pid) * _smooth(left / 0.15)
            # 拉進畫面、再放開都要慢慢來，不然會衝一下
            middle = _smooth(left / 0.6) * _smooth((1 - left) / 0.6)
            room = (
                drop.side[0] * near * theme.CARD_LANE * (ends[pid].x[1] - ends[pid].x[0]),
                drop.side[1] * near * theme.CARD_LANE * (ends[pid].y[1] - ends[pid].y[0]),
            )
            # 錯身時整張留在看得到的範圍裡
            half = (drop.y[1] - drop.y[0]) * drop.scale / 2
            top, bottom = self._view.y() + _BEYOND + half, self._view.bottom() - _BEYOND - half
            if top < bottom:
                y = drop.center[1] + room[1]
                room = (room[0], room[1] + (min(max(y, top), bottom) - y) * near * middle)
            drop.near += (near - drop.near) * ease
            drop.shift = (
                drop.shift[0] + (room[0] - drop.shift[0]) * ease,
                drop.shift[1] + (room[1] - drop.shift[1]) * ease,
            )
            moving = moving or drop.near > 0.002
        if moving:
            self.update()
        else:
            self.stop()

    def _near(self, pid: str) -> float:
        """照原本的大小，跟別的卡片疊到多少（0–1）；疊到三分之一就算最近。"""
        mine, closest = self.drops[pid], 0.0
        others = [drop for other, drop in self.drops.items() if other != pid]
        for drop in [*others, *self._still]:
            deep = 1.0
            for a, b in ((mine.x, drop.x), (mine.y, drop.y)):
                need = (a[1] - a[0] + b[1] - b[0]) / 2
                deep = min(deep, (need - abs(sum(a) - sum(b)) / 2) / (need / 2))
            closest = max(closest, _smooth(deep * 1.5))
        return closest

    def stop(self) -> None:
        self.finished = True
        self._timer.stop()
        self.hide()
        self.deleteLater()

    @property
    def strength(self) -> float:
        """多像液體（0–1）：開始時融化，快到的時候變回一張一張的卡片。"""
        left = max(
            math.dist(drop.center, self._slice(self._cards[pid].geometry()).center)
            for pid, drop in self.drops.items()
        )
        return min(_smooth(self._age / 0.15), _smooth(left / theme.CARD_SPLIT))

    def shown(self) -> dict[str, float]:
        """內容多清楚（0–1）。平常錯身時不會疊到；好幾張同時換位置、還是疊到的話，
        被上面看得見的卡片蓋住的就淡掉。"""
        seen: dict[str, float] = {}
        for pid in reversed(self._order):
            mine, covered = self.drops[pid].rect(), 0.0
            for other, clear in seen.items():
                above = self.drops[other].rect()
                both = mine.intersected(above)
                # 跟小的那張比：小張蓋在大張上面，字一樣會疊在一起
                least = min(mine.width() * mine.height(), above.width() * above.height())
                part = both.width() * both.height() / least
                covered = max(covered, part * clear)
            seen[pid] = 1 - _smooth(covered / theme.CARD_COVERED)
        return seen

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 - Qt 的命名
        p = QPainter(self)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        p.fillRect(event.rect(), self._background)
        p.drawPixmap(self._view.topLeft(), self._behind)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        if not self.drops:
            p.end()
            return
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        strength = self.strength
        rects = [self.drops[pid].rect().adjusted(1, 1, -1, -1) for pid in self._order]
        self._paint_glass(p, rects, strength)
        if strength < 1:
            p.setOpacity(1 - strength)
            for r in rects:
                paint_glass(p, r, theme.PANE_CARD)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        shown = self.shown()
        for pid in self._order:
            if pid not in self._pictures:
                continue
            drop, scale = self.drops[pid], self.drops[pid].scale
            r = drop.rect()
            picture, half = self._pictures[pid]
            size = self._cards[pid].size()
            height = min(size.height(), self._view.height())
            p.save()
            p.setOpacity(shown[pid])
            p.setClipRect(r.adjusted(0, 3, 0, -3))
            p.translate(r.center())
            p.scale(scale, scale)
            p.drawPixmap(
                QPointF(-size.width() / 2, drop.offset - height / 2),
                half if scale < 0.75 else picture,
            )
            p.restore()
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
        # 擦掉的地方要露出後面沒動的卡片，不是一圈底色
        behind = QBrush(self._behind)
        ratio, at = self._behind.devicePixelRatio(), self._view.topLeft()
        behind.setTransform(QTransform(1 / ratio, 0, 0, 1 / ratio, at.x(), at.y()))
        p.strokePath(path, self._pen(behind, 2 * reach))
        p.restore()

    @staticmethod
    def _pen(color: QColor | QBrush, width: float) -> QPen:
        return QPen(
            QBrush(color),
            width,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.FlatCap,
            Qt.PenJoinStyle.RoundJoin,
        )
