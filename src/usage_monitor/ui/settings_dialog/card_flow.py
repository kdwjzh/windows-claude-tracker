"""用量頁換順序時，卡片水平滑到新的位置（只有玻璃樣式，ADR 0013）。

只左右移動，大小和形狀都不變：同一列的直接滑過去；換到另一列的，從這一列的旁邊滑出去、
從另一列的旁邊滑進來。交錯時一張從另一張上面過去，沒動的卡片不受影響。

真正的卡片馬上就位；這個元件蓋在它們上面，用卡片的截圖演到結束。卡片很大，每一格重畫
真的卡片（圖表）會不順。
"""

from __future__ import annotations

import math
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPaintEvent, QPixmap, QRegion
from PySide6.QtWidgets import QWidget

from usage_monitor.ui import theme
from usage_monitor.ui.widget.painter import rounded


@dataclass
class Slide:
    """一張正在滑動的卡片，左上角在 `pos`（`grid` 的座標）。"""

    pos: tuple[float, float]
    end: tuple[float, float]
    speed: tuple[float, float] = (0, 0)

    def step(self, seconds: float) -> None:
        """追上終點、不衝過頭（臨界阻尼彈簧）；中途換終點也接得起來。"""
        k = theme.CARD_SLIDE
        fade = math.exp(-k * seconds)
        moved: list[tuple[float, float]] = []
        for at, end, speed in zip(self.pos, self.end, self.speed, strict=True):
            off = at - end
            push = speed + k * off
            moved.append((end + (off + push * seconds) * fade, (speed - k * push * seconds) * fade))
        self.pos, self.speed = (moved[0][0], moved[1][0]), (moved[0][1], moved[1][1])
        if math.dist(self.pos, self.end) < 0.5:
            self.pos, self.speed = self.end, (0, 0)


def _sides(
    old: Sequence[str], new: Sequence[str], still: set[str], later: set[str]
) -> dict[str, tuple[int, int]]:
    """一列裡離開或進來的卡片走哪一邊（-1 左、1 右）：(離開的, 進來的)；不走的是 0。

    不從沒動的卡片上面過去；兩邊都行的話，整列往同一個方向，像輸送帶。
    """
    out = [i for i, pid in enumerate(old) if pid not in new]
    into = [i for i, pid in enumerate(new) if pid not in old]
    shift = sum(out) - sum(into)
    belt = 1 if shift > 0 or (shift == 0 and out and old[out[0]] in later) else -1

    def side(row: Sequence[str], i: int, tie: int) -> int:
        left = sum(pid in still for pid in row[:i])
        right = sum(pid in still for pid in row[i + 1 :])
        return tie if left == right else (-1 if left < right else 1)

    return {old[i]: (side(old, i, belt), 0) for i in out} | {
        new[i]: (0, side(new, i, -belt)) for i in into
    }


