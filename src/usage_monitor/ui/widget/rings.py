"""圓環版的小工具（ADR 0014）：每個服務一個圓環，排成膠囊形。只畫，不處理事件。

外圈和下面的百分比是短週期，內圈的細弧線是長週期；重置時間看懸停卡。
"""

from __future__ import annotations

from collections.abc import Mapping
from functools import lru_cache, partial

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen

from usage_monitor.core.levels import Level
from usage_monitor.platform import paths
from usage_monitor.ui import theme
from usage_monitor.ui.theme import RING_METRICS, Palette, RingMetrics
from usage_monitor.ui.viewmodel import ColumnVM, RowStyle, WidgetVM
from usage_monitor.ui.widget.painter import (
    Layout,
    draw_text,
    font,
    moved,
    paint_drops,
    paint_lock,
    paint_panel,
)
from usage_monitor.ui.widget.swap import Swap

CENTER = Qt.AlignmentFlag.AlignCenter
TOP = 90 * 16
"""QPainter 的角度：從 3 點鐘方向逆時針算，單位 1/16 度；圓環從 12 點鐘開始。"""


@lru_cache(maxsize=64)
def logo(provider_id: str, dark: bool, px: int) -> QImage | None:
    """服務的官方標誌，縮到 px 像素；沒有圖檔時回傳 None。

    單色標誌有兩個檔：深色背景用 -white，淺色背景用 -black。
    """
    folder = paths.logos_dir()
    for name in (provider_id, f"{provider_id}-{'white' if dark else 'black'}"):
        image = QImage(str(folder / f"{name}.png"))
        if not image.isNull():
            return image.scaled(
                px,
                px,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
    return None


def layout(vm: WidgetVM, *, upright: bool = False, m: RingMetrics = RING_METRICS) -> Layout:
    """`upright`：直向，由上往下排；每一欄跟橫向一樣高，圓環置中。"""
    height = m.pad_t + m.size + m.text_gap + m.text_h + m.pad_b
    if upright:
        top = m.upright_grip_t + m.grip_w + m.upright_grip_b
        step = height + m.upright_gap
        columns = tuple(
            QRect(0, top + i * step, m.upright_w, height) for i in range(len(vm.columns))
        )
        bottom = columns[-1].y() + height if columns else top
        return Layout(m.upright_w, bottom + m.upright_end, columns, radius=m.upright_w / 2)
    x = m.grip_pad_l + m.grip_w + m.grip_pad_r
    rects: list[QRect] = []
    for i in range(len(vm.columns)):
        if i:
            x += m.col_gap
        rects.append(QRect(x, 0, m.size, height))
        x += m.size
    return Layout(width=x + m.pad_r, height=height, columns=tuple(rects), radius=height / 2)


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
    spin: Mapping[str, tuple[float, float]] | None = None,
    upright: bool = False,
    swap: Swap | None = None,
    m: RingMetrics = RING_METRICS,
) -> None:
    """`spin`：provider id → 外圈、內圈轉到幾度（剛拿到新資料時會轉）。"""
    lay = layout(vm, upright=upright, m=m)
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
        radius=lay.radius,
        glow_size=m.glow_size,
    )
    half = m.grip_w / 2
    grip = (
        QPointF(lay.width / 2, m.upright_grip_t + half)
        if upright
        else QPointF(m.grip_pad_l + half, lay.height / 2)
    )
    _paint_grip(p, vm.locked, palette, grip, m)
    paint_drops(p, swap, palette, upright=upright)
    for column, rect in zip(vm.columns, lay.columns, strict=True):
        turn = (spin or {}).get(column.provider_id, (0.0, 0.0))
        with moved(p, rect, column.provider_id, swap, upright=upright):
            _paint_ring(p, column, rect, palette, turn, m)


def _paint_grip(
    p: QPainter, locked: bool, palette: Palette, center: QPointF, m: RingMetrics
) -> None:
    cx, cy = center.x(), center.y()
    if locked:
        paint_lock(p, cx, cy + 3, palette)
        return
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(palette.handle))
    off, r = (m.grip_w - m.grip_dot) / 2, m.grip_dot / 2
    for dx in (-off, off):
        for dy in (-off, off):
            p.drawEllipse(QPointF(cx + dx, cy + dy), r, r)


def _arc(p: QPainter, box: QRectF, width: float, color: QColor, part: float, turn: float) -> None:
    """從 12 點鐘順時針畫 part（0–1）圈。"""
    if part <= 0:
        return
    pen = QPen(color, width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap if part < 1 else Qt.PenCapStyle.FlatCap)
    p.setPen(pen)
    p.drawArc(box, round(TOP - turn * 16), round(-360 * 16 * part))


