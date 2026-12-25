"""懸停卡從小工具「長出來」的液態形狀（純函式）；怎麼畫在 glass.py 的 shader（ADR 0013）。

單位是邏輯像素，座標從懸停卡視窗的左上角算。
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

from usage_monitor.ui import theme

Box = tuple[float, float, float, float]
"""左、上、右、下。"""

DROP = 12.0
"""一開始水滴的半寬。"""
LIFT = 34.0
"""水滴最多先離開小工具多遠，才看得到中間拉長的細頸；之後再落回卡片的位置。"""


@dataclass(frozen=True)
class Growth:
    """`card`：長好的卡片；`widget`：小工具；`source`：從小工具邊緣的哪裡冒出來。"""

    card: Box
    widget: Box
    widget_radius: float
    source: tuple[float, float]


@dataclass(frozen=True)
class Shape:
    """某一刻的形狀：卡片、連著小工具的細頸，用 `merge` 的寬度融在一起。"""

    card: Box
    neck: Box = (0, 0, 0, 0)
    """線段的兩端 (x1, y1, x2, y2)。"""
    neck_width: float = 0
    """細頸的半寬；負的表示已經斷開。"""
    merge: float = 0
    """0＝只畫卡片。"""
    roundness: float = 0
    """1＝像水滴一樣全圓，0＝卡片原本的圓角。"""


STRETCH = 64.0
"""儀表板的玻璃最多拉長多少；一次跨好幾項時不限制會變成一大塊。"""
SETTLE = 3.0
Edges = tuple[float, float]
"""那塊玻璃的 (上緣, 下緣)，左右流動時是 (左緣, 右緣)。"""


def _part(progress: float, start: float, end: float) -> float:
    return min(1.0, max(0.0, (progress - start) / (end - start)))


def _smooth(t: float) -> float:
    return t * t * (3 - 2 * t)


def shape_at(g: Growth, progress: float) -> Shape:
    """`progress` 0–1。水滴冒出來、拉出細頸、斷開，再攤成卡片並輕輕晃一下。"""
    if progress >= 1:
        return Shape(g.card)
    away = 1 - (1 - _part(progress, 0, 0.7)) ** 2.5
    spread = _smooth(_part(progress, 0.06, 0.76))
    leave = _smooth(_part(progress, 0.1, 0.5))
    lift = math.sin(math.pi * _part(progress, 0.02, 0.74)) ** 2
    wobble = theme.LIQUID_WOBBLE * math.sin(math.pi * _part(progress, 0.7, 1)) ** 2

    left, top, right, bottom = g.card
    x, y = g.source
    vertical = left <= x <= right
    if not vertical:  # 直向的小工具，卡片在旁邊：轉 90 度，用同一套算法
        left, top, right, bottom, x, y = top, left, bottom, right, y, x
    low, high = x - DROP, x + DROP
    low += (left - low) * spread - wobble
    high += (right - high) * spread + wobble
    before = bottom <= y  # 卡片在上面（或左邊）
    near, far = (bottom, top) if before else (top, bottom)
    lift *= min(LIFT, abs(far - near) * 0.25)
    start = y + (near - y) * leave + (-lift if before else lift)
    end = y + (far - y) * away
    end += wobble / 2 if before else -wobble / 2
    first, last = min(start, end), max(start, end)
    card, neck = (low, first, high, last), (x, y, x, start)
    if not vertical:
        card, neck = (first, low, last, high), (y, x, start, x)
    thin = 9 - 16 * _smooth(_part(progress, 0.1, 0.56))
    merge = 14 * (1 - _smooth(_part(progress, 0.4, 0.66)))
    return Shape(card, neck, thin, merge, 1 - _smooth(_part(progress, 0.2, 0.75)))


Pour = tuple[float, float, float]
"""前緣多快、後緣多快、後緣的回彈（theme.POUR）。"""


def pour_step(
    now: Edges, speed: Edges, end: Edges, seconds: float, pour: Pour = theme.POUR
) -> tuple[Edges, Edges]:
    """儀表板選取的玻璃倒進旁邊那一格：過了 `seconds` 之後的 (左右緣, 速度)。

    兩緣各用一條彈簧追 `end`，前緣緊、後緣鬆，中間自然拉長；每一刻只看現在的位置和速度，
    所以流到一半又點回來也接得起來。到了就停在 `end`、速度 0。
    """
    right = sum(end) >= sum(now)
    edges: list[float] = []
    speeds: list[float] = []
    for i in (0, 1):
        front = (i == 1) == right
        pull = pour[0] if front else pour[1]
        damp = 2 * pull * (1.0 if front else pour[2])
        x, v = now[i], speed[i]
        for _ in range(8):  # 一格可能長達 20 毫秒，分小步才穩定
            v += (pull * pull * (end[i] - x) - damp * v) * seconds / 8
            x += v * seconds / 8
        edges.append(x)
        speeds.append(v)
    if all(abs(x - e) < 0.15 and abs(v) < 6 for x, v, e in zip(edges, speeds, end, strict=True)):
        return end, (0.0, 0.0)
    return (edges[0], edges[1]), (speeds[0], speeds[1])


def pour_outline(
    now: Edges, width: float, neck: float, height: float, radius: float
) -> list[tuple[float, float]]:
    """倒到一半的上緣：從左到右的 (x, 離中線多高)；下緣對稱。

    `width`：停著時多寬，比它長多少就有多細的頸；`neck`：細頸的位置（兩格中間）。
    """
    first, last = now
    pinch = _smooth(_part((last - first) / width, 1.0, 1.27))
    half = height / 2 * (1 - 0.08 * pinch)

    def body(x: float) -> float:
        near = math.exp(-(((x - neck) / (0.2 * width)) ** 2))
        return half * (1 - theme.POUR_NECK * pinch * near)

    round_ = radius + (half - radius) * pinch  # 流動時兩頭更圓，像水滴
    return _outline(first, last, round_, round_, body)


def drip_outline(
    progress: float, width: float, length: float, radius: float
) -> list[tuple[float, float]]:
    """下拉清單像水滴從按鈕流下來：從按鈕那端開始的 (離按鈕多遠, 離中線多寬)，左右對稱。

    先冒出一滴，邊往下流邊變寬，連著按鈕的細頸最後才撐開；`progress` 1 是長好的清單。
    """
    front = max(length * (1 - (1 - _part(progress, 0, 0.85)) ** 3), min(length, 2.0))
    half = width / 2 * (0.45 + 0.55 * _smooth(_part(progress, 0, 0.7)))
    pinch = drip_neck(progress)

    def body(y: float) -> float:
        return half * (1 - 0.6 * pinch * math.exp(-((y / (0.32 * length)) ** 2)))

    drop = radius + (half * 0.8 - radius) * (1 - _smooth(_part(progress, 0.25, 0.95)))
    return _outline(0, front, min(radius, front / 2), min(drop, front / 2), body)


def drip_neck(progress: float) -> float:
    """細頸還有多細：1＝剛冒出來，0＝撐開了。"""
    return 1 - _smooth(_part(progress, 0.2, 0.9))


def _outline(
    first: float, last: float, start_r: float, end_r: float, body: Callable[[float], float]
) -> list[tuple[float, float]]:
    """兩頭有圓角的長條，中間每一處離中線多高由 `body` 決定。"""
    left, right = min(start_r, body(first)), min(end_r, body(last))
    points: list[tuple[float, float]] = []
    turns = [math.pi / 2 * i / 12 for i in range(13)]
    for a in turns:
        x = first + left * (1 - math.cos(a))
        points.append((x, body(x) - left * (1 - math.sin(a))))
    start, stop = first + left, last - right
    steps = max(16, round((stop - start) / 4))
    points += [(x, body(x)) for x in (start + (stop - start) * i / steps for i in range(1, steps))]
    for a in reversed(turns):
        x = last - right * (1 - math.cos(a))
        points.append((x, body(x) - right * (1 - math.sin(a))))
    return points


def slide_at(
    start: Edges, end: Edges, progress: float, settle: float = SETTLE
) -> tuple[float, float, float]:
    """儀表板選取的玻璃流到新的位置：(前緣, 後緣, 兩邊各縮進多少)；左右流動時是左緣、右緣。

    前緣先衝、後緣晚點才跟上，中間拉長變細，到了再輕輕晃一下（衝過頭 `settle`）。
    """
    if progress >= 1:
        return *end, 0.0
    lead = 1 - (1 - _part(progress, 0, 0.62)) ** 3
    trail = _smooth(_part(progress, 0.1, 0.8))
    past = settle * math.sin(math.pi * _part(progress, 0.55, 1)) ** 2
    if end[0] >= start[0]:
        top = start[0] + (end[0] - start[0]) * trail
        bottom = start[1] + (end[1] - start[1]) * lead + past
    else:
        top = start[0] + (end[0] - start[0]) * lead - past
        bottom = start[1] + (end[1] - start[1]) * trail
    height = end[1] - end[0] + past
    longer = max(0.0, bottom - top - height)
    stretch = STRETCH * (1 - math.exp(-longer / STRETCH))
    if end[0] >= start[0]:
        top = bottom - height - stretch if longer else top
    else:
        bottom = top + height + stretch if longer else bottom
    return top, bottom, 10 * stretch / STRETCH
