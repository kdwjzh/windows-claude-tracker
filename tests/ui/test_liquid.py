"""懸停卡長出來的形狀（純函式，不需要 Qt）。"""

from __future__ import annotations

from itertools import pairwise

import pytest

from usage_monitor.ui import theme
from usage_monitor.ui.widget.liquid import (
    STRETCH,
    Edges,
    Growth,
    drip_neck,
    drip_outline,
    pour_outline,
    pour_step,
    shape_at,
    slide_at,
)

GAP = 6
CARD = (6.0, 6.0, 346.0, 152.0)
WINDOW = (0.0, 0.0, 352.0, 158.0)
CASES = {
    "above": Growth(CARD, (74, 158, 278, 198), 20, (128, 158)),
    "below": Growth(CARD, (74, -40, 278, 0), 20, (128, 0)),
    "left": Growth(CARD, (352, -20, 392, 178), 20, (352, 60)),
    "right": Growth(CARD, (-40, -20, 0, 178), 20, (0, 60)),
}


@pytest.mark.parametrize("growth", CASES.values(), ids=CASES)
def test_starts_at_the_source_and_ends_as_the_card(growth: Growth) -> None:
    left, top, right, bottom = shape_at(growth, 0).card
    x, y = growth.source
    assert left <= x <= right
    assert top <= y <= bottom
    assert (right - left) * (bottom - top) == 0  # 還看不到
    end = shape_at(growth, 1)
    assert end.card == growth.card
    assert end.merge == end.roundness == 0


@pytest.mark.parametrize("growth", CASES.values(), ids=CASES)
def test_never_leaves_the_window_and_never_jumps(growth: Growth) -> None:
    before = shape_at(growth, 0)
    for i in range(1, 201):
        shape = shape_at(growth, i / 200)
        left, top, right, bottom = shape.card
        assert left < right
        assert top < bottom
        assert left >= WINDOW[0]
        assert top >= WINDOW[1]
        assert right <= WINDOW[2]
        assert bottom <= WINDOW[3]
        moved = max(abs(a - b) for a, b in zip(shape.card, before.card, strict=True))
        assert moved < 8  # 600 毫秒 ÷ 200 = 每步 3 毫秒
        before = shape


def test_neck_connects_then_breaks_before_the_end() -> None:
    growth = CASES["above"]
    early, late = shape_at(growth, 0.25), shape_at(growth, 0.6)
    assert early.neck_width > 0
    assert early.neck[1] == growth.source[1]  # 一端在小工具邊緣
    assert early.neck[3] == early.card[3]  # 一端在水滴
    assert early.card[3] < growth.card[3]  # 水滴比卡片最後的位置更高
    assert late.neck_width < 0


@pytest.mark.parametrize("rows", [-4, -1, 1, 4])
def test_side_bar_glass_flows_to_the_new_row(rows: int) -> None:
    start, end = (300.0, 350.0), (300.0 + rows * 55, 350.0 + rows * 55)
    assert slide_at(start, end, 0) == (*start, 0)
    assert slide_at(start, end, 1) == (*end, 0)
    before = start
    tallest = thinnest = 0.0
    for i in range(1, 441):  # 每步 1 毫秒
        top, bottom, squeeze = slide_at(start, end, i / 440)
        assert max(abs(top - before[0]), abs(bottom - before[1])) < 4  # 不會突然跳一下
        assert bottom - top >= 49.9
        tallest, thinnest = max(tallest, bottom - top), max(thinnest, squeeze)
        before = top, bottom
    assert 60 < tallest < 50 + STRETCH + 4  # 會拉長，但不會變成一大塊
    assert thinnest > 1


LEFT, RIGHT = (1.0, 391.0), (405.0, 795.0)
NECK = 398.0


def waist(now: Edges) -> float | None:
    """細頸那裡離中線多高；玻璃沒有橫跨兩格時是 None。"""
    points = pour_outline(now, 390, NECK, 108, theme.PANE_RADIUS)
    assert (points[0][0], points[-1][0]) == pytest.approx(now)
    assert all(b[0] >= a[0] - 1e-6 for a, b in pairwise(points))
    assert all(-0.01 <= h <= 54.01 for _, h in points)
    if not now[0] < NECK - 60 < NECK + 60 < now[1]:
        return None
    return min(h for x, h in points if abs(x - NECK) < 5)


@pytest.mark.parametrize(("start", "end"), [(LEFT, RIGHT), (RIGHT, LEFT)])
@pytest.mark.parametrize("step", [0.004, 0.02])
def test_glass_pours_into_the_other_box(start: Edges, end: Edges, step: float) -> None:
    now, speed, seconds, thinnest, widest = start, (0.0, 0.0), 0.0, 54.0, 0.0
    while now != end:
        now, speed = pour_step(now, speed, end, step)
        seconds += step
        assert seconds < 1
        assert now[0] >= LEFT[0] - 0.5 and now[1] <= RIGHT[1] + 0.5  # 超出 1 px 會被切掉
        thinnest = min(thinnest, waist(now) or thinnest)
        widest = max(widest, now[1] - now[0])
    assert speed == (0, 0)
    assert 390 * 1.2 < widest < 390 * 1.5  # 真的拉長，又不會同時蓋滿兩格
    assert thinnest < 25


def test_pouring_back_halfway_never_jumps() -> None:
    now, speed = LEFT, (0.0, 0.0)
    for i in range(400):
        before = now, waist(now)
        now, speed = pour_step(now, speed, RIGHT if i < 30 else LEFT, 0.004)
        assert max(abs(a - b) for a, b in zip(now, before[0], strict=True)) < 16
        thick = waist(now)
        if thick is not None and before[1] is not None:
            assert abs(thick - before[1]) < 4
    assert now == LEFT


@pytest.mark.parametrize(("width", "length"), [(110, 230), (110, 80), (200, 30)])
def test_list_drips_down_and_fills_its_window(width: float, length: float) -> None:
    before = 0.0
    for i in range(101):
        points = drip_outline(i / 100, width, length, 8)
        assert all(-0.01 <= y <= length + 0.01 for y, _ in points)
        assert all(-0.01 <= half <= width / 2 + 0.01 for _, half in points)
        assert points[-1][0] >= before  # 只會往下，不會縮回去
        before = points[-1][0]
    assert before == pytest.approx(length)
    assert max(half for _, half in points) == pytest.approx(width / 2)
    assert (drip_neck(0), drip_neck(1)) == (1, 0)