def core_color(color: QColor) -> QColor:
    """發光弧線中間那條亮線：顏色快要變白。"""
    return QColor.fromRgbF(
        *(c + (1 - c) * 0.6 for c in (color.redF(), color.greenF(), color.blueF()))
    )


def _light_arc(
    p: QPainter, box: QRectF, width: float, color: QColor, part: float, turn: float, core: bool
) -> None:
    """會發光的弧線：外面一圈光暈，中間一條快要變白的亮線（`core`）。"""
    halo = QColor(color)
    for wider, alpha in theme.RING_HALO:
        halo.setAlphaF(alpha)
        _arc(p, box, width + wider, halo, part, turn)
    _arc(p, box, width, color, part, turn)
    if core:
        _arc(p, box, width * 0.4, core_color(color), part, turn)


def _light_color(level: Level, normal: str, palette: Palette) -> str:
    if palette.bright:
        return normal if level is Level.OK else palette.level_color(level)
    return {Level.WARN: theme.RING_LIGHT_WARN, Level.CRIT: theme.RING_LIGHT_CRIT}.get(level, normal)


def _paint_ring(
    p: QPainter,
    c: ColumnVM,
    rect: QRect,
    palette: Palette,
    turn: tuple[float, float],
    m: RingMetrics,
) -> None:
    ring = c.ring
    stale = ring.style is RowStyle.STALE
    outer_turn, inner_turn = (0, 0) if stale else turn  # 沒拿到新資料的不轉
    failed = ring.style is RowStyle.ERROR
    p.setBrush(Qt.BrushStyle.NoBrush)

    half = m.ring_w / 2
    x, y = rect.x() + (rect.width() - m.size) / 2, rect.y() + m.pad_t
    outer = QRectF(x, y, m.size, m.size).adjusted(half, half, -half, -half)
    if failed:
        track = QColor(palette.seg_error)
    elif palette.seg_edge > 0:  # 玻璃：跟長條版的空格子一樣透出後面，不填深色
        track = QColor(palette.edge)
        track.setAlphaF(m.bright_track if palette.bright else m.glass_track)
    else:
        track = QColor(palette.seg_empty)
    p.setPen(QPen(track, m.ring_w))
    p.drawEllipse(outer)
    light = palette.seg_edge > 0 and not stale  # 玻璃樣式才發光
    arc = partial(_light_arc, core=not palette.bright) if light else _arc
    if ring.level is not None:
        normal = ring.level is Level.OK and not stale
        color = (
            palette.title_color(c.provider_id)
            if normal
            else palette.level_color(ring.level, stale=stale)
        )
        if light:
            lights = theme.RING_LIGHT_BRIGHT if palette.bright else theme.RING_LIGHT
            color = _light_color(ring.level, lights.get(c.provider_id, color), palette)
        arc(p, outer, m.ring_w, QColor(color), ring.filled / 10, outer_turn)
    if ring.inner_level is not None:
        if ring.inner_level is not Level.OK:
            color = palette.level_color(ring.inner_level, stale=stale)
        else:
            color = palette.text_dim if stale else palette.text
        if light:
            color = _light_color(ring.inner_level, color, palette)
        inset = m.ring_w + m.inner_gap
        inner = outer.adjusted(inset, inset, -inset, -inset)
        arc(p, inner, m.inner_w, QColor(color), ring.inner_filled / 10, inner_turn)

    dim = ring.style in (RowStyle.STALE, RowStyle.EMPTY)
    dark = QColor(palette.text).lightness() > 127
    image = logo(c.provider_id, dark, round(m.logo_px * p.deviceTransform().m11()))
    if image is not None:  # 品牌規定不能改標誌：任何狀態都用原本的顏色，也不跟著轉
        box = QRectF(0, 0, m.logo_px, m.logo_px)
        box.moveCenter(outer.center())
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawImage(box, image)
    else:
        p.setFont(font(m.letter_px, bold=True))
        letter_color = palette.text_dim if dim or failed else palette.text
        draw_text(p, outer, ring.letter, letter_color, palette, CENTER)

    p.setFont(font(m.text_px, bold=True))
    text_rect = QRectF(x - 4, y + m.size + m.text_gap, m.size + 8, m.text_h)
    text, color = (ring.text, palette.text_dim if dim else palette.text)
    if failed:
        text, color = "!", palette.error_mark
    draw_text(p, text_rect, text, color, palette, CENTER)