class CardFlow(QWidget):
    """蓋在 `host`（捲動區的整頁）上、跟 `grid` 一樣高：卡片才能滑到頁面邊緣才消失。

    `cards`：目前順序的（監控對象代碼, 卡片），已經在新的位置；`before`：換之前的位置；
    `view`：`grid` 現在看得到哪裡；`previous`：上一次還沒滑完，就從它現在的樣子繼續。
    """

    def __init__(
        self,
        host: QWidget,
        grid: QWidget,
        columns: int,
        cards: Sequence[tuple[str, QWidget]],
        before: Mapping[str, QRect],
        background: QColor,
        view: QRect,
        previous: CardFlow | None = None,
    ) -> None:
        super().__init__(host)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)  # 下面真的卡片不用跟著重畫
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._background = background
        self._cards = dict(cards)
        self._origin = grid.mapTo(host, QPoint()) if grid is not host else QPoint()
        self.setGeometry(0, self._origin.y(), host.width(), grid.height())
        was, now = list(before), [pid for pid, _ in cards]
        still = {pid for pid, card in cards if before[pid].topLeft() == card.pos()}
        later = {pid for pid in now if now.index(pid) > was.index(pid)}
        self.slides: dict[str, Slide] = {}
        """每張卡片；換列的是滑進來的那一張。"""
        self.leaving = list(previous.leaving) if previous else []
        """換列的卡片從原本那一列滑出去的樣子。"""
        for start in range(0, len(now), columns):
            old, new = was[start : start + columns], now[start : start + columns]
            sides = _sides(old, new, still, later)
            for pid in old:
                if side := sides.get(pid, (0, 0))[0]:
                    x, y = before[pid].x(), before[pid].y()
                    self.leaving.append((pid, Slide((x, y), (self._outside(pid, side), y))))
            for pid in new:
                x, y = self._cards[pid].x(), self._cards[pid].y()
                if side := sides.get(pid, (0, 0))[1]:
                    self.slides[pid] = Slide((self._outside(pid, side), y), (x, y))
                else:
                    speed = previous.slides[pid].speed if previous else (0, 0)
                    at = (before[pid].x(), before[pid].y())
                    self.slides[pid] = Slide(at, (x, y), speed)
        self._jump = {pid: abs(now.index(pid) - was.index(pid)) for pid in now}
        self._pictures = {
            pid: self._picture(card)
            for pid, card in cards
            if before[pid].intersects(view)
            or card.geometry().intersects(view)
            or any(pid == p for p, _ in self.leaving)
        }
        self.finished = False
        self._ticked = time.perf_counter()
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._tick)
        self.show()
        self.raise_()
        # 不能用 self.screen()：這個元件刪掉時，Python 這邊的 QScreen 會跟著失效
        self._timer.start(max(4, int(1000 / max(host.screen().refreshRate(), 30))))

    def _outside(self, pid: str, side: int) -> int:
        """頁面旁邊、剛好看不到的地方（`grid` 的座標）。"""
        left = -self._origin.x()
        return left - self._cards[pid].width() if side < 0 else left + self.width()

    def _rect(self, pid: str, slide: Slide) -> QRectF:
        return QRectF(QPointF(*slide.pos), self._cards[pid].size())

    def places(self) -> dict[str, QRect]:
        """每張卡片現在在哪裡。"""
        return {pid: self._rect(pid, slide).toRect() for pid, slide in self.slides.items()}

    def drawn(self) -> list[tuple[str, QRectF]]:
        """由下往上畫的順序：跳過最多張的（使用者移的那一張）在最上面。"""
        slides = [*self.leaving, *self.slides.items()]
        slides.sort(key=lambda s: self._jump[s[0]])
        return [(pid, self._rect(pid, slide)) for pid, slide in slides if pid in self._pictures]

    def _picture(self, card: QWidget) -> QPixmap:
        """整張卡片，跟真的一樣：沒動的看起來才不會變。底下的顏色由 paintEvent 墊。"""
        ratio = self.devicePixelRatioF()
        picture = QPixmap(card.size() * ratio)
        picture.setDevicePixelRatio(ratio)
        picture.fill(Qt.GlobalColor.transparent)
        card.render(picture, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
        return picture

    def _tick(self) -> None:
        now = time.perf_counter()
        # 圖表重畫會卡住一下；照實際時間算的話，動畫會在卡住時就播完
        self.advance(min(now - self._ticked, theme.NAV_MAX_STEP))
        self._ticked = now

    def advance(self, seconds: float) -> None:
        slides = [*self.slides.values(), *(slide for _, slide in self.leaving)]
        for slide in slides:
            slide.step(seconds)
        if all(slide.pos == slide.end for slide in slides):
            self.stop()
        else:
            self.update()

    def stop(self) -> None:
        self.finished = True
        self._timer.stop()
        self.hide()
        self.deleteLater()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 - Qt 的命名
        p = QPainter(self)
        modes, ratio = QPainter.CompositionMode, self.devicePixelRatioF()
        p.setCompositionMode(modes.CompositionMode_Source)
        p.fillRect(event.rect(), self._background)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.translate(self._origin.x(), 0)
        below: list[QRectF] = []
        for pid, r in self.drawn():
            r.moveLeft(round(r.x() * ratio) / ratio)  # 對齊像素，滑動時字才不會糊
            r.moveTop(round(r.y() * ratio) / ratio)
            p.setCompositionMode(modes.CompositionMode_SourceOver)
            for other in below:
                if r.intersects(other):
                    self._shade(p, r, other)
            # 直接換掉顏色，不疊上去：下面那張的字才不會透出來
            p.setCompositionMode(modes.CompositionMode_Source)
            p.fillPath(rounded(r.adjusted(1, 1, -1, -1), theme.PANE_RADIUS), self._background)
            p.setCompositionMode(modes.CompositionMode_SourceOver)
            p.drawPixmap(r.topLeft(), self._pictures[pid])
            below.append(r)
        p.end()

    @staticmethod
    def _shade(p: QPainter, top: QRectF, under: QRectF) -> None:
        """上面那張（`top`）在下面那張上的影子：看得出誰在上面。"""
        width = theme.CARD_SHADE_WIDTH
        p.save()
        p.setClipPath(rounded(under.adjusted(1, 1, -1, -1), theme.PANE_RADIUS))
        for edge, away in ((top.left() + 1, -width), (top.right() - 1, width)):
            shade = QLinearGradient(edge, 0, edge + away, 0)
            shade.setColorAt(0, QColor.fromRgbF(0, 0, 0, theme.CARD_SHADE))
            shade.setColorAt(1, QColor.fromRgbF(0, 0, 0, 0))
            strip = QRectF(min(edge, edge + away), top.top(), width, top.height())
            p.fillRect(strip, shade)
        p.restore()
