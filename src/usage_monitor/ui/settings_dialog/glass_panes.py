"""儀表板的玻璃（ADR 0013）：卡片、按鈕、下拉選單、側邊欄共用同一種畫法。

樣式表畫不出漸層的亮邊，所以在元件自己畫之前，先在底下畫一塊玻璃；樣式表裡對應的底色和
邊框改成透明。一般樣式不經過這裡。
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QModelIndex, QObject, QPersistentModelIndex, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QMouseEvent, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QComboBox,
    QMenu,
    QMessageBox,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QWidget,
)

from usage_monitor.platform import blur
from usage_monitor.ui import theme
from usage_monitor.ui.settings_dialog.flow import Flow
from usage_monitor.ui.widget.liquid import pour_outline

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
    path: QPainterPath | None = None,
) -> None:
    """一塊玻璃：中間透、上下緣反光、左邊的亮邊往右淡掉。`base`：先墊的底色。
    `path`：在 `r` 裡面的其他形狀，代替圓角矩形。"""
    if path is None:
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


def pour_path(now: QRectF, width: float, neck: float, radius: float) -> QPainterPath:
    """倒到一半的玻璃：兩頭圓、中間有細頸。"""
    points = pour_outline((now.left(), now.right()), width, neck, now.height(), radius)
    y = now.center().y()
    path = QPainterPath()
    top = [QPointF(x, y - h) for x, h in points]
    path.addPolygon(top + [QPointF(x, y + h) for x, h in reversed(points)])
    path.closeSubpath()
    return path


def paint_switch(p: QPainter, r: QRectF, on: bool, flow: Flow) -> None:
    """開關：玻璃軌道，打開時慢慢染上強調色；圓點是一滴會流過去的亮玻璃。"""
    height = r.height() - 5
    width = height * 1.45
    left, right = r.left() + 2.5, r.right() - 2.5 - width
    knob = flow.place(on, QRectF(right if on else left, r.top() + 2.5, width, height))
    tint = QColor(theme.DIALOG_GLASS.accent)
    middle = (knob.center().x() - width / 2 - left) / (right - left)
    tint.setAlphaF(theme.SWITCH_TINT * min(1.0, max(0.0, middle)))
    paint_glass(p, r, 1.0, r.height() / 2, tint)
    round_ = knob.height() / 2
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(0, 0, 0, 60))
    p.drawRoundedRect(knob.translated(0, 1), round_, round_)
    fill = QLinearGradient(knob.topLeft(), knob.bottomLeft())
    for at, alpha in ((0.0, 1.0), (0.45, 0.72), (1.0, 0.92)):
        fill.setColorAt(at, _white(alpha))
    p.setBrush(fill)
    p.drawRoundedRect(knob, round_, round_)


class _Pane(QObject):
    """元件要重畫時，先在底下畫玻璃。"""

    def __init__(self, owner: QWidget, widget: QWidget) -> None:
        super().__init__(owner)
        self._flow = Flow(owner, view=widget)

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
        if w.objectName() == "kpi":
            strength = theme.PANE_CARD
        elif not w.isEnabled():
            strength *= 0.4
        elif isinstance(w, (QAbstractButton, QComboBox)):
            pressed = isinstance(w, QAbstractButton) and w.isDown()
            near = w.underMouse() or w.hasFocus()
            chosen = isinstance(w, QAbstractButton) and w.isCheckable() and w.isChecked()
            states = (("near", near), ("pressed", pressed), ("chosen", chosen))
            self._flow.light([k for k, on in states if on])
            bright = theme.PANE_HOVER
            if isinstance(w, QAbstractButton) and w.isCheckable():
                # 選取的那塊由 glass_selection 畫，才能流到別的按鈕；自己的底慢慢讓開
                strength = theme.NAV_HOVER * (1 - self._flow.glow("chosen"))
                bright = theme.PANE_CONTROL / theme.NAV_HOVER
            press = self._flow.glow("pressed")
            strength *= (1 + (bright - 1) * self._flow.glow("near")) * (1 - 0.3 * press)
            r = r.adjusted(1.5 * press, press, -1.5 * press, -press)  # 按下去微微凹陷
        paint_glass(p, r, strength, theme.PANE_CONTROL_RADIUS)
        if isinstance(w, QComboBox):  # 樣式表拿掉右邊的灰色方塊時，箭頭也跟著不見
            x, y = r.right() - 15, r.center().y()
            p.setPen(QPen(QColor(theme.DIALOG_GLASS.text), 1.5))
            p.drawPolyline([QPointF(x - 4, y - 2), QPointF(x, y + 2), QPointF(x + 4, y - 2)])


def glass_pane(widget: QWidget, owner: QWidget | None = None) -> None:
    """玻璃樣式時，這個元件的底是一塊玻璃。`owner`：元件是 Qt 建立的時候要給，原因見 Flow。"""
    widget.setProperty(PANE_FLAG, True)
    widget.setAttribute(Qt.WidgetAttribute.WA_Hover)  # 滑鼠進出時重畫
    widget.installEventFilter(_Pane(owner or widget, widget))


class _Selection(QObject):
    """幾個按鈕選一個：選取的玻璃畫在它們的上一層，換選項時流過去。"""

    def __init__(self, row: QWidget, radius: float) -> None:
        super().__init__(row)
        self._radius = radius
        self._flow = Flow(row, pour=True)

    def eventFilter(self, o: QObject, e: QEvent) -> bool:  # noqa: N802 - Qt 的介面
        if not isinstance(o, QWidget) or e.type() != QEvent.Type.Paint:
            return False
        if not o.window().property(WINDOW_FLAG):
            return False
        direct = Qt.FindChildOption.FindDirectChildrenOnly
        for button in o.findChildren(QAbstractButton, options=direct):
            if button.isChecked() and button.isVisibleTo(o):
                target = QRectF(button.geometry()).adjusted(1, 1, -1, -1)
                p = QPainter(o)
                p.setRenderHint(QPainter.RenderHint.Antialiasing)
                flow = self._flow
                now = flow.place(button.text(), target)
                path = (
                    pour_path(now, target.width(), flow.neck, self._radius)
                    if flow.flowing
                    else None
                )
                paint_glass(p, now, radius=self._radius, path=path)
                p.end()
                break
        return False


def glass_selection(row: QWidget, radius: float = theme.PANE_CONTROL_RADIUS) -> None:
    """`row` 裡直接放著幾個只能選一個的按鈕。"""
    row.installEventFilter(_Selection(row, radius))


def glass_box(box: QMessageBox) -> None:
    """確認視窗也是玻璃；要在顯示之前呼叫。"""
    box.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    box.setProperty(WINDOW_FLAG, True)
    box.setProperty(PANE_FLAG, True)
    for button in box.buttons():
        glass_pane(button, box)
        button.style().unpolish(button)  # 樣式表已經套過，要重套才會拿掉原本的框
        button.style().polish(button)
    acrylic = blur.enable_titled(int(box.winId()))
    colors = theme.DIALOG_GLASS
    box.installEventFilter(_Background(box, colors.window if acrylic else colors.popup))


class _Background(QObject):
    def __init__(self, box: QWidget, color: str) -> None:
        super().__init__(box)
        self._color = QColor(color)

    def eventFilter(self, o: QObject, e: QEvent) -> bool:  # noqa: N802 - Qt 的介面
        if isinstance(o, QWidget) and e.type() == QEvent.Type.Paint:
            p = QPainter(o)
            p.fillRect(o.rect(), self._color)
            p.end()
        return False


class _Popup(QObject):
    """下拉清單、選單：由 Windows 模糊後面，上面再畫深色玻璃；模糊不了就用不透明的底。"""

    def __init__(self, owner: QWidget, popup: QWidget) -> None:
        super().__init__(owner)  # 不能掛在 popup 下面，原因見 Flow
        self._blurred = False
        self._flow = Flow(owner, view=popup)

    def eventFilter(self, o: QObject, e: QEvent) -> bool:  # noqa: N802 - Qt 的介面
        if not isinstance(o, QWidget):
            return False
        if e.type() == QEvent.Type.Show:
            self._blurred = blur.enable(int(o.winId()))
            self._flow.reset()
        elif e.type() == QEvent.Type.Paint:
            base = QColor(theme.GLASS.bg if self._blurred else theme.DIALOG_GLASS.popup)
            if self._blurred:
                base.setAlphaF(theme.BLUR_TINT)
            p = QPainter(o)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            r = QRectF(o.rect()).adjusted(0.6, 0.6, -0.6, -0.6)
            paint_glass(p, r, theme.PANE_POPUP, POPUP_RADIUS, base)
            if isinstance(o, QMenu):
                self._items(p, o)
            p.end()
            return not isinstance(o, QMenu)  # 選單還要畫自己的項目
        return False

    def _items(self, p: QPainter, menu: QMenu) -> None:
        """滑鼠或鍵盤停著的那一項。"""
        active = menu.activeAction()
        actions = menu.actions()
        self._flow.light([i for i, a in enumerate(actions) if a is active and a.isEnabled()])
        for i, action in enumerate(actions):
            glow = self._flow.glow(i)
            if glow:
                rect = QRectF(menu.actionGeometry(action)).adjusted(1, 1, -1, -1)
                paint_glass(p, rect, theme.PANE_CONTROL * glow, theme.PANE_CONTROL_RADIUS)


class _ListItems(QObject):
    """下拉清單：選取的那一項亮，滑鼠或鍵盤停著的淡，跟側邊欄一樣。"""

    def __init__(self, combo: QComboBox) -> None:
        self._viewport = combo.view().viewport()
        super().__init__(combo)
        self._combo = combo
        self._flow = Flow(combo, view=self._viewport)
        self._current = -1
        self._viewport.setMouseTracking(True)

    def eventFilter(self, o: QObject, e: QEvent) -> bool:  # noqa: N802 - Qt 的介面
        kind = e.type()  # 關閉視窗時 combo 可能已經不在，其他事件不要碰它
        if kind == QEvent.Type.Show:
            self._flow.reset()
            self._current = self._combo.currentIndex()
        elif kind == QEvent.Type.MouseMove and isinstance(e, QMouseEvent):
            self._light(self._combo.view().indexAt(e.position().toPoint()).row())
        elif kind == QEvent.Type.Leave:
            self._light(-1)
        elif kind == QEvent.Type.Paint:
            row = self._combo.view().currentIndex().row()
            if row != self._current:  # 鍵盤上下鍵
                self._current = row
                self._light(row)
            self._paint()
        return False

    def _light(self, row: int) -> None:
        self._flow.light({row} if row >= 0 else ())

    def _paint(self) -> None:
        view, chosen = self._combo.view(), self._combo.currentIndex()
        p = QPainter(self._viewport)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for i in range(self._combo.count()):
            strength = 1.0 if i == chosen else theme.PANE_LIST_HOVER * self._flow.glow(i)
            if strength:
                index = self._combo.model().index(i, self._combo.modelColumn())
                rect = QRectF(view.visualRect(index)).adjusted(3, 2, -3, -2)
                paint_glass(p, rect, strength, theme.PANE_CONTROL_RADIUS)
        p.end()


class _GlassItem(QStyledItemDelegate):
    """只寫字；選取和滑鼠停著的底由 _ListItems 畫。"""

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        plain = QStyleOptionViewItem(option)
        state = QStyle.StateFlag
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
    popup.installEventFilter(_Popup(widget, popup))
    if isinstance(widget, QComboBox):
        widget.setItemDelegate(_GlassItem(widget))
        widget.view().viewport().installEventFilter(_ListItems(widget))
