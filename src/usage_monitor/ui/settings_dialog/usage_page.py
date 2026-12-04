"""儀表板「用量」頁：每個 AI 監控對象一張卡片。

目前數字、數字卡、本期配速，以及（階段 4 才換掉的）7 天折線、每期長條、平均。
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from usage_monitor.core.i18n import Lang, t
from usage_monitor.ui.settings_dialog.charts import BarChart, LineChart, PaceChart
from usage_monitor.ui.theme import DialogPalette
from usage_monitor.ui.usage_vm import KpiVM, ServiceUsageVM


def _label(text: str, name: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName(name)
    label.setWordWrap(True)
    return label


class KpiBox(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("kpi")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.title = _label("", "cardSubtitle")
        self.value = _label("", "kpiValue")
        self.detail = _label("", "cardSubtitle")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(2)
        for w in (self.title, self.value, self.detail):
            lay.addWidget(w)

    def set_vm(self, vm: KpiVM) -> None:
        self.title.setText(vm.title)
        self.value.setText(vm.value)
        self.detail.setText(vm.detail)


class KpiRow(QWidget):
    """三張數字卡（只放小工具沒有的資訊）。"""

    def __init__(self) -> None:
        super().__init__()
        self.boxes = (KpiBox(), KpiBox(), KpiBox())
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        for box in self.boxes:
            lay.addWidget(box, 1)

    def set_vms(self, vms: tuple[KpiVM, ...]) -> None:
        for box, vm in zip(self.boxes, vms, strict=False):
            box.set_vm(vm)


class UsagePanel(QWidget):
    def __init__(self, title: str, palette: DialogPalette, lang: Lang) -> None:
        super().__init__()
        self.setObjectName("card")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        empty = t(lang, "usage_no_data")
        self.title = _label(title, "cardTitle")
        self.current = _label("", "valueLabel")
        self.error = _label("", "statusError")
        self.kpis = KpiRow()
        self.pace_title = _label("", "cardSubtitle")
        self.pace = PaceChart(palette, empty, lang)
        self.line_title = _label("", "cardSubtitle")
        self.line = LineChart(palette, empty)
        self.bars_title = _label("", "cardSubtitle")
        self.bars = BarChart(palette, empty)
        self.average = _label("", "cardSubtitle")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 12, 18, 12)
        lay.setSpacing(6)
        for w in (self.title, self.current, self.error, self.kpis, self.pace_title, self.pace):
            lay.addWidget(w)
        lay.addSpacing(6)
        for w in (self.line_title, self.line):
            lay.addWidget(w)
        lay.addSpacing(6)
        for w in (self.bars_title, self.bars, self.average):
            lay.addWidget(w)
        # 放進版面之後才設定顯示（沒有父元件的 QLabel 會被開成獨立視窗，見 SettingCard）
        self.error.setVisible(False)
        self.average.setVisible(False)
        self.kpis.setVisible(False)

    def set_vm(self, vm: ServiceUsageVM) -> None:
        self.current.setText(
            "\n".join(f"{line.label}  {line.percent} · {line.detail}" for line in vm.lines)
        )
        self.current.setVisible(bool(vm.lines))
        self.error.setText(vm.error or "")
        self.error.setVisible(vm.error is not None)
        self.kpis.set_vms(vm.kpis or ())
        self.kpis.setVisible(vm.kpis is not None)
        self.pace_title.setText(vm.pace_title)
        self.pace.set_vm(vm.pace)
        self.pace_title.setVisible(vm.kpis is not None)
        self.pace.setVisible(vm.kpis is not None)
        self.line_title.setText(vm.line_title)
        self.line.set_vm(vm.line)
        self.line_title.setVisible(vm.show_line)
        self.line.setVisible(vm.show_line)
        self.bars_title.setText(vm.bars_title)
        self.bars.set_bars(vm.bars)
        self.average.setText(vm.average or "")
        self.average.setVisible(vm.average is not None)

    def set_palette(self, palette: DialogPalette) -> None:
        self.pace.set_palette(palette)
        self.line.set_palette(palette)
        self.bars.set_palette(palette)
