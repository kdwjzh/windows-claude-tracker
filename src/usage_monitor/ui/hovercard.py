"""懸停詳細卡（設計稿畫板 3-A）：停留 0.5 秒後在小工具上方出現，顯示確切重置時刻與資料來源。"""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QPoint, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QWidget

from usage_monitor.core.i18n import Lang, t
from usage_monitor.ui.theme import BRIGHT_LEVEL_TEXT, GLASS_METRICS, Level, Palette
from usage_monitor.ui.viewmodel import HoverVM
from usage_monitor.ui.widget.glass import GlassBackdrop, WindowGlass
from usage_monitor.ui.widget.liquid import DROP, Box, Growth
from usage_monitor.ui.widget.painter import draw_text, font, paint_key_hint, paint_panel

PAD = 14
GAP = 6
"""離小工具多遠；玻璃樣式的視窗每邊也多這麼寬，細頸才碰得到小工具。"""
TEXT_FROM = 0.55
"""長到這裡文字才開始淡入。"""
LINE_H = 22
LABEL_W = 70
PERCENT_W = 52
MIN_W = 300
HINT_PX = 12
"""右下角提示的字：比旁邊的「最後更新」大一點、亮一點，才看得到。"""
HINT_GAP = 6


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
        self._glass = WindowGlass(self, main=False, adapt=True)
        self._glass.fell_back.connect(self._drop_margin)
        self._margin = 0

    def set_lang(self, lang: Lang) -> None:
        self._lang = lang

    def set_palette(self, palette: Palette) -> None:
        self._palette = palette
        self.update()

    def set_glass(self, backdrop: GlassBackdrop | None) -> None:
        """小工具的玻璃（None＝一般背景）。"""
        self._drop_margin()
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
        source: QPoint | None = None,
        radius: float = 0,
        follow: bool = False,
    ) -> None:
        """在 anchor（整個小工具，全域座標）上方置中顯示；上方放不下就放下方。

        `follow`：改在 `source`（滑鼠停的那個服務）的正上方。

        `beside`：小工具是直向的，改放在旁邊、朝螢幕中間的那一側。
        `peers`：每個服務的內容。寬度和放哪一側用最大的那張決定，換服務時卡片才不會跑來跑去。
        `source`、`radius`：玻璃樣式從小工具的這一點長出來（全域座標）、小工具的圓角。
        """
        self._vm = vm
        sizes = [self._measure(v) for v in (vm, *peers)]
        size = max(w for w, _ in sizes), sizes[0][1]
        source = source or anchor.center()
        x = (source if follow else anchor.center()).x() - size[0] // 2
        x = min(max(x, screen_area.left()), screen_area.right() - size[0])
        y = anchor.y() - size[1] - GAP
        if anchor.y() - max(h for _, h in sizes) - GAP < screen_area.top():
            y = anchor.bottom() + GAP
        if beside:
            left_half = anchor.center().x() < screen_area.center().x()
            x = anchor.right() + GAP if left_half else anchor.x() - size[0] - GAP
            y = anchor.center().y() - size[1] // 2
            y = max(screen_area.top(), min(y, screen_area.bottom() - size[1]))
        rect = QRect(x, y, *size)
        # 換方向或還沒藏好就再顯示時，視窗上次可能還有邊
        self._margin = GAP if self._glass.waiting else 0
        self._glass.growth = self.growth(rect, anchor, source, radius) if self._margin else None
        self._set_rect(rect)
        self.show()
        self.update()

    @property
    def card_rect(self) -> QRect:
        """卡片本身在螢幕上的範圍，不含玻璃樣式留的邊。"""
        m = self._margin
        return self.geometry().adjusted(m, m, -m, -m)

    def _set_rect(self, card: QRect) -> None:
        m = self._margin
        window = card.adjusted(-m, -m, m, m)
        self.setFixedSize(window.size())
        self.move(window.topLeft())

    def _drop_margin(self) -> None:
        """模糊是整個視窗一起的，留著邊會比卡片大一圈。"""
        card = self.card_rect
        self._glass.growth = None
        if self._margin:
            self._margin = 0
            self._set_rect(card)

    @staticmethod
    def growth(card: QRect, anchor: QRect, source: QPoint, radius: float) -> Growth:
        """卡片從小工具（下拉清單是從按鈕）的 `source` 長出來；都是全域座標。"""
        origin = card.topLeft() - QPoint(GAP, GAP)

        def box(r: QRect) -> Box:
            r = r.translated(-origin)
            return r.x(), r.y(), r.x() + r.width(), r.y() + r.height()

        inset = GLASS_METRICS.radius + DROP
        left, top, right, bottom = box(card)
        widget = box(anchor)
        x, y = source.x() - origin.x(), source.y() - origin.y()
        if widget[1] >= bottom or widget[3] <= top:  # 長條版可能比卡片寬，水滴要在卡片的範圍裡
            x = min(max(x, left + inset), right - inset)
            y = widget[1] if widget[1] >= bottom else widget[3]
        else:
            y = min(max(y, top + inset), bottom - inset)
            x = widget[0] if widget[0] >= right else widget[2]
        return Growth((left, top, right, bottom), widget, radius, (x, y))

    @staticmethod
    def _hint_w(vm: HoverVM) -> int:
        metrics = QFontMetrics(font(HINT_PX))
        key, hint = metrics.horizontalAdvance(vm.hint_key), metrics.horizontalAdvance(vm.hint)
        return key + HINT_GAP * 3 + hint  # 框的左右內距、框和字之間

    def hint_rect(self) -> QRectF:
        """右下角的提示（框＋字）在卡片裡的範圍。"""
        if self._vm is None:
            return QRectF()
        size, width = self.card_rect.size(), self._hint_w(self._vm)
        bottom = size.height() - PAD + 4
        return QRectF(size.width() - PAD - width, bottom - 22, width, 22)

    def _measure(self, vm: HoverVM) -> tuple[int, int]:
        body = QFontMetrics(font(13))
        detail_w = max(
            (body.horizontalAdvance(line.detail) for line in (*vm.lines, *vm.parts)), default=0
        )
        footer_w = QFontMetrics(font(11)).horizontalAdvance(vm.updated or "") + self._hint_w(vm)
        width = max(MIN_W, PAD * 2 + LABEL_W + PERCENT_W + detail_w + 8, PAD * 2 + footer_w + PAD)
        lines = (
            len(vm.lines)
            + len(vm.parts)
            + (1 if vm.error else 0)
            + (0 if vm.lines or vm.error else 1)
        )
        height = PAD + 24 + lines * LINE_H + 12 + 22 + PAD - 4
        return width, height

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 - Qt 的命名
        vm, glass = self._vm, self._glass
        if vm is None or glass.waiting:  # 等玻璃好了再整張出現，不先閃一般的底
            return
        pal = glass.palette if glass.active else self._palette
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.card_rect.size().toTuple()
        if glass.image is not None:
            p.drawImage(self.rect(), glass.image)
            p.setOpacity(min(1.0, max(0.0, (glass.progress - TEXT_FROM) / (0.95 - TEXT_FROM))))
        else:
            paint_panel(p, w, h, pal, blurred=glass.blurred)
        p.translate(self._margin, self._margin)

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
            elif pal.bright and line.level is not None:
                color = BRIGHT_LEVEL_TEXT[line.level]
            text(PAD + LABEL_W, y, PERCENT_W, LINE_H, line.percent, color, left)
            p.setFont(font(13))
            text(PAD + LABEL_W + PERCENT_W, y, w, LINE_H, line.detail, pal.text, left)
            y += LINE_H
        p.setFont(font(13))
        for part in vm.parts:  # 全用灰字：這些不是上限，不能看起來像 5 小時／7 天
            for x, value in (
                (0, part.label),
                (LABEL_W, part.percent),
                (LABEL_W + PERCENT_W, part.detail),
            ):
                text(PAD + x, y, w, LINE_H, value, pal.text_secondary, left)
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
        p.setFont(font(HINT_PX))
        hint = self.hint_rect()
        draw_text(p, hint, vm.hint, pal.text, pal, right)
        key = hint.adjusted(0, 2, 0, -2)
        key.setWidth(QFontMetrics(p.font()).horizontalAdvance(vm.hint_key) + HINT_GAP * 2)
        paint_key_hint(p, key, vm.hint_key, QColor(pal.text))
        p.end()
