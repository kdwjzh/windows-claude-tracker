"""換順序時，小工具的欄像水滴一樣流到新的位置（純函式，只有玻璃樣式；怎麼畫在 painter.py）。

`along` 是欄排列的方向（橫的是 x、直向的圓環是 y），`across` 是另一個方向。
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from usage_monitor.ui import theme
from usage_monitor.ui.widget.liquid import Edges, pour_step

SMALL = 0.48
"""兩欄交錯時縮到多小：一個走上半邊、一個走下半邊，內容才不會疊在一起。"""
LANE = 0.225
"""走上半邊或下半邊時離中線多遠（整個高度的幾倍）。"""
MERGE = 14.0
"""水滴靠多近就會黏起來。"""
PAD = 7.0


@dataclass(frozen=True)
class Move:
    """這一欄現在離新位置多遠、縮放多少。"""

    along: float
    across: float
    scale: float


def _smooth(t: float) -> float:
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def _center(e: Edges) -> float:
    return (e[0] + e[1]) / 2


def outline(drops: Sequence[tuple[Edges, float]], half: float) -> list[list[tuple[float, float]]]:
    """水滴的上緣：每一塊從頭到尾的 (along, 離中線多高)；下緣對稱。

    `drops`：(前後緣, 停著時多長)。拉長就變細；靠近的水滴之間會長出細頸、融成一塊。
    """
    if not drops:
        return []

    def height(x: float, edges: Edges, rest: float) -> float:
        first, last = edges
        thick = half * max(0.72, min(1.0, rest / max(last - first, 1)) ** 0.5)
        end = min(thick, (last - first) / 2)
        out = max(first + end - x, x - last + end, 0.0)
        return thick * math.sqrt(1 - (out / end) ** 2) if out < end else end - out

    begin = min(e[0] for e, _ in drops) - 1
    length = max(e[1] for e, _ in drops) + 1 - begin
    count = min(90, round(length))  # 點太多，畫一格就要十幾毫秒
    spots = [begin + length * i / count for i in range(count + 1)]
    for (first, last), _ in drops:  # 兩端彎得急，多取幾點才圓
        spots += [x for d in (0.05, 0.4, 1.2, 2.5, 4.5) for x in (first + d, last - d)]
    pairs = [
        (i, j, _smooth(abs(_center(a) - _center(b)) * 2 / (a[1] - a[0] + b[1] - b[0])))
        for i, (a, _) in enumerate(drops)
        for j, (b, _) in enumerate(drops[:i])
    ]
    pieces: list[list[tuple[float, float]]] = [[]]
    for x in sorted(spots):
        each = [height(x, *drop) for drop in drops]
        h = max(each)
        for i, j, apart in pairs:
            a, b = each[i], each[j]
            if min(a, b) < -MERGE:
                continue
            neck = max(MERGE - abs(a - b), 0) ** 2 / (4 * MERGE)
            # 只補兩滴中間的凹處：疊在一起的地方再加，邊緣會鼓起來、兩端變尖
            h = max(h, max(a, b) + neck * apart * (1 - _smooth(min(a, b) / half)))
        if h > 0:
            pieces[-1].append((x, h))
        elif pieces[-1]:
            pieces.append([])
    return [piece for piece in pieces if len(piece) > 1]


class Swap:
    """各欄的前後緣各用一條彈簧追新位置；流到一半又換順序，就從現在的地方繼續流。"""

    def __init__(
        self, start: Mapping[str, Edges], end: Mapping[str, Edges], height: float, gap: float
    ) -> None:
        self._gap, self.height = gap, height
        self._pad = min(PAD, gap / 2 - 1)
        self._now = {pid: self._padded(e) for pid, e in start.items()}
        self._speed: dict[str, Edges] = dict.fromkeys(start, (0.0, 0.0))
        self._lane: dict[str, int] = {}
        self._age = 0.0
        self.retarget(end)

    def _padded(self, e: Edges) -> Edges:
        return e[0] - self._pad, e[1] + self._pad

    def retarget(self, end: Mapping[str, Edges]) -> None:
        self._end = {pid: self._padded(e) for pid, e in end.items()}
        for pid, target in self._end.items():
            if not self._near(pid):  # 正在交錯的不換邊，不然會跳一下
                way = _center(target) - _center(self._now[pid])
                self._lane[pid] = (way > 0.5) - (way < -0.5)

    def step(self, seconds: float) -> bool:
        """往前走；全部到了就回傳 False。"""
        self._age += seconds
        for pid, end in self._end.items():
            self._now[pid], self._speed[pid] = pour_step(
                self._now[pid], self._speed[pid], end, seconds, theme.SWAP_POUR
            )
        return self._now != self._end

    @property
    def strength(self) -> float:
        """水滴有多明顯（0–1）：一開始浮出來，快到的時候融回小工具裡。"""
        left = max(
            (max(abs(a - b) for a, b in zip(self._now[p], e, strict=True)))
            for p, e in self._end.items()
        )
        return min(_smooth(self._age / 0.12), _smooth(left / 12))

    def _near(self, pid: str) -> float:
        """跟交錯的那一欄靠多近（0–1）。"""
        closest = 0.0
        for other, now in self._now.items():
            if other == pid or self._lane.get(other, 0) == self._lane.get(pid, 0):
                continue
            need = (self._rest(pid) + self._rest(other)) / 2 - 2 * self._pad
            away = abs(_center(now) - _center(self._now[pid]))
            closest = max(closest, _smooth((need + self._gap - away) / (need / 2 + self._gap)))
        return closest

    def _rest(self, pid: str) -> float:
        first, last = self._end[pid]
        return last - first

    def move(self, pid: str) -> Move:
        near = self._near(pid)
        return Move(
            _center(self._now[pid]) - _center(self._end[pid]),
            self._lane[pid] * near * LANE * self.height,
            1 - (1 - SMALL) * near,
        )

    def pieces(self) -> list[list[tuple[float, float]]]:
        moving = [(self._now[p], self._rest(p)) for p, lane in self._lane.items() if lane]
        return outline(moving, self.height / 2 - 2.5)
