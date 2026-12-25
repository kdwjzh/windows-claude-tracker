"""「小工具版面」的樣本：畫出真的小工具（示範數字），點一下就換成那個版面。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QAbstractButton

from usage_monitor.core.i18n import Lang
from usage_monitor.core.models import ProviderState, Usage, Window
from usage_monitor.ui import theme
from usage_monitor.ui.settings_dialog.flow import Flow
from usage_monitor.ui.settings_dialog.glass_panes import paint_glass, paint_hover
from usage_monitor.ui.theme import DialogPalette
from usage_monitor.ui.viewmodel import WidgetVM, build_widget_vm
from usage_monitor.ui.widget import painter, rings

PAD = 14
NAME_H = 24


def sample_vm(lang: Lang) -> WidgetVM:
    now = datetime(2026, 1, 1, tzinfo=UTC)

    def state(pid: str, session: float, long: float) -> ProviderState:
        usage = Usage(
            Window(True, session, now + timedelta(hours=2, minutes=13), "5h"),
            Window(True, long, now + timedelta(days=4, hours=3), "7d"),
            now,
        )
        return ProviderState(pid, usage, None, False, None)

    states = {"claude": state("claude", 42, 18), "codex": state("codex", 76, 35)}
    return build_widget_vm([("claude", "Claude"), ("codex", "Codex")], states, now, lang=lang)


class LayoutSample(QAbstractButton):
    def __init__(self, layout: str, name: str, palette: DialogPalette, lang: Lang) -> None:
        super().__init__()
        self.setText(name)
        self.setAccessibleName(name)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)  # 滑鼠進出時重畫
        self._vm = sample_vm(lang)
        self._draw = rings if layout == "rings" else painter
        self._palette = palette
        self._flow = Flow(self)

    def set_palette(self, palette: DialogPalette) -> None:
        self._palette = palette
        self.update()

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt 的命名
        tallest = max(m.layout(self._vm).height for m in (painter, rings))
        return QSize(160, PAD + tallest + 8 + NAME_H + 6)  # 寬度由版面平分

    def _glass_panel(self, lay: painter.Layout) -> QImage:
        """玻璃的底：樣本後面沒有真的畫面可以折射，用深色半透明代替，形狀跟真的一樣。"""
        ratio = self.devicePixelRatio()
        image = QImage(
            round(lay.width * ratio),
            round(lay.height * ratio),
            QImage.Format.Format_ARGB32_Premultiplied,
        )
        image.fill(Qt.GlobalColor.transparent)
        tint, edge = QColor(theme.GLASS.bg), QColor("#ffffff")
        tint.setAlphaF(theme.BLUR_TINT)
        edge.setAlphaF(theme.BLUR_EDGE)
        p = QPainter(image)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(ratio, ratio)
        p.setPen(edge)
        p.setBrush(tint)
        radius = theme.GLASS_METRICS.radius if lay.radius is None else lay.radius
        p.drawRoundedRect(QRectF(0.5, 0.5, lay.width - 1, lay.height - 1), radius, radius)
        p.end()
        return image

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        pal, on = self._palette, self.isChecked()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        strong = on or self.underMouse() or self.hasFocus()
        if pal == theme.DIALOG_GLASS:  # 跟側邊欄一樣：選了的亮，其他的淡
            states = (("near", strong), ("mouse", self.underMouse() and not on), ("chosen", on))
            self._flow.light([k for k, lit in states if lit])
            # 選了的那塊由 glass_selection 畫，會流過去；自己的底慢慢讓開，不會突然不見
            more = (theme.PANE_CONTROL - theme.NAV_HOVER) * self._flow.glow("near")
            strength = (theme.NAV_HOVER + more) * (1 - self._flow.glow("chosen"))
            box = QRectF(self.rect()).adjusted(1, 1, -1, -1)
            paint_glass(p, box, strength)
            paint_hover(p, box, self._flow.glow("mouse"), theme.PANE_RADIUS)
            p.setPen(QColor(pal.text if on else pal.text_secondary))
        else:
            width = 2 if on else 1
            p.setPen(QPen(QColor(pal.accent if strong else pal.control_border), width))
            p.setBrush(QColor(pal.control))
            half = width / 2
            p.drawRoundedRect(QRectF(self.rect()).adjusted(half, half, -half, -half), 8, 8)
            p.setPen(QColor(pal.accent if on else pal.text))
        name = QRectF(0, self.height() - NAME_H - 6, self.width(), NAME_H)
        p.drawText(name, Qt.AlignmentFlag.AlignCenter, self.text())

        lay = self._draw.layout(self._vm)
        scale = min(1.0, (self.width() - 2 * PAD) / lay.width)  # 視窗窄的時候縮小
        room = name.top() - PAD
        p.translate((self.width() - lay.width * scale) / 2, PAD + (room - lay.height * scale) / 2)
        p.scale(scale, scale)
        colors = theme.dialog_levels(pal)
        glass = self._glass_panel(lay) if colors is theme.GLASS else None
        self._draw.paint(p, self._vm, colors, glass=glass)
        p.end()
