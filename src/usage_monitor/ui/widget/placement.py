"""小工具的位置計算：預設位置、邊緣貼齊、存檔與還原（純函式，不依賴 Qt）。

位置以「螢幕名稱＋相對該螢幕工作區左上角的座標」存檔，換解析度或拔掉螢幕時才能正確還原。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from usage_monitor.ui import theme


@dataclass(frozen=True)
class Rect:
    x: int
    y: int
    w: int
    h: int

    @property
    def right(self) -> int:
        return self.x + self.w

    @property
    def bottom(self) -> int:
        return self.y + self.h

    def contains_point(self, px: int, py: int) -> bool:
        return self.x <= px < self.right and self.y <= py < self.bottom

    def contains(self, other: Rect, tolerance: int = 0) -> bool:
        return (
            other.x >= self.x - tolerance
            and other.y >= self.y - tolerance
            and other.right <= self.right + tolerance
            and other.bottom <= self.bottom + tolerance
        )


@dataclass(frozen=True)
class ScreenInfo:
    name: str
    work: Rect
    """工作區（已扣除工作列）。"""
    primary: bool = False


Size = tuple[int, int]
Point = tuple[int, int]


def primary_screen(screens: Sequence[ScreenInfo]) -> ScreenInfo:
    return next((s for s in screens if s.primary), screens[0])


def default_position(work: Rect, size: Size, margin: int = theme.SNAP_MARGIN) -> Point:
    """工作區右下角，距邊緣 8px（即工作列正上方、右側）。"""
    w, h = size
    return work.right - w - margin, work.bottom - h - margin


def snap(
    pos: Point,
    size: Size,
    work: Rect,
    threshold: int = theme.SNAP_THRESHOLD,
    margin: int = theme.SNAP_MARGIN,
) -> Point:
    """放開時距工作區邊緣 12px 內（含超出邊緣）就貼齊，貼齊後距邊緣 8px。"""
    x, y = pos
    w, h = size
    if x - work.x <= threshold:
        x = work.x + margin
    elif work.right - (x + w) <= threshold:
        x = work.right - w - margin
    if y - work.y <= threshold:
        y = work.y + margin
    elif work.bottom - (y + h) <= threshold:
        y = work.bottom - h - margin
    return x, y


def keep_anchor(pos: Point, old: Size, new: Size, work: Rect) -> Point:
    """大小跟著文字或版面改變時：小工具在螢幕右半邊就固定右緣（往左長），否則固定左緣；上下同理。

    預設位置在右下角，這樣數字變長時小工具不會慢慢往螢幕外長出去。
    """
    x, y = pos
    if x + old[0] / 2 > work.x + work.w / 2:
        x += old[0] - new[0]
    if y + old[1] / 2 > work.y + work.h / 2:
        y += old[1] - new[1]
    return x, y


def _relayout_axis(pos: int, old: int, new: int, start: int, length: int) -> int:
    end = start + length
    if pos - start <= theme.SNAP_THRESHOLD:
        return pos
    if end - (pos + old) <= theme.SNAP_THRESHOLD:
        return pos + old - new
    centered = pos + (old - new) // 2
    return max(start + theme.SNAP_MARGIN, min(centered, end - new - theme.SNAP_MARGIN))


def relayout(home: Rect, size: Size, work: Rect) -> Point:
    """換版面後放哪裡：貼著邊緣的繼續貼著同一邊，其他對齊中心，放不下才往內推。

    `home` 是使用者最後擺放的範圍，不是目前的範圍：長條比圓環寬很多，
    每次都從目前位置算的話，來回切換會越跑越遠。
    """
    return (
        _relayout_axis(home.x, home.w, size[0], work.x, work.w),
        _relayout_axis(home.y, home.h, size[1], work.y, work.h),
    )


def touches(rect: Rect, work: Rect) -> tuple[bool, bool]:
    """(貼著左或右緣, 貼著上或下緣)。"""
    t = theme.SNAP_THRESHOLD
    return (
        rect.x - work.x <= t or work.right - rect.right <= t,
        rect.y - work.y <= t or work.bottom - rect.bottom <= t,
    )


def is_upright(rect: Rect, work: Rect, current: bool) -> bool:
    """圓環版在這個位置該不該直向：貼著左右邊緣就直向，其他橫向；角落兩邊都貼著，維持原本的方向。"""
    side, end = touches(rect, work)
    return current if side and end else side


def turn(rect: Rect, size: Size, work: Rect, cursor: Point) -> Point:
    """拖曳途中換方向後放哪裡：左右固定離螢幕邊緣近的那一側，上下對齊中心。

    左右不能也對齊中心：直向從邊緣拖出來一點點，換成橫向會被推回邊緣。
    變直向時貼好邊緣（滑鼠可能在外面）；變橫向時移到滑鼠下面，手上才像還抓著它。
    """
    w, h = size
    x, _ = keep_anchor((rect.x, rect.y), (rect.w, rect.h), size, work)
    y = _relayout_axis(rect.y, rect.h, h, work.y, work.h)
    if h > w:
        return snap((x, y), size, work)
    grip = h // 4
    return (
        min(max(x, cursor[0] - w + grip), cursor[0] - grip),
        min(max(y, cursor[1] - h + grip), cursor[1] - grip),
    )


def screen_for(pos: Point, size: Size, screens: Sequence[ScreenInfo]) -> ScreenInfo:
    """小工具中心點所在的螢幕；都不在時用主螢幕。"""
    cx, cy = pos[0] + size[0] // 2, pos[1] + size[1] // 2
    return next((s for s in screens if s.work.contains_point(cx, cy)), primary_screen(screens))


def to_saved(pos: Point, size: Size, screens: Sequence[ScreenInfo]) -> tuple[str, Point]:
    """全域座標 → (螢幕名稱, 相對該螢幕工作區的座標)。"""
    screen = screen_for(pos, size, screens)
    return screen.name, (pos[0] - screen.work.x, pos[1] - screen.work.y)


def restore(
    saved_screen: str | None,
    saved_pos: Point | None,
    size: Size,
    screens: Sequence[ScreenInfo],
) -> Point:
    """還原位置；螢幕不存在或位置超出可見範圍時，改放主螢幕預設位置。"""
    primary = primary_screen(screens)
    if saved_screen is None or saved_pos is None:
        return default_position(primary.work, size)
    screen = next((s for s in screens if s.name == saved_screen), None)
    if screen is None:
        return default_position(primary.work, size)
    x, y = screen.work.x + saved_pos[0], screen.work.y + saved_pos[1]
    if not screen.work.contains(Rect(x, y, *size), tolerance=theme.SNAP_THRESHOLD):
        return default_position(primary.work, size)
    return x, y
