"""用量頁的卡片排版：依寬度排成 1／2／3 欄（ui.usage_vm.column_count），閱讀順序左到右、上到下。"""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import Qt
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QGridLayout, QWidget

from usage_monitor.ui.usage_vm import MAX_COLUMNS, column_count

SPACING = 12


class UsageGrid(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(SPACING)
        self._cards: list[QWidget] = []
        self.columns = 0

    def set_cards(self, cards: Sequence[QWidget]) -> None:
        """要顯示的卡片（依順序）；不在清單裡的卡片由呼叫端隱藏。"""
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
        for i, card in enumerate(self._cards):
            self._grid.addWidget(card, i // columns, i % columns, Qt.AlignmentFlag.AlignTop)
        for column in range(MAX_COLUMNS):
            self._grid.setColumnStretch(column, 1 if column < columns else 0)
        self.columns = columns
