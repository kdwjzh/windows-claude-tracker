"""用量頁的卡片排版：依寬度排成 1／2／3 欄（ui.usage_vm.column_count），閱讀順序左到右、上到下。

也負責接收拖拉（卡片的把手開始拖，見 usage_page.DragGrip）：顯示插入線、
靠近捲動區上下邊緣時自動捲動，放開時發出 `dropped`，由儀表板存成新的順序。
"""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent, QResizeEvent
from PySide6.QtWidgets import QGridLayout, QScrollArea, QWidget

from usage_monitor.ui.theme import DROP_LINE, DROP_LINE_WIDTH, DROP_SCROLL_EDGE
from usage_monitor.ui.usage_vm import MAX_COLUMNS, column_count

SPACING = 12
CARD_MIME = "application/x-usage-monitor-card"
"""拖拉卡片時的資料格式，內容是監控對象代碼（UTF-8）。"""
_SCROLL_STEP = 20
_SCROLL_MS = 40


class UsageGrid(QWidget):
    dropped = Signal(str, str, bool)
    """(拖的卡片, 放在哪張卡片旁邊, 是否放在它後面)。"""

    def __init__(self) -> None:
        super().__init__()
        self.setAcceptDrops(True)
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(SPACING)
        self._cards: list[tuple[str, QWidget]] = []
        self.columns = 0
        self.indicator = QWidget(self)
        self.indicator.setStyleSheet(f"background: {DROP_LINE}; border-radius: 1px;")
        self.indicator.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.indicator.hide()
        self._scroll_by = 0
        self._scroll_timer = QTimer(self)
        self._scroll_timer.setInterval(_SCROLL_MS)
        self._scroll_timer.timeout.connect(self._auto_scroll)

    def set_cards(self, cards: Sequence[tuple[str, QWidget]]) -> None:
        """要顯示的卡片（監控對象代碼, 卡片），依順序；不在清單裡的卡片由呼叫端隱藏。"""
        if list(cards) != self._cards:
            self._cards = list(cards)
            self._relayout(force=True)

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 - Qt 的命名
        super().resizeEvent(event)
        self._relayout()

    def _relayout(self, force: bool = False) -> None:
        columns = column_count(self.width(), len(self._cards), SPACING)
        if columns == self.columns and not force:
            return  # 欄數沒變就不重排，拖拉視窗時才不會一直閃
        while self._grid.count():
            self._grid.takeAt(0)
        for i, (_, card) in enumerate(self._cards):
            self._grid.addWidget(card, i // columns, i % columns, Qt.AlignmentFlag.AlignTop)
        for column in range(MAX_COLUMNS):
            self._grid.setColumnStretch(column, 1 if column < columns else 0)
        self.columns = columns

    # ---------------------------------------------------------------- 拖拉

    def target_at(self, pos: QPoint) -> tuple[str, bool] | None:
        """放在哪張卡片的前或後：離 `pos` 最近的卡片；一欄時看上下半，多欄時看左右半。"""
        best: tuple[int, str, QWidget] | None = None
        for pid, card in self._cards:
            rect = card.geometry()
            dx = max(rect.left() - pos.x(), 0, pos.x() - rect.right())
            dy = max(rect.top() - pos.y(), 0, pos.y() - rect.bottom())
            if best is None or dx * dx + dy * dy < best[0]:
                best = (dx * dx + dy * dy, pid, card)
        if best is None:
            return None
        center = best[2].geometry().center()
        after = pos.y() > center.y() if self.columns <= 1 else pos.x() > center.x()
        return best[1], after

    def _show_indicator(self, target: tuple[str, bool]) -> None:
        card = dict(self._cards)[target[0]]
        rect = card.geometry()
        gap = (SPACING + DROP_LINE_WIDTH) // 2
        if self.columns <= 1:
            y = rect.bottom() + gap - DROP_LINE_WIDTH if target[1] else rect.top() - gap
            self.indicator.setGeometry(rect.left(), max(y, 0), rect.width(), DROP_LINE_WIDTH)
        else:
            x = rect.right() + gap - DROP_LINE_WIDTH if target[1] else rect.left() - gap
            self.indicator.setGeometry(max(x, 0), rect.top(), DROP_LINE_WIDTH, rect.height())
        self.indicator.raise_()
        self.indicator.show()

    def _scroll_area(self) -> QScrollArea | None:
        parent = self.parentWidget()
        while parent is not None and not isinstance(parent, QScrollArea):
            parent = parent.parentWidget()
        return parent

    def _update_scroll(self, pos: QPoint) -> None:
        """靠近捲動區上下 DROP_SCROLL_EDGE px 時持續捲動（滑鼠不動也會捲）。"""
        area = self._scroll_area()
        self._scroll_by = 0
        if area is not None:
            y = self.mapTo(area.viewport(), pos).y()
            if y < DROP_SCROLL_EDGE:
                self._scroll_by = -_SCROLL_STEP
            elif y > area.viewport().height() - DROP_SCROLL_EDGE:
                self._scroll_by = _SCROLL_STEP
        if self._scroll_by:
            self._scroll_timer.start()
        else:
            self._scroll_timer.stop()

    def _auto_scroll(self) -> None:
        area = self._scroll_area()
        if area is not None:
            bar = area.verticalScrollBar()
            bar.setValue(bar.value() + self._scroll_by)

    def _end_drag(self) -> None:
        self.indicator.hide()
        self._scroll_timer.stop()

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802 - Qt 的命名
        if event.mimeData().hasFormat(CARD_MIME):
            event.acceptProposedAction()

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:  # noqa: N802 - Qt 的命名
        pos = event.position().toPoint()
        target = self.target_at(pos)
        if target is None:
            self._end_drag()
            return
        self._show_indicator(target)
        self._update_scroll(pos)
        event.acceptProposedAction()

    def dragLeaveEvent(self, event: object) -> None:  # noqa: N802 - Qt 的命名
        self._end_drag()

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802 - Qt 的命名
        self._end_drag()
        target = self.target_at(event.position().toPoint())
        pid = bytes(event.mimeData().data(CARD_MIME).data()).decode()
        if target is not None and pid:
            event.acceptProposedAction()
            self.dropped.emit(pid, target[0], target[1])
