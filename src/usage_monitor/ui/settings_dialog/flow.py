"""儀表板玻璃的流動（ADR 0013）：選取的玻璃流到新的位置、滑鼠停著的亮度淡入淡出。

只管現在該畫在哪裡、多亮；畫法在 glass_panes.py。元件每次重畫時把想要的樣子告訴 Flow，
所以不管是點的、鍵盤選的，還是別的地方改了設定，都會流過去。
"""

from __future__ import annotations

import time
from collections.abc import Callable, Hashable, Iterable

from PySide6.QtCore import QObject, QRectF, Qt, QTimer
from PySide6.QtWidgets import QWidget

from usage_monitor.ui import theme
from usage_monitor.ui.widget.liquid import SETTLE, Edges, Pour, pour_step, slide_at


class Flow(QObject):
    def __init__(
        self,
        owner: QWidget,
        ms: int = theme.NAV_SLIDE_MS,
        settle: float = SETTLE,
        *,
        sideways: bool = False,
        pour: Pour | None = None,
        view: QWidget | None = None,
    ) -> None:
        """`view`：動的時候要重畫的元件（預設 `owner`）；`sideways`：左右流動，不然就是上下。
        `pour`：像水一樣倒過去（liquid.pour_step），不看 `ms`、`settle`。

        `owner` 要是我們自己建立的元件：Qt 自己建立的（下拉清單的視窗、viewport），Python 這邊的
        物件會被回收，掛在它下面的東西屬性會全部不見（2026-12-25 實測）。
        """
        super().__init__(owner)
        self._view = view or owner
        self._ms = ms
        self._settle = settle
        self._sideways = sideways
        self._pour = pour
        self._speed: Edges = (0, 0)
        self.neck = 0.0
        """倒過去時細頸在哪裡：兩格的中間。"""
        self.now: Edges = (0, 0)
        """玻璃現在的前後兩緣。"""
        self._squeeze = 0.0
        self._key: Hashable | None = None
        self._from: Edges | None = None
        """正在流動：從哪裡開始；None＝停著。"""
        self._end: Edges = (0, 0)
        self._progress = 0.0
        self._done: Callable[[], None] | None = None
        self._lit: set[Hashable] = set()
        self._glow: dict[Hashable, float] = {}
        self._ticked = 0.0
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._tick)

    def reset(self) -> None:
        """下一次直接出現在選取的位置，不從舊的流過去。"""
        self._key = None
        self._glow.clear()
        self._lit.clear()

    def follow(self, key: Hashable, target: QRectF) -> tuple[QRectF, float]:
        """滑鼠停著的淡玻璃：(畫在哪裡, 多亮)。看不見時先移過去再亮，不從舊的地方流過來。"""
        glow = self.glow("near")
        if not glow:
            self._key = None
        return self.place(key, target), glow

    def place(self, key: Hashable, target: QRectF) -> QRectF:
        """選取的是 `key`、應該在 `target`：回傳現在要畫在哪裡。"""
        end = (target.left(), target.right()) if self._sideways else (target.top(), target.bottom())
        if key != self._key:
            moving = self._key is not None and self._view.isVisible()
            self._key, self._from, self._progress = key, self.now if moving else None, 0.0
            if moving:
                left, right = sorted((self._end, end))
                self.neck = (left[1] + right[0]) / 2
                self._start()
        self._end = end
        if self._from is None:
            self.now, self._squeeze = end, 0.0
        first, last = self.now
        if self._sideways:
            thin = min(self._squeeze, target.height() * 0.15)
            return QRectF(first, target.top() + thin, last - first, target.height() - 2 * thin)
        thin = self._squeeze
        return QRectF(target.left() + thin, first, target.width() - 2 * thin, last - first)

    def run(self, done: Callable[[], None]) -> None:
        """只要一個從 0 到 1 的進度，跑完呼叫 `done`。"""
        self._done, self._progress = done, 0.0
        self._start()

    def stop(self) -> None:
        self._done = None

    @property
    def progress(self) -> float:
        return self._progress

    @property
    def flowing(self) -> bool:
        return self._from is not None

    def light(self, keys: Iterable[Hashable]) -> None:
        """這幾個現在要亮；其他的慢慢暗掉。"""
        lit = set(keys)
        if not self._view.isVisible():
            self._glow = dict.fromkeys(lit, 1.0)
        elif lit != self._lit:
            self._start()
        self._lit = lit

    def glow(self, key: Hashable) -> float:
        """現在多亮（0–1）。"""
        return self._glow.get(key, 0.0)

    def _start(self) -> None:
        if not self._timer.isActive():
            self._ticked = time.perf_counter()
            self._timer.start(max(4, int(1000 / max(self._view.screen().refreshRate(), 30))))

    def _tick(self) -> None:
        now = time.perf_counter()
        # 換頁時新的一頁第一次畫要 0.1 秒以上；照實際時間算的話，動畫會在卡住時就播完
        passed = min(now - self._ticked, theme.NAV_MAX_STEP) * 1000
        self._ticked = now
        if self._done is not None:
            self._progress = min(1.0, self._progress + passed / self._ms)
            if self._progress >= 1:
                done, self._done = self._done, None
                done()
        elif self._from is not None and self._pour:
            self.now, self._speed = pour_step(
                self.now, self._speed, self._end, passed / 1000, self._pour
            )
            if not self._sideways:  # 拉長就變細；左右流動的由 pour_outline 決定形狀
                longer = self.now[1] - self.now[0] - (self._end[1] - self._end[0])
                self._squeeze = min(8.0, max(0.0, longer * 0.15))
            if self.now == self._end:
                self._from = None
        elif self._from is not None:
            self._progress = min(1.0, self._progress + passed / self._ms)
            first, last, self._squeeze = slide_at(
                self._from, self._end, self._progress, self._settle
            )
            self.now = first, last
            if self._progress >= 1:
                self._from = None
        step = passed / theme.NAV_FADE_MS
        for key in self._lit | self._glow.keys():
            glow = self.glow(key) + (step if key in self._lit else -step)
            if glow > 0:
                self._glow[key] = min(1.0, glow)
            else:
                self._glow.pop(key, None)
        if (
            self._from is None
            and self._done is None
            and all(key in self._lit and glow >= 1 for key, glow in self._glow.items())
        ):
            self._timer.stop()
        self._view.update()
