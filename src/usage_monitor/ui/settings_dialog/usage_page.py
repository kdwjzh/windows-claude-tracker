"""儀表板「用量」頁：每個 AI 監控對象一張卡片（ADR 0010）。

由上到下：標題列（服務名稱＋方案標籤；Antigravity 另有分組切換）、目前數字、三張數字卡、
本期配速、熱力圖｜5h 視窗、跟前幾期比。各列高度固定，同一列的卡片才對齊。
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QMouseEvent, QResizeEvent
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QHBoxLayout,
    QLabel,
    QMenu,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from usage_monitor.core.i18n import Lang, t
from usage_monitor.ui.settings_dialog.charts import (
    HeatChart,
    OverlayChart,
    PaceChart,
    WindowCalendarChart,
)
from usage_monitor.ui.theme import HEADER_ROW_HEIGHT, KPI_HEIGHT, DialogPalette, dialog_levels
from usage_monitor.ui.usage_vm import KpiVM, ServiceUsageVM


def _label(text: str, name: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName(name)
    label.setWordWrap(True)
    return label


class ElidedLabel(QLabel):
    """只顯示一行，放不下的結尾用「…」，完整文字放在滑鼠提示裡。

    數字卡高度固定（同一列的卡片才對齊），換行的話第二行會被切掉（2026-12-04 實測）。
    """

    def __init__(self, name: str) -> None:
        super().__init__()
        self.setObjectName(name)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._full = ""

    def set_full_text(self, text: str) -> None:
        self._full = text
        self._elide()

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 - Qt 的命名
        super().resizeEvent(event)
        self._elide()

    def _elide(self) -> None:
        shown = self.fontMetrics().elidedText(
            self._full, Qt.TextElideMode.ElideRight, self.contentsRect().width()
        )
        self.setText(shown)
        self.setToolTip("" if shown == self._full else self._full)


class KpiBox(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("kpi")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.title = ElidedLabel("cardSubtitle")
        self.value = ElidedLabel("kpiValue")
        self.detail = ElidedLabel("cardSubtitle")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(2)
        for w in (self.title, self.value, self.detail):
            lay.addWidget(w)

    def set_vm(self, vm: KpiVM) -> None:
        self.title.set_full_text(vm.title)
        self.value.set_full_text(vm.value)
        self.detail.set_full_text(vm.detail)


class KpiRow(QWidget):
    """三張數字卡（只放小工具沒有的資訊）。"""

    def __init__(self) -> None:
        super().__init__()
        self.setFixedHeight(KPI_HEIGHT)
        self.boxes = (KpiBox(), KpiBox(), KpiBox())
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        for box in self.boxes:
            lay.addWidget(box, 1)

    def set_vms(self, vms: tuple[KpiVM, ...]) -> None:
        for box, vm in zip(self.boxes, vms, strict=False):
            box.set_vm(vm)


def _segment(text: str) -> QToolButton:
    button = QToolButton()
    button.setObjectName("segment")
    button.setText(text)
    button.setCheckable(True)
    return button


def _row(*widgets: QWidget, stretch_first: bool = True) -> QWidget:
    row = QWidget()
    lay = QHBoxLayout(row)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(4)
    for i, w in enumerate(widgets):
        lay.addWidget(w, 1 if stretch_first and i == 0 else 0)
    return row


class DragGrip(QLabel):
    """卡片左上角的拖拉把手。

    不用 QDrag：在 Windows 上系統拖拉期間 Qt 的事件迴圈會停住（計時器不跑、滑鼠不動就沒有事件、
    滾輪也沒用），拖到邊緣不會自動捲動（2026-12-04 實測）。改成按住把手時自己回報滑鼠位置，
    由 UsageGrid 畫插入線、自動捲動、放開時排序。
    """

    moved = Signal(QPoint)
    """拖拉中，滑鼠的螢幕座標（超過系統的拖拉距離才開始送）。"""
    released = Signal(QPoint)
    """拖拉後放開，滑鼠的螢幕座標（沒拖動就放開不送）。"""

    def __init__(self, hint: str) -> None:
        super().__init__("⠿")
        self.setObjectName("cardSubtitle")
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setToolTip(hint)
        self._press: QPoint | None = None
        self.dragging = False

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt 的命名
        if event.button() == Qt.MouseButton.LeftButton:
            self._press = event.position().toPoint()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt 的命名
        if self._press is None:
            return
        moved = (event.position().toPoint() - self._press).manhattanLength()
        if self.dragging or moved >= QApplication.startDragDistance():
            self.dragging = True
            self.moved.emit(event.globalPosition().toPoint())

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt 的命名
        if self.dragging:
            self.released.emit(event.globalPosition().toPoint())
        self._press = None
        self.dragging = False
        self.setCursor(Qt.CursorShape.OpenHandCursor)


ORDER_ACTIONS = ("first", "prev", "next", "last")


class UsagePanel(QWidget):
    group_chosen = Signal(str)
    """使用者點了分組切換鈕（Antigravity）：儀表板用這個分組重算這張卡片。"""
    order_action = Signal(str)
    """「⋯」選單：first／prev／next／last 或 reset（恢復預設順序）。"""

    def __init__(self, provider_id: str, title: str, palette: DialogPalette, lang: Lang) -> None:
        super().__init__()
        self.setObjectName("card")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.provider_id = provider_id
        self.group: str | None = None
        """選了哪個分組只存在記憶體，關掉儀表板就回到預設。"""
        self._lang = lang
        empty = t(lang, "usage_no_data")

        self.title = _label(title, "cardTitle")
        self.title.setWordWrap(False)
        self.badge = QLabel()
        self.groups_box = QWidget()
        self._groups_lay = QHBoxLayout(self.groups_box)
        self._groups_lay.setContentsMargins(0, 0, 0, 0)
        self._groups_lay.setSpacing(4)
        self._group_buttons: dict[str, QToolButton] = {}
        self._group_names: tuple[str, ...] = ()
        title_row = QWidget()
        title_row.setFixedHeight(HEADER_ROW_HEIGHT)
        tl = QHBoxLayout(title_row)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(6)
        self.grip = DragGrip(t(lang, "usage_drag_hint"))
        tl.addWidget(self.grip)
        tl.addWidget(self.title)
        tl.addWidget(self.badge)
        tl.addStretch(1)
        tl.addWidget(self.groups_box)
        self.order_menu = QMenu(self)
        self.order_items = {
            how: self.order_menu.addAction(t(lang, f"usage_move_{how}")) for how in ORDER_ACTIONS
        }
        for how, item in self.order_items.items():
            item.triggered.connect(lambda _=False, h=how: self.order_action.emit(h))
        self.order_menu.addSeparator()
        reset = self.order_menu.addAction(t(lang, "usage_order_reset"))
        reset.triggered.connect(lambda: self.order_action.emit("reset"))
        self.more = QToolButton()
        self.more.setObjectName("segment")
        self.more.setText("⋯")
        self.more.setToolTip(t(lang, "usage_order_menu"))
        self.more.setMenu(self.order_menu)
        self.more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.more.setStyleSheet("QToolButton::menu-indicator { image: none; width: 0px; }")
        tl.addWidget(self.more)

        self.current = _label("", "valueLabel")
        self.error = _label("", "statusError")
        self.status = QWidget()
        sl = QVBoxLayout(self.status)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(4)
        sl.addWidget(self.current)
        sl.addWidget(self.error)
        sl.addStretch(1)

        self.kpis = KpiRow()
        self.pace_title = _label("", "cardSubtitle")
        self.pace = PaceChart(palette, empty, lang)
        self.hours_title = _label("", "cardSubtitle")
        self.view_heat = _segment(t(lang, "usage_view_heat"))
        self.view_windows = _segment(t(lang, "usage_view_windows"))
        self.view_heat.setChecked(True)  # 選哪個只存在記憶體，關掉儀表板就回到熱力圖
        views = QButtonGroup(self)
        views.addButton(self.view_heat)
        views.addButton(self.view_windows)
        views.buttonToggled.connect(lambda *_: self._apply_view())
        self.hours_header = _row(self.hours_title, self.view_heat, self.view_windows)
        self.hours_header.setFixedHeight(HEADER_ROW_HEIGHT)
        self.heat = HeatChart(palette, empty, lang)
        self.calendar = WindowCalendarChart(palette, empty, lang)
        self.overlay_title = _label("", "cardSubtitle")
        self.overlay = OverlayChart(palette, empty, lang)
        self._has_calendar = False
        self._shown = False

        self.details = QWidget()
        dl = QVBoxLayout(self.details)
        dl.setContentsMargins(0, 0, 0, 0)
        dl.setSpacing(6)
        for w in (self.kpis, self.pace_title, self.pace):
            dl.addWidget(w)
        dl.addSpacing(6)
        for w in (self.hours_header, self.heat, self.calendar):
            dl.addWidget(w)
        dl.addSpacing(6)
        for w in (self.overlay_title, self.overlay):
            dl.addWidget(w)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 12, 18, 12)
        lay.setSpacing(6)
        for w in (title_row, self.status, self.details):
            lay.addWidget(w)
        lay.addStretch(1)
        # 放進版面之後才設定顯示（沒有父元件的 QLabel 會被開成獨立視窗，見 SettingCard）
        self.error.setVisible(False)
        self.badge.setVisible(False)
        self.details.setVisible(False)
        self.calendar.setVisible(False)
        self.set_palette(palette)

    def set_vm(self, vm: ServiceUsageVM) -> None:
        self.badge.setText(vm.badge or "")
        self.badge.setVisible(vm.badge is not None)
        self._set_groups(vm.groups, vm.group)
        self.current.setText(
            "\n".join(f"{line.label}  {line.percent} · {line.detail}" for line in vm.lines)
        )
        self.current.setVisible(bool(vm.lines))
        self.error.setText(vm.error or "")
        self.error.setVisible(vm.error is not None)
        self._shown = vm.kpis is not None
        self.details.setVisible(self._shown)
        self.kpis.set_vms(vm.kpis or ())
        self.pace_title.setText(vm.pace_title)
        self.pace.set_vm(vm.pace)
        self.hours_title.setText(vm.hours_title)
        self.heat.set_vm(vm.heat)
        self.heat.set_empty_text(vm.hours_empty)
        self.calendar.set_vm(vm.calendar)
        self.calendar.set_empty_text(vm.hours_empty)
        self._has_calendar = vm.calendar is not None
        self.view_heat.setVisible(self._has_calendar)
        self.view_windows.setVisible(self._has_calendar)
        self._apply_view()
        self.overlay_title.setText(vm.overlay_title)
        self.overlay.set_vm(vm.overlay)

    def status_height(self) -> int:
        """目前數字區塊在現在的寬度下需要多高（換行文字的建議高度在 Windows 上會多算行數）。"""
        lay = self.status.layout()
        assert lay is not None
        return lay.totalHeightForWidth(self.status.width())

    def set_position(self, index: int, count: int) -> None:
        """第幾張（從 0 起）／共幾張：在兩端時對應的選單項目不能按；只有一張就不顯示把手。"""
        self.grip.setVisible(count > 1)
        self.order_items["first"].setEnabled(index > 0)
        self.order_items["prev"].setEnabled(index > 0)
        self.order_items["next"].setEnabled(index < count - 1)
        self.order_items["last"].setEnabled(index < count - 1)

    def _set_groups(self, names: tuple[str, ...], chosen: str | None) -> None:
        """分組切換鈕（「Gem｜C/G」）：分組清單變了才重建。"""
        if names != self._group_names:
            for button in self._group_buttons.values():
                self._groups_lay.removeWidget(button)
                button.deleteLater()
            self._group_buttons = {}
            buttons = QButtonGroup(self.groups_box)
            for name in names:
                button = _segment(name)
                button.clicked.connect(lambda _=False, n=name: self._choose(n))
                buttons.addButton(button)
                self._groups_lay.addWidget(button)
                self._group_buttons[name] = button
            self._group_names = names
        for name, button in self._group_buttons.items():
            button.setChecked(name == chosen)
        self.groups_box.setVisible(bool(names))
        self.group = chosen

    def _choose(self, name: str) -> None:
        self.group = name
        self.group_chosen.emit(name)

    def _apply_view(self) -> None:
        """熱力圖或 5h 視窗；沒有短週期的服務只有熱力圖。"""
        windows = self._has_calendar and self.view_windows.isChecked()
        self.heat.setVisible(self._shown and not windows)
        self.calendar.setVisible(self._shown and windows)

    def set_palette(self, palette: DialogPalette) -> None:
        color = dialog_levels(palette).title_color(self.provider_id)
        self.title.setStyleSheet(f"color: {color};")
        self.badge.setStyleSheet(
            f"color: {color}; border: 1px solid {color}; border-radius: 3px;"
            " font-size: 10px; padding: 0 3px;"
        )
        for chart in (self.pace, self.heat, self.calendar, self.overlay):
            chart.set_palette(palette)
