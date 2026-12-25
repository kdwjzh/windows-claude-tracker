"""儀表板的玻璃（ADR 0013）：卡片、按鈕、下拉選單、側邊欄共用同一種畫法。

樣式表畫不出漸層的亮邊，所以在元件自己畫之前，先在底下畫一塊玻璃；樣式表裡對應的底色和
邊框改成透明。一般樣式不經過這裡。
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from PySide6.QtCore import (
    QEvent,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    QPointF,
    QRectF,
    QSize,
    Qt,
    QTimer,
)
from PySide6.QtGui import (
    QColor,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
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
from usage_monitor.ui.widget.liquid import drip_neck, drip_outline, pour_outline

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
    """開關：細的玻璃軌道上有一塊比較高、透明的玻璃；打開時藍光從它透出來，往軌道暈開。

    切換時那塊玻璃拉長、中間變細，流到另一邊再彈一下；變短時會稍微長高，像果凍。
    """
    room = theme.SWITCH_HALO
    width, height = 20.0, r.height() - 2 * room
    left, right = r.left() + room, r.right() - room - width
    top = r.center().y() - height / 2
    knob = flow.place(on, QRectF(right if on else left, top, width, height))
    center = knob.center()
    lit = min(1.0, max(0.0, (center.x() - width / 2 - left) / (right - left)))
    tall = min(1.5, max(0.0, width - knob.width()) * 0.4)
    knob.adjust(0, -tall, 0, tall)
    glow = QColor(theme.SWITCH_GLOW)

    def light(alpha: float) -> QColor:
        return QColor.fromRgbF(glow.redF(), glow.greenF(), glow.blueF(), alpha * lit)

    path = pour_path(knob, width, flow.neck, width / 2)
    for reach in range(1, room + 1):  # 光暈跟著玻璃的形狀，往外變淡；線有一半在裡面
        p.strokePath(path, QPen(light(0.13), 2 * reach))
    track = QRectF(left + 2, center.y() - 8, r.width() - 2 * room - 4, 16)
    round_ = track.height() / 2
    paint_glass(p, track, 1.0, round_)
    spill = QLinearGradient(QPointF(center.x(), 0), QPointF(track.left(), 0))
    spill.setColorAt(0, light(0.8))
    spill.setColorAt(1, light(0.1))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(spill)
    p.drawRoundedRect(track, round_, round_)
    p.fillPath(path, _white(0.24 - 0.08 * lit))
    p.fillPath(path, light(0.45))
    paint_glass(p, knob, 1.3, path=path)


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
        self._flow = Flow(row, sideways=True, pour=theme.POUR)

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


@dataclass
class _Drip:
    """流到一半的清單：內容是一張圖，跟著玻璃的形狀露出來。"""

    items: QPixmap | None
    """None＝還沒拍。"""
    source: QPointF
    """按鈕的中心（清單視窗的座標）；從離它近的那一邊流出來。"""

    def paint(self, p: QPainter, size: QSize, progress: float) -> None:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(0, 0, size.width(), size.height()).adjusted(0.6, 0.6, -0.6, -0.6)
        up = self.source.y() > r.center().y()  # 下面放不下時，清單開在按鈕上面
        points = drip_outline(progress, r.width(), r.height(), POPUP_RADIUS)
        neck = drip_neck(progress)
        root = max(half for along, half in points if along <= POPUP_RADIUS + 1)
        start = min(max(self.source.x(), r.left() + root), r.right() - root)
        left: list[QPointF] = []
        right: list[QPointF] = []
        for along, half in points:
            y = r.bottom() - along if up else r.top() + along
            near = neck * math.exp(-((along / (0.4 * r.height())) ** 2))
            x = r.center().x() + (start - r.center().x()) * near
            if along > POPUP_RADIUS:  # 圓角那一段不能貼著邊，不然會變直角
                x = min(max(x, r.left() + half), r.right() - half)
            left.append(QPointF(x - half, y))
            right.append(QPointF(x + half, y))
        path = QPainterPath()
        path.addPolygon(left + right[::-1])
        path.closeSubpath()
        paint_glass(p, r, theme.PANE_POPUP, base=theme.DIALOG_GLASS.popup, path=path)
        if self.items is None:
            return
        items = QPixmap(self.items)  # 流到哪裡，字就在哪裡慢慢浮出來
        front = points[-1][0]
        fade = (
            QLinearGradient(0, r.bottom() - front, 0, r.bottom())
            if up
            else QLinearGradient(0, r.top() + front, 0, r.top())
        )
        shown = min(1.0, progress * 1.6)
        fade.setColorAt(0, _white(shown * progress))
        fade.setColorAt(0.35, _white(shown))
        q = QPainter(items)
        q.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        q.fillRect(QRectF(0, 0, size.width(), size.height()), fade)
        q.end()
        p.save()
        p.setClipPath(path)
        p.drawPixmap(0, 0, items)
        p.restore()


class _Leaving(QWidget):
    """清單關掉後，替它把玻璃收回按鈕的小視窗；滑鼠點得穿。"""

    def __init__(self, owner: QWidget) -> None:
        flags = Qt.WindowType
        super().__init__(
            owner,
            flags.ToolTip
            | flags.FramelessWindowHint
            | flags.NoDropShadowWindowHint
            | flags.WindowTransparentForInput,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self._drip: _Drip | None = None
        self._flow = Flow(self, theme.POPUP_SHRINK_MS)

    def play(self, popup: QWidget, drip: _Drip) -> None:
        self._drip = drip
        self._flow.run(self.hide)
        self.setGeometry(popup.geometry())
        self.show()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 - Qt 的介面
        if self._drip is not None:
            p = QPainter(self)
            self._drip.paint(p, self.size(), 1 - self._flow.progress)
            p.end()


class _Popup(QObject):
    """下拉清單、選單：像水滴從按鈕流下來，關掉時收回去。

    流的時候底是不透明的，長好才由 Windows 模糊後面、慢慢變透：Windows 只會模糊整個視窗，
    不管玻璃的形狀。模糊不了就一直用不透明的底。
    """

    def __init__(self, owner: QWidget, popup: QWidget, button: QWidget) -> None:
        super().__init__(owner)  # 不能掛在 popup 下面，原因見 Flow
        self._popup = popup
        self._button = button
        self._blurred = False
        self._flow = Flow(owner, view=popup, pour=theme.LIST_POUR)
        self._growth = Flow(owner, theme.POPUP_GROW_MS, view=popup)
        self._drip: _Drip | None = None
        """正在流出來。"""
        self._copying = False
        self._item = 0
        """選單最後停著的那一項。"""
        self._leaving = _Leaving(owner)
        self._animate: dict[Qt.UIEffect, bool] = {}
        if isinstance(popup, QMenu):
            popup.aboutToShow.connect(self._no_effects)

    @property
    def growing(self) -> bool:
        return self._drip is not None and not self._copying

    def _no_effects(self) -> None:
        """Qt 自己的捲動、淡入動畫會先秀出一條空的框。"""
        effect = Qt.UIEffect
        for kind in (effect.UI_AnimateMenu, effect.UI_FadeMenu):
            self._animate[kind] = QApplication.isEffectEnabled(kind)
            QApplication.setEffectEnabled(kind, False)

    def _source(self) -> QPointF:
        button = self._button.mapToGlobal(self._button.rect().center())
        return QPointF(self._popup.mapFromGlobal(button))

    def _copy(self) -> QPixmap:
        """只有項目、沒有底的圖。"""
        self._copying = True
        try:
            return self._popup.grab()
        finally:
            self._copying = False

    def _fill(self) -> None:
        if self._drip is not None:
            self._drip.items = self._copy()

    def eventFilter(self, o: QObject, e: QEvent) -> bool:  # noqa: N802 - Qt 的介面
        if not isinstance(o, QWidget):
            return False
        if e.type() == QEvent.Type.Show:
            for kind, on in self._animate.items():
                QApplication.setEffectEnabled(kind, on)
            self._animate.clear()
            self._leaving.hide()
            self._blurred = False
            self._flow.reset()
            self._growth.reset()
            self._drip = _Drip(None, self._source())
            QTimer.singleShot(0, self, self._fill)  # 現在項目還沒排好，拍出來是空的
            self._growth.run(self._grown)
        elif e.type() == QEvent.Type.Hide:
            if self._blurred:
                blur.disable(int(o.winId()))
            self._growth.stop()
            if self._drip is None and self._button.isVisible():
                self._leaving.play(o, _Drip(self._copy(), self._source()))
            self._drip = None
        elif e.type() == QEvent.Type.Paint:
            p = QPainter(o)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            menu = o if isinstance(o, QMenu) else None
            if self.growing and self._drip is not None:
                self._drip.paint(p, o.size(), self._growth.progress)
                p.end()
                return True
            if not self._copying:
                self._glass(p, QRectF(o.rect()).adjusted(0.6, 0.6, -0.6, -0.6))
            if menu is not None:
                self._items(p, menu)
            p.end()
            return menu is None  # 選單還要畫自己的項目
        return False

    def _grown(self) -> None:
        self._drip = None
        self._blurred = blur.enable(int(self._popup.winId()))
        if self._blurred:
            self._growth.light(["clear"])

    def _glass(self, p: QPainter, r: QRectF) -> None:
        solid, thin = QColor(theme.DIALOG_GLASS.popup), QColor(theme.GLASS.bg)
        clear = self._growth.glow("clear") if self._blurred else 0.0
        base = QColor.fromRgbF(
            solid.redF() + (thin.redF() - solid.redF()) * clear,
            solid.greenF() + (thin.greenF() - solid.greenF()) * clear,
            solid.blueF() + (thin.blueF() - solid.blueF()) * clear,
            1 - (1 - theme.BLUR_TINT) * clear,
        )
        paint_glass(p, r, theme.PANE_POPUP, POPUP_RADIUS, base)

    def _items(self, p: QPainter, menu: QMenu) -> None:
        """滑鼠或鍵盤停著的那一項。"""
        active = menu.activeAction()
        lit = active is not None and active.isEnabled()
        self._flow.light(["near"] if lit else [])
        if lit and active is not None:
            self._item = menu.actions().index(active)
        if self._item < len(menu.actions()):
            spot = menu.actionGeometry(menu.actions()[self._item])
            rect, glow = self._flow.follow(self._item, QRectF(spot).adjusted(1, 1, -1, -1))
            if glow:
                paint_glass(p, rect, theme.PANE_CONTROL * glow, theme.PANE_CONTROL_RADIUS)


class _ListItems(QObject):
    """下拉清單：選取的那一項亮，滑鼠或鍵盤停著的淡，跟側邊欄一樣。"""

    def __init__(self, combo: QComboBox, popup: _Popup) -> None:
        self._viewport = combo.view().viewport()
        super().__init__(combo)
        self._combo = combo
        self._popup = popup
        self._flow = Flow(combo, view=self._viewport, pour=theme.LIST_POUR)
        self._current = self._near = -1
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
        elif kind == QEvent.Type.Paint and self._popup.growing:
            return True  # 還在流：由 _Drip 畫
        elif kind == QEvent.Type.Paint:
            row = self._combo.view().currentIndex().row()
            if row != self._current:  # 鍵盤上下鍵
                self._current = row
                self._light(row)
            self._paint()
        return False

    def _light(self, row: int) -> None:
        if row >= 0:
            self._near = row
        # 停在已經選的那一項時，淡玻璃流過去、融進它裡面
        self._flow.light(["near"] if row >= 0 and row != self._combo.currentIndex() else [])
        self._viewport.update()

    def _paint(self) -> None:
        view, chosen = self._combo.view(), self._combo.currentIndex()
        p = QPainter(self._viewport)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        def spot(row: int) -> QRectF:
            index = self._combo.model().index(row, self._combo.modelColumn())
            return QRectF(view.visualRect(index)).adjusted(3, 2, -3, -2)

        if self._near >= 0:
            rect, glow = self._flow.follow(self._near, spot(self._near))
            if glow:
                paint_glass(p, rect, theme.PANE_LIST_HOVER * glow, theme.PANE_CONTROL_RADIUS)
        if chosen >= 0:
            paint_glass(p, spot(chosen), radius=theme.PANE_CONTROL_RADIUS)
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


def glass_popup(widget: QComboBox | QMenu, button: QWidget | None = None) -> None:
    """要在清單第一次打開之前呼叫；重複呼叫沒有影響。`button`：選單是從哪個按鈕打開的。"""
    popup = widget if isinstance(widget, QMenu) else widget.view().parentWidget()
    if popup is None or popup.property(PANE_FLAG):
        return
    popup.setProperty(PANE_FLAG, True)
    popup.setWindowFlag(Qt.WindowType.FramelessWindowHint)
    popup.setWindowFlag(Qt.WindowType.NoDropShadowWindowHint)
    popup.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    drip = _Popup(widget, popup, button or widget)
    popup.installEventFilter(drip)
    if isinstance(widget, QComboBox):
        widget.setItemDelegate(_GlassItem(widget))
        widget.view().viewport().installEventFilter(_ListItems(widget, drip))
