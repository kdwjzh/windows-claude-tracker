"""用量頁的卡片排版：依寬度排成 1／2／3 欄（ui.usage_vm.column_count），閱讀順序左到右、上到下。

也負責拖拉排序（卡片的把手回報滑鼠位置，見 usage_page.DragGrip）：顯示插入線、
靠近捲動區上下邊緣時自動捲動，放開時發出 `dropped`，由儀表板存成新的順序。
"""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QHideEvent, QResizeEvent
from PySide6.QtWidgets import QGridLayout, QScrollArea, QWidget

from usage_monitor.ui.settings_dialog.card_flow import CardFlow
from usage_monitor.ui.theme import DROP_LINE, DROP_LINE_WIDTH, DROP_SCROLL_EDGE
from usage_monitor.ui.usage_vm import MAX_COLUMNS, column_count

SPACING = 12
_SCROLL_STEP = 20
_SCROLL_MS = 40


class UsageGrid(QWidget):
    dropped = Signal(str, str, bool)
    """(拖的卡片, 放在哪張卡片旁邊, 是否放在它後面)。"""
    laid_out = Signal()
    """卡片或寬度變了（卡片寬度可能跟著變）：儀表板據此重新對齊同一列卡片的高度。"""

    def __init__(self) -> None:
        super().__init__()
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(SPACING)
        self._cards: list[tuple[str, QWidget]] = []
        self.columns = 0
        self.indicator = QWidget(self)
        self.indicator.setStyleSheet(f"background: {DROP_LINE}; border-radius: 1px;")
        self.indicator.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.indicator.hide()
        self._flow: CardFlow | None = None
        self._going: CardFlow | None = None
        """換順序的當下還沒流完的那一次。"""
        self._scroll_by = 0
        self._dragging: str | None = None
        self._last = QPoint()
        self._scroll_timer = QTimer(self)
        self._scroll_timer.setInterval(_SCROLL_MS)
        self._scroll_timer.timeout.connect(self._auto_scroll)

    def set_cards(self, cards: Sequence[tuple[str, QWidget]]) -> None:
        """要顯示的卡片（監控對象代碼, 卡片），依順序；不在清單裡的卡片由呼叫端隱藏。"""
        if list(cards) != self._cards:
            busy = self._flow is not None and not self._flow.finished
            self._going = self._flow if busy else None
            self._stop_flow()
            self._cards = list(cards)
            self._relayout(force=True)
            self.laid_out.emit()

    def places(self) -> dict[str, QRect]:
        """每張卡片現在看起來在哪裡（正在滑動的話，是滑到一半的位置），依順序。"""
        if self._flow is not None and not self._flow.finished:
            return self._flow.places()
        return {pid: card.geometry() for pid, card in self._cards}

    def flow_from(self, before: dict[str, QRect], background: QColor) -> None:
        """換了順序、卡片也已經就位：從 `before`（換之前的 places）滑過來。"""
        cards = dict(self._cards)
        if self.isVisible() and list(before) != list(cards) and before.keys() == cards.keys():
            going, self._going = self._going, None
            view, area = self.rect(), self._scroll_area()
            if area is not None:
                port = area.viewport()
                view &= QRect(self.mapFrom(port.window(), port.mapTo(port.window(), QPoint())),
                              port.size())  # fmt: skip
            host = (area.widget() if area else None) or self  # 整頁寬，卡片才能滑到邊緣
            self._flow = CardFlow(
                host, self, self.columns, self._cards, before, background, view, going
            )
            if area is not None:  # 只演看得到的部分：捲動了就直接就位
                area.verticalScrollBar().valueChanged.connect(self._flow.stop)

    def _stop_flow(self) -> None:
        if self._flow is not None and not self._flow.finished:
            self._flow.stop()

    def hideEvent(self, event: QHideEvent) -> None:  # noqa: N802 - Qt 的命名
        super().hideEvent(event)
        self._stop_flow()

    def rows(self) -> list[list[QWidget]]:
        """目前排版的每一列卡片（左到右）。"""
        cols = max(self.columns, 1)
        cards = [card for _, card in self._cards]
        return [cards[i : i + cols] for i in range(0, len(cards), cols)]

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 - Qt 的命名
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self._stop_flow()
        self._relayout()
        self.laid_out.emit()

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
        if area is None or self._dragging is None:
            self._scroll_timer.stop()
            return
        bar = area.verticalScrollBar()
        bar.setValue(bar.value() + self._scroll_by)
        self.drag_move(self._dragging, self._last)  # 卡片在游標底下移動了：插入線跟著更新

    def _inside(self, global_pos: QPoint) -> bool:
        """位置在捲動區看得到的範圍內（拖到導覽列等地方放開＝取消）。"""
        area = self._scroll_area()
        view: QWidget = area.viewport() if area is not None else self
        return view.rect().contains(view.mapFromGlobal(global_pos))

    def _end_drag(self) -> None:
        self._dragging = None
        self.indicator.hide()
        self._scroll_timer.stop()

    def drag_move(self, pid: str, global_pos: QPoint) -> None:
        """卡片 `pid` 的把手被拖到 `global_pos`（螢幕座標）：畫插入線、需要時自動捲動。"""
        self._dragging, self._last = pid, global_pos
        pos = self.mapFromGlobal(global_pos)
        target = self.target_at(pos) if self._inside(global_pos) else None
        if target is None:
            self.indicator.hide()
        else:
            self._show_indicator(target)
        self._update_scroll(pos)

    def drop(self, pid: str, global_pos: QPoint) -> None:
        """放開：在捲動區內就發出 `dropped`，否則取消。"""
        self._end_drag()
        if not self._inside(global_pos):
            return
        target = self.target_at(self.mapFromGlobal(global_pos))
        if target is not None:
            self.dropped.emit(pid, target[0], target[1])
