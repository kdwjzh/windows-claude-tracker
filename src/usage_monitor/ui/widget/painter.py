"""依 WidgetVM 繪製小工具（設計稿第一版畫板 1、2）。只畫，不處理事件。"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from functools import cache

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter, QPainterPath, QPen

from usage_monitor.ui import theme
from usage_monitor.ui.theme import GLASS_METRICS, METRICS, Metrics, Palette
from usage_monitor.ui.viewmodel import ColumnVM, NoteKind, RowStyle, RowVM, WidgetVM
from usage_monitor.ui.widget.swap import Swap


def font(px: int, *, bold: bool = False) -> QFont:
    f = QFont()
    f.setFamilies(theme.FONT_FAMILIES)
    f.setPixelSize(px)
    f.setBold(bold)
    f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return f


ALIGN_LEFT = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
ERROR_MARK = "!"
ERROR_MARK_GAP = 8


@cache
def _metrics(px: int, bold: bool = False) -> QFontMetrics:
    return QFontMetrics(font(px, bold=bold))


def row_text_width(row: RowVM, m: Metrics = METRICS) -> int:
    """這一列文字（含錯誤時的「!」）實際畫出來的寬度。"""
    width = _metrics(m.row_px).horizontalAdvance(row.text)
    if row.style is RowStyle.ERROR:
        width += _metrics(m.row_px, bold=True).horizontalAdvance(ERROR_MARK) + ERROR_MARK_GAP
    return width


def title_width(c: ColumnVM, m: Metrics = METRICS) -> int:
    text = f"{c.title} · {c.note}" if c.note else c.title
    return _metrics(m.title_px).horizontalAdvance(text)


def badge_width(c: ColumnVM, m: Metrics = METRICS) -> int:
    """方案標籤（含左邊間距）的寬度；沒有標籤時 0。"""
    if not c.badge:
        return 0
    return (
        m.badge_gap + _metrics(m.badge_px, bold=True).horizontalAdvance(c.badge) + m.badge_pad * 2
    )


def badge_fits(c: ColumnVM, col_w: int, m: Metrics = METRICS) -> bool:
    """欄寬只看欄名＋狀態文字和各列（title_width 不含標籤），標籤放得下才畫，小工具不會因此變寬。"""
    return bool(c.badge) and title_width(c, m) + badge_width(c, m) + m.text_slack <= col_w


def label_width(c: ColumnVM, m: Metrics = METRICS) -> int:
    """週期標籤區：至少 label_w；「30d」較寬時依實際寬度＋label_gap，不會貼到進度條。"""
    widest = max((_metrics(m.row_px).horizontalAdvance(r.label) for r in c.rows), default=0)
    return max(m.label_w, widest + m.label_gap)


def column_width(c: ColumnVM, m: Metrics = METRICS) -> int:
    """欄寬跟著這一欄目前的文字：最長一列的寬度＋text_slack，標題放不下時以標題為準。"""
    text_w = max((row_text_width(r, m) for r in c.rows), default=0)
    rows_w = label_width(c, m) + m.bar_w + m.bar_text_gap + text_w + m.text_slack
    return max(rows_w, title_width(c, m) + m.text_slack)


@dataclass(frozen=True)
class Layout:
    width: int
    height: int
    columns: tuple[QRect, ...]
    """每一欄的範圍（懸停卡判斷滑鼠在哪一欄）。"""
    radius: float | None = None
    """圓角；None＝長條版的（一般和玻璃不同）。"""


def layout(vm: WidgetVM, m: Metrics = METRICS) -> Layout:
    left = m.handle_pad_l + m.handle_w + m.handle_pad_r
    rows = max((len(c.rows) for c in vm.columns), default=2)
    height = m.pad_t + m.title_h + rows * m.row_h + m.pad_b
    rects: list[QRect] = []
    x = left
    for i, column in enumerate(vm.columns):
        if i:
            x += m.col_gap
        col_w = column_width(column, m)
        rects.append(QRect(x, 0, col_w, height))
        x += col_w
    if not vm.columns:
        x += m.label_w + m.bar_w
    return Layout(width=x + m.pad_r, height=height, columns=tuple(rects))


def _color(value: str, alpha: float = 1.0) -> QColor:
    c = QColor(value)
    c.setAlphaF(alpha)
    return c


def draw_text(
    p: QPainter, rect: QRectF, text: str, color: str, palette: Palette, align=ALIGN_LEFT
) -> None:
    if palette.text_shadow > 0:
        p.setPen(_color("#000000", palette.text_shadow))
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            p.drawText(rect.translated(dx, dy), align, text)
    p.setPen(_color(color))
    p.drawText(rect, align, text)


def paint_key_hint(p: QPainter, rect: QRectF, text: str, color: QColor) -> None:
    """有框的小字（「雙擊」）：右鍵選單和懸停卡共用。字型用 p 現在的。"""
    p.setPen(color)
    p.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)
    p.setPen(QColor(color.red(), color.green(), color.blue(), 130))
    p.setBrush(Qt.BrushStyle.NoBrush)  # 留著面板的底色會把字塗掉
    p.drawRoundedRect(rect.toAlignedRect().toRectF().adjusted(0.5, 0.5, -0.5, -0.5), 4, 4)


def paint_panel(
    p: QPainter,
    width: int,
    height: int,
    palette: Palette,
    *,
    opacity: float = 1.0,
    dragging: bool = False,
    glass: QImage | None = None,
    blurred: bool = False,
    glow: float = 0.0,
    radius: float | None = None,
    glow_size: int = theme.GLOW_SIZE,
    m: Metrics = METRICS,
) -> None:
    """小工具和懸停卡的背景；只有背景套用不透明度，文字與進度條維持清楚。

    `glass`：玻璃背景的圖（已含圓角與亮邊），有的話取代面板底色。
    `blurred`：後面的畫面由 Windows 模糊，這裡只畫深色調和亮邊。
    `glow`：玻璃邊緣的光暈（0–1），代替拖曳時的藍框。
    `radius`：指定圓角；`blurred` 時不管它，因為 Windows 模糊的範圍只能是小圓角。"""
    panel = QRectF(0.5, 0.5, width - 1, height - 1)
    border = _color(palette.drag_border) if dragging else _color(palette.border)
    p.setPen(QPen(border, 1.5 if dragging else m.border))
    if glass is not None:
        glow *= theme.GLOW_BRIGHT if palette.bright else 1
        p.drawImage(QRectF(0, 0, width, height), glass)
        corner = GLASS_METRICS.radius if radius is None else radius
        paint_glow(p, rounded(panel, corner), glow, glow_size, palette.edge)
    elif blurred:
        p.setPen(QPen(_color("#ffffff", theme.BLUR_EDGE), m.border))
        p.setBrush(_color(palette.bg, theme.BLUR_TINT))
        p.drawRoundedRect(panel, m.radius, m.radius)
        paint_glow(p, rounded(panel, m.radius), glow, glow_size)
    else:
        p.setBrush(_color(palette.bg, opacity))
        corner = m.radius if radius is None else radius
        p.drawRoundedRect(panel, corner, corner)


def paint(
    p: QPainter,
    vm: WidgetVM,
    palette: Palette,
    *,
    opacity: float = 1.0,
    dragging: bool = False,
    glass: QImage | None = None,
    blurred: bool = False,
    glow: float = 0.0,
    swap: Swap | None = None,
    m: Metrics = METRICS,
) -> None:
    lay = layout(vm, m)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)

    paint_panel(
        p,
        lay.width,
        lay.height,
        palette,
        opacity=opacity,
        dragging=dragging,
        glass=glass,
        blurred=blurred,
        glow=glow,
        m=m,
    )
    _paint_handle(p, vm.locked, palette, lay.height, m)
    p.setOpacity(1 - swap.strength if swap else 1)
    for rect in lay.columns[1:]:
        x = rect.x() - m.col_gap / 2
        p.setPen(QPen(_color(palette.divider), 1))
        p.drawLine(QPointF(x, m.pad_t + 2), QPointF(x, lay.height - m.pad_b - 2))
    p.setOpacity(1)
    paint_drops(p, swap, palette)
    for column, rect in zip(vm.columns, lay.columns, strict=True):
        with moved(p, rect, column.provider_id, swap):
            _paint_column(p, column, rect, palette, m)


def paint_drops(p: QPainter, swap: Swap | None, palette: Palette, *, upright: bool = False) -> None:
    """換順序時包著各欄的水滴。"""
    if swap is None:
        return
    path, middle = QPainterPath(), swap.height / 2
    for piece in swap.pieces():
        points = [(x, middle - h) for x, h in piece] + [(x, middle + h) for x, h in piece[::-1]]
        path.addPolygon([QPointF(y, x) if upright else QPointF(x, y) for x, y in points])
        path.closeSubpath()
    p.fillPath(path, _color(palette.edge, theme.SWAP_FILL * swap.strength))
    paint_glow(p, path, theme.SWAP_GLOW * swap.strength, theme.SWAP_GLOW_SIZE, palette.edge)


@contextmanager
def moved(
    p: QPainter, rect: QRect, provider_id: str, swap: Swap | None, *, upright: bool = False
) -> Iterator[None]:
    """換順序時，這一欄畫在它現在流到的地方。"""
    p.save()
    if swap is not None:
        move, c = swap.move(provider_id), QRectF(rect).center()
        by = QPointF(move.along, move.across)
        p.translate(c + (by.transposed() if upright else by))
        p.scale(move.scale, move.scale)
        p.translate(-c)
    yield
    p.restore()


def rounded(r: QRectF, radius: float) -> QPainterPath:
    path = QPainterPath()
    path.addRoundedRect(r, radius, radius)
    return path


def paint_glow(
    p: QPainter, path: QPainterPath, glow: float, size: int, color: str = "#ffffff"
) -> None:
    """邊框亮起來，再往內漸漸變淡；只畫裡面，視窗大小和吸邊都不用變。"""
    if glow <= 0:
        return
    total = size * (size + 1) / 2
    p.save()
    p.setClipPath(path)
    for reach in range(1, size + 1):  # 線有一半在外面，所以寬度是兩倍
        alpha = theme.GLOW_INNER * glow * (size + 1 - reach) / total
        p.strokePath(path, QPen(_color(color, alpha), 2 * reach))
    p.restore()
    p.strokePath(path, QPen(_color(color, theme.GLOW_RING * glow), theme.GLOW_WIDTH))


def _paint_handle(p: QPainter, locked: bool, palette: Palette, height: int, m: Metrics) -> None:
    x = m.handle_pad_l
    if not locked:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_color(palette.handle))
        p.drawRoundedRect(
            QRectF(x, m.pad_t + 2, m.handle_w, height - m.pad_t - m.pad_b - 4), 1.5, 1.5
        )
        return
    paint_lock(p, x + m.handle_w / 2, height / 2 + 3, palette)


def paint_lock(p: QPainter, cx: float, cy: float, palette: Palette) -> None:
    """鎖頭：U 形鎖環＋方形鎖身。"""
    pen = QPen(_color(palette.text_secondary), 1.4)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    shackle = QPainterPath()
    shackle.moveTo(cx - 3, cy - 2)
    shackle.lineTo(cx - 3, cy - 5)
    shackle.arcTo(QRectF(cx - 3, cy - 8, 6, 6), 180, -180)
    shackle.lineTo(cx + 3, cy - 2)
    p.drawPath(shackle)
    p.drawRoundedRect(QRectF(cx - 4.5, cy - 2, 9, 7), 1.5, 1.5)


def _paint_column(p: QPainter, c: ColumnVM, rect: QRect, palette: Palette, m: Metrics) -> None:
    title_font = font(m.title_px)
    p.setFont(title_font)
    title_color = palette.title_color(c.provider_id)
    title_rect = QRectF(rect.x(), m.pad_t, rect.width(), m.title_h)
    draw_text(p, title_rect, c.title, title_color, palette)
    offset = QFontMetrics(title_font).horizontalAdvance(c.title)
    if c.badge and badge_fits(c, rect.width(), m):
        _paint_badge(p, c.badge, rect.x() + offset + m.badge_gap, title_color, palette, m)
        offset += badge_width(c, m)
    if c.note:
        p.setFont(title_font)  # 畫完標籤字型被換成小字
        color = palette.error_text if c.note_kind is NoteKind.ERROR else palette.text_dim
        draw_text(p, title_rect.adjusted(offset, 0, 0, 0), f" · {c.note}", color, palette)

    y = m.pad_t + m.title_h
    label_w = label_width(c, m)
    for row in c.rows:
        _paint_row(p, row, rect, label_w, y, palette, m)
        y += m.row_h


def _paint_badge(p: QPainter, text: str, x: int, color: str, palette: Palette, m: Metrics) -> None:
    """細框圓角＋粗體小字（參考 2026-11-13 維護者給的樣式），顏色跟欄名一樣。"""
    p.setFont(font(m.badge_px, bold=True))
    w = _metrics(m.badge_px, bold=True).horizontalAdvance(text) + m.badge_pad * 2
    box = QRectF(x + 0.5, m.pad_t + (m.title_h - m.badge_h) / 2 + 0.5, w - 1, m.badge_h - 1)
    p.setPen(QPen(_color(color, 0.7), 1))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(box, 2.5, 2.5)
    draw_text(p, box, text, color, palette, Qt.AlignmentFlag.AlignCenter)


def _paint_row(
    p: QPainter, row: RowVM, rect: QRect, label_w: int, y: int, palette: Palette, m: Metrics
) -> None:
    x = rect.x()
    row_font = font(m.row_px)
    p.setFont(row_font)
    center = y + m.row_h / 2

    draw_text(p, QRectF(x, y, label_w, m.row_h), row.label, palette.text_secondary, palette)

    # 10 格分段進度條
    bx = x + label_w
    top = center - m.seg_h / 2
    p.setPen(Qt.PenStyle.NoPen)
    fill_color = (
        palette.level_color(row.level, stale=row.style is RowStyle.STALE)
        if row.level is not None and row.style is not RowStyle.ERROR
        else None
    )
    for i in range(m.segments):
        seg = QRectF(bx + i * (m.seg_w + m.seg_gap), top, m.seg_w, m.seg_h)
        # 這一格亮多少（0–1）：每 1% 是一格的 1/10，從左往右填
        fraction = min(1.0, max(0.0, row.filled - i))
        if palette.seg_edge > 0 and row.style is not RowStyle.ERROR:
            if fraction < 1:  # 只有細邊，裡面透出玻璃；先畫，亮的部分會蓋過去
                p.setPen(QPen(_color(palette.edge, palette.seg_edge), 1))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(seg.adjusted(0.5, 0.5, -0.5, -0.5), m.seg_radius, m.seg_radius)
                p.setPen(Qt.PenStyle.NoPen)
        else:
            empty = palette.seg_error if row.style is RowStyle.ERROR else palette.seg_empty
            p.setBrush(_color(empty))
            p.drawRoundedRect(seg, m.seg_radius, m.seg_radius)
        if fill_color is None or fraction <= 0:
            continue
        shape = QPainterPath()
        shape.addRoundedRect(seg, m.seg_radius, m.seg_radius)
        p.save()
        p.setClipPath(shape)
        p.setBrush(_color(fill_color))
        p.drawRect(QRectF(seg.x(), seg.y(), seg.width() * fraction, seg.height()))
        p.restore()

    tx = bx + m.bar_w + m.bar_text_gap
    text_rect = QRectF(tx, y, rect.right() + 1 - tx, m.row_h)
    if row.style is RowStyle.ERROR:
        p.setFont(font(m.row_px, bold=True))
        draw_text(p, text_rect, ERROR_MARK, palette.error_mark, palette)
        p.setFont(row_font)
        mark_w = _metrics(m.row_px, bold=True).horizontalAdvance(ERROR_MARK) + ERROR_MARK_GAP
        draw_text(p, text_rect.adjusted(mark_w, 0, 0, 0), row.text, palette.text_dim, palette)
        return
    color = palette.text_dim if row.style in (RowStyle.STALE, RowStyle.EMPTY) else palette.text
    draw_text(p, text_rect, row.text, color, palette)
