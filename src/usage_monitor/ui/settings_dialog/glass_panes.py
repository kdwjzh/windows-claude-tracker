"""儀表板的玻璃（ADR 0013）：卡片、按鈕、下拉選單、側邊欄共用同一種畫法。

樣式表畫不出漸層的亮邊，所以在元件自己畫之前，先在底下畫一塊玻璃；樣式表裡對應的底色和
邊框改成透明。一般樣式不經過這裡。
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QModelIndex, QObject, QPersistentModelIndex, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QComboBox,
    QMenu,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QWidget,
)

from usage_monitor.platform import blur
from usage_monitor.ui import theme

WINDOW_FLAG = "glass"
"""儀表板視窗的屬性：現在是不是玻璃樣式。"""
PANE_FLAG = "glassPane"
"""有玻璃底的元件；樣式表用它把原本的底色拿掉（訊息視窗的按鈕沒有，照舊）。"""
POPUP_RADIUS = 8
"""Windows 裁模糊範圍的圓角。"""


def _white(alpha: float) -> QColor:
    return QColor.fromRgbF(1, 1, 1, min(1.0, alpha))


def paint_glass(
    p: QPainter,
    r: QRectF,
    strength: float = 1.0,
    radius: float = theme.PANE_RADIUS,
    base: str | QColor | None = None,
) -> None:
    """一塊玻璃：中間透、上下緣反光、左邊的亮邊往右淡掉。`base`：先墊的底色。"""
    radius = min(radius, r.height() / 2)
    path = QPainterPath()
    path.addRoundedRect(r, radius, radius)
    if base is not None:
        p.fillPath(path, QColor(base))
    fill = QLinearGradient(r.topLeft(), r.bottomLeft())
    for at, alpha in theme.PANE_FILL:
        fill.setColorAt(at, _white(alpha * strength))
    p.fillPath(path, fill)

    def rim(alpha: float) -> QLinearGradient:
        g = QLinearGradient(r.topLeft(), r.topRight())
        g.setColorAt(0, _white(alpha * strength))
        g.setColorAt(0.45, _white(alpha * strength * 0.55))
        g.setColorAt(1, _white(alpha * strength * 0.25))
        return g

    p.save()
    p.setClipPath(path)
    for width in (8, 5, 3):  # 亮邊往內暈開；線有一半在外面，被裁掉
        p.strokePath(path, QPen(rim(0.10), width))
    p.restore()
    p.strokePath(path, QPen(rim(theme.PANE_RIM), 1.2))


class _Pane(QObject):
    """元件要重畫時，先在底下畫玻璃。"""

    def eventFilter(self, o: QObject, e: QEvent) -> bool:  # noqa: N802 - Qt 的介面
        if not isinstance(o, QWidget) or e.type() != QEvent.Type.Paint:
            return False
        if o.window().property(WINDOW_FLAG):
            p = QPainter(o)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            self._paint(p, o, QRectF(o.rect()).adjusted(1, 1, -1, -1))
            p.end()
        return False

    def _paint(self, p: QPainter, w: QWidget, r: QRectF) -> None:
        if w.objectName() == "card":
            paint_glass(p, r, theme.PANE_CARD, base=theme.DIALOG_GLASS.card)
            return
        strength = theme.PANE_CONTROL
        base = None
        if w.objectName() == "kpi":
            strength = theme.PANE_CARD
        elif not w.isEnabled():
            strength *= 0.4
        elif isinstance(w, QAbstractButton) and w.isDown():
            strength *= 0.7
        elif isinstance(w, (QAbstractButton, QComboBox)) and (w.underMouse() or w.hasFocus()):
            strength *= theme.PANE_HOVER
        if isinstance(w, QAbstractButton) and w.isChecked():
            base = theme.DIALOG_GLASS.accent
        paint_glass(p, r, strength, theme.PANE_CONTROL_RADIUS, base)
        if isinstance(w, QComboBox):  # 樣式表拿掉右邊的灰色方塊時，箭頭也跟著不見
            x, y = r.right() - 15, r.center().y()
            p.setPen(QPen(QColor(theme.DIALOG_GLASS.text), 1.5))
            p.drawPolyline([QPointF(x - 4, y - 2), QPointF(x, y + 2), QPointF(x + 4, y - 2)])


def glass_pane(widget: QWidget) -> None:
    """玻璃樣式時，這個元件的底是一塊玻璃。"""
    widget.setProperty(PANE_FLAG, True)
    widget.setAttribute(Qt.WidgetAttribute.WA_Hover)  # 滑鼠進出時重畫
    widget.installEventFilter(_Pane(widget))


class _Popup(QObject):
    """下拉清單、選單：由 Windows 模糊後面，上面再畫深色玻璃；模糊不了就用不透明的底。"""

    _blurred = False

    def eventFilter(self, o: QObject, e: QEvent) -> bool:  # noqa: N802 - Qt 的介面
        if not isinstance(o, QWidget):
            return False
        if e.type() == QEvent.Type.Show:
            self._blurred = blur.enable(int(o.winId()))
        elif e.type() == QEvent.Type.Paint:
            base = QColor(theme.GLASS.bg if self._blurred else theme.DIALOG_GLASS.popup)
            if self._blurred:
                base.setAlphaF(theme.BLUR_TINT)
            p = QPainter(o)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            r = QRectF(o.rect()).adjusted(0.6, 0.6, -0.6, -0.6)
            paint_glass(p, r, theme.PANE_POPUP, POPUP_RADIUS, base)
            p.end()
            return not isinstance(o, QMenu)  # 選單還要畫自己的項目
        return False


class _GlassItem(QStyledItemDelegate):
    """下拉清單裡選取的那一項也是一塊玻璃。"""

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        plain = QStyleOptionViewItem(option)
        state = QStyle.StateFlag
        if plain.state & state.State_Selected:  # pyright: ignore[reportAttributeAccessIssue]
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            rect = QRectF(plain.rect).adjusted(3, 2, -3, -2)  # pyright: ignore[reportAttributeAccessIssue]
            paint_glass(painter, rect, theme.PANE_CONTROL, theme.PANE_CONTROL_RADIUS)
            painter.restore()
        plain.state &= ~(state.State_Selected | state.State_HasFocus | state.State_MouseOver)  # pyright: ignore[reportAttributeAccessIssue]
        super().paint(painter, plain, index)


def glass_popup(widget: QComboBox | QMenu) -> None:
    """要在清單第一次打開之前呼叫；重複呼叫沒有影響。"""
    popup = widget if isinstance(widget, QMenu) else widget.view().parentWidget()
    if popup is None or popup.property(PANE_FLAG):
        return
    popup.setProperty(PANE_FLAG, True)
    popup.setWindowFlag(Qt.WindowType.FramelessWindowHint)
    popup.setWindowFlag(Qt.WindowType.NoDropShadowWindowHint)
    popup.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    popup.installEventFilter(_Popup(popup))
    if isinstance(widget, QComboBox):
        widget.setItemDelegate(_GlassItem(widget))
