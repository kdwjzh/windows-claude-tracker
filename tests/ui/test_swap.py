"""換順序時小工具的欄流到新位置（純函式，不需要 Qt）。"""

from __future__ import annotations

from itertools import combinations

import pytest

from usage_monitor.ui.widget.swap import Swap, outline

HEIGHT = 40
RINGS = {"a": (34.0, 58.0), "b": (76.0, 100.0), "c": (118.0, 142.0), "d": (160.0, 184.0)}
ORDERS = ["bacd", "dabc", "bcda", "acbd"]


def places(order: str) -> dict[str, tuple[float, float]]:
    return dict(zip(order, RINGS.values(), strict=True))


@pytest.mark.parametrize("order", ORDERS)
def test_columns_flow_without_covering_each_other(order: str) -> None:
    end = places(order)
    swap = Swap(RINGS, end, HEIGHT, 18)
    assert swap.strength == 0
    for pid in RINGS:  # 從原本的位置、原本的大小開始
        assert swap.move(pid).along == pytest.approx(RINGS[pid][0] - end[pid][0])
        assert swap.move(pid).scale == pytest.approx(1)
    before = {pid: swap.move(pid) for pid in RINGS}
    frames = 0
    while swap.step(1 / 120):
        frames += 1
        assert frames < 300
        boxes = {}
        for pid in RINGS:
            m = swap.move(pid)
            assert abs(m.along - before[pid].along) < 9  # 不會跳
            assert abs(m.across - before[pid].across) < 4
            before[pid] = m
            x = (end[pid][0] + end[pid][1]) / 2 + m.along
            half_w, half_h = 12 * m.scale, 17 * m.scale
            boxes[pid] = (x - half_w, x + half_w, m.across - half_h, m.across + half_h)
            assert m.across - half_h >= -HEIGHT / 2 and m.across + half_h <= HEIGHT / 2
        for p, q in combinations(RINGS, 2):
            a, b = boxes[p], boxes[q]
            wide = min(a[1], b[1]) - max(a[0], b[0])
            high = min(a[3], b[3]) - max(a[2], b[2])
            assert min(wide, high) < 3, (frames, p, q)  # 內容不會疊在一起
    assert frames > 40
    assert swap.strength == 0
    assert {(swap.move(p).along, swap.move(p).across, swap.move(p).scale) for p in RINGS} == {
        (0, 0, 1)
    }


def test_changing_the_order_again_continues_from_there() -> None:
    swap = Swap(RINGS, places("bacd"), HEIGHT, 18)
    for _ in range(12):
        swap.step(1 / 120)

    def center(pid: str, end: dict[str, tuple[float, float]]) -> tuple[float, float]:
        return sum(end[pid]) / 2 + swap.move(pid).along, swap.move(pid).across

    was = {pid: center(pid, places("bacd")) for pid in RINGS}
    swap.retarget(RINGS)
    for pid in RINGS:
        assert center(pid, RINGS) == pytest.approx(was[pid], abs=0.01)
    while swap.step(1 / 120):
        pass
    assert all(swap.move(pid).along == 0 for pid in RINGS)


def test_drops_merge_when_close_and_split_when_far() -> None:
    def pieces(gap: float) -> list[list[tuple[float, float]]]:
        return outline([((0, 38), 38), ((38 + gap, 76 + gap), 38)], 17.5)

    assert len(pieces(20)) == 2
    (neck,) = pieces(3)
    waist = min(h for x, h in neck if 30 < x < 49)
    assert 0 < waist < 12  # 黏在一起，中間有細頸
    assert max(h for _, h in neck) <= 17.5
    assert len(outline([((0, 38), 38), ((0, 38), 38)], 17.5)) == 1
    assert outline([], 17.5) == []
