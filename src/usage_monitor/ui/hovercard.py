"""懸停詳細卡（設計稿畫板 3-A）：停留 0.5 秒後在小工具上方出現，顯示確切重置時刻與資料來源。"""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QPoint, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QWidget

from usage_monitor.core.i18n import Lang, t
from usage_monitor.ui.theme import GLASS, Level, Palette
from usage_monitor.ui.viewmodel import HoverVM
from usage_monitor.ui.widget.glass import GlassBackdrop, WindowGlass
from usage_monitor.ui.widget.painter import draw_text, font, paint_panel

PAD = 14
GAP = 6
LINE_H = 22
LABEL_W = 70
PERCENT_W = 52
MIN_W = 300


class HoverCard(QWidget):
    def __init__(self, palette: Palette) -> None:
        super().__init__(
            None,
            Qt.WindowType.ToolTip
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._palette = palette
        self._lang = Lang.ZH_TW
        self._vm: HoverVM | None = None
        self._glass = WindowGlass(self, main=False)

    def set_lang(self, lang: Lang) -> None:
        self._lang = lang

    def set_palette(self, palette: Palette) -> None:
        self._palette = palette
        self.update()

    def set_glass(self, backdrop: GlassBackdrop | None) -> None:
        """小工具的玻璃（None＝一般背景）。"""
        self._glass.attach(backdrop)

    def showEvent(self, event) -> None:  # noqa: N802 - Qt 的命名
        super().showEvent(event)
        self._glass.shown()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._glass.hidden()

    def moveEvent(self, event) -> None:  # noqa: N802
        super().moveEvent(event)
        self._glass.moved()

    def show_for(
        self,
        vm: HoverVM,
        anchor: QRect,
        screen_area: QRect,
        beside: bool = False,
        peers: Sequence[HoverVM] = (),
    ) -> None:
        """在 anchor（整個小工具，全域座標）上方置中顯示；上方放不下就放下方。

        `beside`：小工具是直向的，改放在旁邊、朝螢幕中間的那一側。
        `peers`：每個服務的內容。寬度和放哪一側用最大的那張決定，換服務時卡片才不會跑來跑去。
        """
        self._vm = vm
        sizes = [self._measure(v) for v in (vm, *peers)]
        size = max(w for w, _ in sizes), sizes[0][1]
        self.setFixedSize(size[0], size[1])
        x = anchor.center().x() - size[0] // 2
        x = min(max(x, screen_area.left()), screen_area.right() - size[0])
        y = anchor.y() - size[1] - GAP
        if anchor.y() - max(h for _, h in sizes) - GAP < screen_area.top():
            y = anchor.bottom() + GAP
        if beside:
            left_half = anchor.center().x() < screen_area.center().x()
            x = anchor.right() + GAP if left_half else anchor.x() - size[0] - GAP
            y = anchor.center().y() - size[1] // 2
            y = max(screen_area.top(), min(y, screen_area.bottom() - size[1]))
        self.move(QPoint(x, y))
        self.show()
        self.update()

    def _measure(self, vm: HoverVM) -> tuple[int, int]:
        body = QFontMetrics(font(13))
        detail_w = max((body.horizontalAdvance(line.detail) for line in vm.lines), default=0)
        width = max(MIN_W, PAD * 2 + LABEL_W + PERCENT_W + detail_w + 8)
        lines = len(vm.lines) + (1 if vm.error else 0) + (0 if vm.lines or vm.error else 1)
        height = PAD + 24 + lines * LINE_H + 12 + 22 + PAD - 4
        return width, height

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 - Qt 的命名
        vm, glass = self._vm, self._glass
        if vm is None or glass.waiting:  # 等玻璃好了再整張出現，不先閃一般的底
            return
        pal = GLASS if glass.active else self._palette
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        paint_panel(p, w, h, pal, glass=glass.image, blurred=glass.blurred)

        def text(x: int, y: int, width: int, height: int, value: str, color: str, align) -> None:
            draw_text(p, QRectF(x, y, width, height), value, color, pal, align)

        left = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        right = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        inner = w - PAD * 2
        y = PAD
        p.setFont(font(14, bold=True))
        text(PAD, y, inner, 22, vm.title, pal.text, left)
        if vm.source:
            p.setFont(font(11))
            text(PAD, y, inner, 22, vm.source, pal.text_secondary, right)
        y += 24

        for line in vm.lines:
            p.setFont(font(13))
            text(PAD, y, LABEL_W, LINE_H, line.label, pal.text_secondary, left)
            p.setFont(font(13, bold=True))
            color = pal.level_color(line.level) if line.level is not None else pal.text_dim
            if glass.active and line.level is Level.CRIT:
                color = pal.error_text  # 進度條的紅色當文字，在亮的玻璃上對比不到 4.5
            text(PAD + LABEL_W, y, PERCENT_W, LINE_H, line.percent, color, left)
            p.setFont(font(13))
            text(PAD + LABEL_W + PERCENT_W, y, w, LINE_H, line.detail, pal.text, left)
            y += LINE_H
        if vm.error:
            p.setFont(font(12))
            text(PAD, y, inner, LINE_H, vm.error, pal.error_text, left)
            y += LINE_H
        if not vm.lines and not vm.error:
            p.setFont(font(12))
            text(PAD, y, inner, LINE_H, t(self._lang, "loading"), pal.text_dim, left)
            y += LINE_H

        y += 6
        p.setPen(QPen(QColor(pal.divider), 1))
        p.drawLine(PAD, y, w - PAD, y)
        y += 6
        p.setFont(font(11))
        text(PAD, y, inner, 22, vm.updated or "", pal.text_secondary, left)
        text(PAD, y, inner, 22, vm.hint, pal.text_secondary, right)
        p.end()
