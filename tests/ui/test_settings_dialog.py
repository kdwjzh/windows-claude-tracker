"""設定視窗（畫板 5）：每個選項改了立即寫進設定並生效；外部改設定時畫面同步。

不碰「開機時啟動」開關（會改到真的登錄檔）。
"""

from __future__ import annotations

import gc
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from itertools import combinations
from pathlib import Path

import pytest

pytest.importorskip("pytestqt")

from PySide6.QtCore import (
    QEvent,
    QObject,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter, QPaintEvent, QRegion, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QMenu, QMessageBox, QScrollArea, QWidget
from shiboken6 import isValid

from fakes import FakeClock
from usage_monitor.core.errors import ErrKind, PollError
from usage_monitor.core.i18n import Lang
from usage_monitor.core.models import ProviderState, Usage, Window
from usage_monitor.services.history import History
from usage_monitor.services.settings.store import SettingsStore
from usage_monitor.services.state_store import StateStore
from usage_monitor.ui import controller as controller_module
from usage_monitor.ui import theme
from usage_monitor.ui.controller import Controller
from usage_monitor.ui.settings_dialog import dialog as dialog_module
from usage_monitor.ui.settings_dialog import glass_panes
from usage_monitor.ui.settings_dialog.card_flow import CardFlow
from usage_monitor.ui.settings_dialog.dialog import THEME_CHOICES, SettingsDialog
from usage_monitor.ui.settings_dialog.glass_panes import paint_glass
from usage_monitor.ui.settings_dialog.layout_sample import LayoutSample
from usage_monitor.ui.settings_dialog.style import stylesheet
from usage_monitor.ui.settings_dialog.usage_grid import UsageGrid
from usage_monitor.ui.settings_dialog.usage_page import UsagePanel
from usage_monitor.ui.settings_dialog.widgets import NavList, hotkey_text
from usage_monitor.ui.widget import widget as widget_module
from usage_monitor.ui.widget.menu import HintMenu, build_tray_menu

pytestmark = pytest.mark.qt

NOW = datetime(2026, 10, 29, 10, tzinfo=UTC)
CATALOG = [("claude", "Claude"), ("codex", "Codex")]
FOUR = [*CATALOG, ("antigravity", "Antigravity"), ("grok_build", "Grok Build")]
K = Qt.KeyboardModifier


@pytest.mark.parametrize(
    ("key", "mods", "text"),
    [
        (Qt.Key.Key_U, K.ControlModifier | K.AltModifier, "Ctrl+Alt+U"),
        (Qt.Key.Key_5, K.ControlModifier | K.ShiftModifier, "Ctrl+Shift+5"),
        (Qt.Key.Key_F9, K.MetaModifier, "Win+F9"),
        (Qt.Key.Key_U, K.NoModifier, None),  # 沒有修飾鍵
        (Qt.Key.Key_Control, K.ControlModifier, None),  # 只按修飾鍵
        (Qt.Key.Key_Return, K.ControlModifier, None),  # 不支援的鍵
    ],
)
def test_hotkey_text(key: Qt.Key, mods: Qt.KeyboardModifier, text: str | None) -> None:
    assert hotkey_text(int(key.value), mods) == text


@pytest.fixture
def setup(request, qapp, tmp_path: Path) -> Iterator[tuple[Controller, SettingsStore, StateStore]]:
    store = SettingsStore(tmp_path / "settings.json")
    store.load()
    # 斷言用的是中文：明確指定語言，不依賴這台機器的 Windows 語言（CI runner 是英文）
    store.update(lambda s: replace(s, language="zh-TW"))
    states = StateStore()
    controller = Controller(
        qapp,
        store,
        states,
        getattr(request, "param", CATALOG),
        FakeClock(NOW),
        refresh=lambda: None,
        log_file=tmp_path / "monitor.log",
        on_quit=lambda: None,
    )
    controller.start()
    controller.open_settings()
    yield controller, store, states
    controller.shutdown()


def dialog_of(controller: Controller) -> SettingsDialog:
    dialog = controller._dialog  # pyright: ignore[reportPrivateUsage]
    assert dialog is not None
    return dialog


def test_dialog_opens_once_and_close_only_hides(setup) -> None:
    controller, _, _ = setup
    dialog = dialog_of(controller)
    assert dialog.isVisible()
    assert dialog.windowTitle() == "用量監控 · 設定"
    assert [dialog.nav.item(i).text() for i in range(dialog.nav.count())] == [
        "用量",
        "一般",
        "外觀",
        "進階",
        "關於",
    ]
    dialog.close()
    assert not dialog.isVisible()
    controller.open_settings()
    assert dialog_of(controller) is dialog and dialog.isVisible()


def test_interval_change_is_saved_immediately(setup) -> None:
    controller, store, _ = setup
    combo = dialog_of(controller).interval
    combo.setCurrentIndex(combo.findData(15))
    assert store.current.interval_minutes == 15
    assert '"interval_minutes": 15' in store.path.read_text(encoding="utf-8")


def test_widget_switches_apply_immediately(setup) -> None:
    controller, store, _ = setup
    dialog = dialog_of(controller)
    dialog.locked.switch.click()
    assert store.current.widget.locked is True
    assert controller.widget.vm.locked is True
    dialog.visible.switch.click()
    assert store.current.widget.visible is False
    assert not controller.widget.isVisible()
    dialog.fullscreen.switch.click()
    assert store.current.widget.hide_on_fullscreen is False


def test_opacity_slider_is_debounced(setup, qtbot) -> None:
    controller, store, _ = setup
    dialog = dialog_of(controller)
    dialog.opacity.setValue(60)
    dialog.opacity.setValue(75)
    assert dialog.opacity_value.text() == "75%"
    qtbot.waitUntil(lambda: store.current.widget.opacity == 0.75, timeout=2000)


def test_style_and_opacity_are_on_the_appearance_page(setup) -> None:
    controller, _, _ = setup
    dialog = dialog_of(controller)
    dialog.nav.setCurrentRow(2)
    assert dialog.nav.currentItem().text() == "外觀"
    page = dialog.pages.currentWidget()
    assert page is not None
    assert page.isAncestorOf(dialog.style_choice)
    assert page.isAncestorOf(dialog.opacity_card)
    assert page.isAncestorOf(dialog.theme_card)


def test_widget_menu_switches_layout(setup) -> None:
    controller, store, _ = setup
    menu = controller.widget_menu
    texts = [a.text() for a in menu.actions()]
    assert "重設位置" not in texts  # 很少用，只留在系統匣選單（小工具跑到螢幕外時要用）
    tray_menu = build_tray_menu(controller)
    assert "重設位置" in [a.text() for a in tray_menu.actions()]
    sub = menu.actions()[texts.index("小工具版面")].menu()
    assert isinstance(sub, QMenu)

    def checked() -> list[str]:
        menu.aboutToShow.emit()
        return [a.text() for a in sub.actions() if a.isChecked()]

    assert [a.text() for a in sub.actions()] == ["長條", "圓環"]
    assert checked() == ["長條"]
    sub.actions()[1].trigger()
    assert store.current.widget.layout == "rings"
    assert checked() == ["圓環"]
    dialog_of(controller).layout_samples["bars"].click()  # 在「外觀」頁換，選單也要跟著
    assert checked() == ["長條"]


def test_direction_is_in_the_menu_and_on_the_appearance_page(setup) -> None:
    controller, store, _ = setup
    menu = controller.widget_menu
    entry = next(a for a in menu.actions() if a.text() == "圓環方向")
    sub = entry.menu()
    assert isinstance(sub, QMenu)
    dialog = dialog_of(controller)
    assert not entry.isVisible()  # 長條沒有方向
    assert dialog.direction_card.isHidden()

    controller.set_layout("rings")
    menu.aboutToShow.emit()
    assert entry.isVisible()
    assert not dialog.direction_card.isHidden()
    assert [(a.text(), a.isChecked()) for a in sub.actions()] == [("橫向", True), ("直向", False)]
    sub.actions()[1].trigger()
    assert store.current.widget.upright
    assert dialog.direction.currentText() == "直向"
    dialog.direction.setCurrentIndex(0)
    menu.aboutToShow.emit()
    assert not store.current.widget.upright
    assert sub.actions()[0].isChecked()


def test_glass_style_hides_opacity(setup) -> None:
    controller, store, _ = setup
    dialog = dialog_of(controller)
    opacity_menu = next(a for a in controller.widget_menu.actions() if a.text() == "不透明度")
    assert dialog.style_choice.currentText() == "一般"
    assert not dialog.opacity_card.isHidden()
    dialog.style_choice.setCurrentIndex(1)
    assert store.current.widget.glass is True
    dialog = dialog_of(controller)  # 換樣式會重建視窗
    assert dialog.opacity_card.isHidden()
    assert dialog.theme_card.isHidden()
    controller.widget_menu.aboutToShow.emit()
    assert not opacity_menu.isVisible()
    dialog.style_choice.setCurrentIndex(0)
    assert store.current.widget.glass is False
    dialog = dialog_of(controller)
    assert not dialog.opacity_card.isHidden()
    assert not dialog.theme_card.isHidden()
    controller.widget_menu.aboutToShow.emit()
    assert opacity_menu.isVisible()


@pytest.mark.parametrize("works", [True, False])
def test_glass_style_restyles_dashboard_in_place(
    setup, qtbot, monkeypatch: pytest.MonkeyPatch, works: bool
) -> None:
    controller, _, _ = setup
    monkeypatch.setattr(dialog_module.blur, "enable_titled", lambda hwnd: works)
    old = dialog_of(controller)
    old.nav.setCurrentRow(1)
    old.resize(700, 480)
    qtbot.wait(20)
    old.scroll_to(60)
    assert old.scroll_position() == 60
    geometry = old.geometry()
    old.style_choice.setCurrentIndex(1)
    new = dialog_of(controller)
    assert new is not old and new.isVisible()
    qtbot.waitUntil(lambda: not isValid(old))
    assert new.nav.currentRow() == 1
    assert new.geometry() == geometry
    qtbot.waitUntil(lambda: new.scroll_position() == 60)
    glass = theme.DIALOG_GLASS.window
    background = new.grab().toImage().pixelColor(4, new.height() - 4)
    assert background.alpha() == (QColor(glass).alpha() if works else 255)
    assert (glass in new.styleSheet()) is works  # 這台電腦做不到就維持一般背景

    new.theme.setCurrentIndex([v for v, _ in THEME_CHOICES].index("light"))
    assert (glass in new.styleSheet()) is works  # 玻璃不分深淺色
    assert (theme.DIALOG_LIGHT.window in new.styleSheet()) is not works


def test_changing_style_never_shows_an_unpainted_window(
    setup, qtbot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """2026-12-25 bug：新視窗還沒畫好就出現，切換樣式時會閃一片空白約 0.3 秒。"""
    controller, _, _ = setup
    old = dialog_of(controller)
    painted: list[QWidget] = []
    events: list[tuple[bool, bool, bool]] = []
    paint = SettingsDialog.paintEvent

    def record_paint(self: SettingsDialog, event: QPaintEvent) -> None:
        painted.append(self)
        paint(self, event)

    def set_cloaked(hwnd: int, cloaked: bool) -> None:
        new = dialog_of(controller)
        assert hwnd == int(new.winId())
        events.append((cloaked, new.isVisible() and new in painted, old.isVisible()))

    monkeypatch.setattr(SettingsDialog, "paintEvent", record_paint)
    monkeypatch.setattr(controller_module.topmost, "set_cloaked", set_cloaked)
    old.style_choice.setCurrentIndex(1)
    qtbot.waitUntil(lambda: not isValid(old))
    # 先隱形再顯示；畫好才現身，這時舊的還在，中間不會空一塊
    assert events == [(True, False, True), (False, True, True)]


def over(top: str, below: QColor) -> QColor:
    """半透明的 top 疊在 below 上看到的顏色。"""
    c = QColor(top)
    a = c.alphaF()

    def mix(t: float, b: float) -> float:
        return t * a + b * (1 - a)

    return QColor.fromRgbF(
        mix(c.redF(), below.redF()),
        mix(c.greenF(), below.greenF()),
        mix(c.blueF(), below.blueF()),
    )


def luminance(c: QColor) -> float:
    def linear(v: float) -> float:
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    return 0.2126 * linear(c.redF()) + 0.7152 * linear(c.greenF()) + 0.0722 * linear(c.blueF())


def test_glass_dashboard_text_is_readable_on_white() -> None:
    """後面全白是最亮的情況：壓克力本身量到 #929292（2026-12-25），再疊上我們的深色調。"""
    p, levels = theme.DIALOG_GLASS, theme.GLASS
    window = over(p.window, QColor("#929292"))
    card = over(p.card, window)
    cases = [
        (window, [p.text, p.text_secondary]),
        (over(p.nav_selected, window), [p.text]),
        (card, [p.text, p.text_secondary, p.accent, p.ok_text, p.error_text]),
        (card, [levels.crit, levels.warn, *levels.provider_titles.values()]),
        (over(p.control, card), [p.text, p.text_secondary]),
    ]
    for back, texts in cases:
        for text in texts:
            ratio = (luminance(QColor(text)) + 0.05) / (luminance(back) + 0.05)
            assert ratio >= 4.5, (back.name(), text, round(ratio, 2))


@pytest.mark.usefixtures("qapp")
def test_glass_nav_text_is_readable_and_pill_slides(qtbot, monkeypatch) -> None:
    glass = theme.DIALOG_GLASS
    back = over(glass.window, QColor("#929292"))  # 最亮的情況，見上一個測試
    window = QWidget()
    window.setObjectName("settingsRoot")
    window.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
    sheet = stylesheet(glass, Lang.ZH_TW).replace(glass.window, back.name())
    window.setStyleSheet(sheet)
    nav = NavList(glass)
    nav.setParent(window)
    nav.setObjectName("nav")
    nav.addItems(["", "", ""])  # 不寫字，只看背景；沒有字型時連空白都會畫成方框
    qtbot.addWidget(window)
    window.setGeometry(300, 300, 190, 300)  # 離開虛擬滑鼠的位置 (0, 0)，不然第一項是滑鼠停著的樣子
    nav.resize(190, 300)
    nav.setCurrentRow(0)
    window.show()

    def brightest(row: int) -> float:
        rect = nav.visualItemRect(nav.item(row)).adjusted(14, 14, -14, -14)
        image = window.grab().toImage()
        return max(
            luminance(image.pixelColor(x, y))
            for x in range(rect.left(), rect.right())
            for y in range(rect.top(), rect.bottom())
        )

    plain = luminance(back)
    selected = brightest(0)
    assert selected > plain + 0.005
    assert brightest(1) == pytest.approx(plain, abs=0.002)
    assert (luminance(QColor(glass.text)) + 0.05) / (selected + 0.05) >= 4.5

    nav.setCurrentRow(2)
    first, last = nav._pill(0).top(), nav._pill(2).top()  # pyright: ignore[reportPrivateUsage]
    qtbot.waitUntil(lambda: first < nav._flow.now[0] < last)  # pyright: ignore[reportPrivateUsage]
    qtbot.waitUntil(lambda: nav._flow.now[0] == last)  # pyright: ignore[reportPrivateUsage]
    assert brightest(0) == pytest.approx(plain, abs=0.002)
    assert brightest(2) > plain + 0.005

    nav.set_palette(theme.DIALOG_DARK)  # 一般樣式照舊由樣式表畫
    window.setStyleSheet(stylesheet(theme.DIALOG_DARK, Lang.ZH_TW))
    middle = nav.visualItemRect(nav.item(2)).center()
    assert window.grab().toImage().pixelColor(middle).name() == theme.DIALOG_DARK.nav_selected


def test_glass_panes_keep_text_readable() -> None:
    """最亮的背景上，每一種玻璃底放文字的地方；算法同 test_glass_dashboard_text_…。"""
    p = theme.DIALOG_GLASS
    window = over(p.window, QColor("#929292"))

    def brightest(back: QColor, strength: float, base: str | None = None) -> QColor:
        image = QImage(200, 60, QImage.Format.Format_RGB32)
        image.fill(back)
        painter = QPainter(image)
        paint_glass(painter, QRectF(1, 1, 198, 58), strength, theme.PANE_CONTROL_RADIUS, base)
        glass_panes.paint_hover(painter, QRectF(1, 1, 198, 58), 1.0)  # 滑鼠停著時最亮
        painter.end()
        return max((image.pixelColor(100, y) for y in range(10, 50)), key=luminance)

    card = brightest(window, theme.PANE_CARD, p.card)
    levels = theme.GLASS
    muted = [p.text, p.text_secondary]
    control = theme.PANE_CONTROL
    tint = QColor(theme.GLASS.bg)
    tint.setAlphaF(theme.BLUR_TINT)
    popup = over(tint.name(QColor.NameFormat.HexArgb), window)
    cases = [
        (card, [*muted, p.accent, p.ok_text, p.error_text, levels.crit, levels.warn]),
        (brightest(card, theme.PANE_CARD), muted),
        (brightest(card, control * theme.PANE_HOVER), [p.text]),
        (brightest(card, 1.0), [p.text]),
        (brightest(card, theme.NAV_HOVER), muted),
        (brightest(brightest(popup, theme.PANE_POPUP), 1.0), [p.text]),
    ]  # fmt: skip
    for i, (back, texts) in enumerate(cases):
        for text in texts:
            a, b = luminance(QColor(text)) + 0.05, luminance(back) + 0.05
            assert max(a, b) / min(a, b) >= 4.5, (i, back.name(), text)


def glass_dialog(setup, monkeypatch: pytest.MonkeyPatch) -> SettingsDialog:
    controller, store, _ = setup
    monkeypatch.setattr(dialog_module.blur, "enable_titled", lambda hwnd: True)
    monkeypatch.setattr(glass_panes.blur, "enable", lambda hwnd: True)
    store.update(lambda s: replace(s, widget=replace(s.widget, glass=True)))
    dialog = dialog_of(controller)
    dialog.move(300, 300)  # 離開虛擬滑鼠的位置 (0, 0)
    return dialog


def test_glass_list_shows_the_item_under_the_mouse(setup, qtbot, monkeypatch) -> None:
    """2026-12-25：滑鼠停在還沒選的項目上，看不出來停在哪裡。"""
    dialog = glass_dialog(setup, monkeypatch)
    dialog.nav.setCurrentRow(1)
    combo = dialog.interval
    drawn: list[tuple[int, float]] = []
    real = glass_panes.paint_glass

    def spy(p, r, strength=1.0, radius=0.0, base=None, path=None) -> None:
        if p.device() is combo.view().viewport():
            row = combo.view().indexAt(r.center().toPoint()).row()
            drawn.append((row, strength))
        real(p, r, strength, radius, base, path)

    monkeypatch.setattr(glass_panes, "paint_glass", spy)
    combo.showPopup()
    view = combo.view()
    chosen, other = combo.currentIndex(), combo.count() - 1

    def last() -> dict[int, float]:
        drawn.clear()
        view.viewport().repaint()
        return dict(drawn)

    qtbot.waitUntil(lambda: last() == {chosen: 1.0})
    spot = QPointF(view.visualRect(combo.model().index(other, 0)).center())
    move = QMouseEvent(
        QEvent.Type.MouseMove,
        spot,
        view.viewport().mapToGlobal(spot),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(view.viewport(), move)
    qtbot.waitUntil(lambda: last() == {chosen: 1.0, other: theme.PANE_LIST_HOVER})
    assert combo.currentIndex() == chosen  # 只是停著，還沒選
    QApplication.sendEvent(view.viewport(), QEvent(QEvent.Type.Leave))
    qtbot.waitUntil(lambda: last() == {chosen: 1.0})
    combo.hidePopup()


def test_glass_lights_the_whole_edge_under_the_mouse(setup, qtbot, monkeypatch) -> None:
    """2026-12-26：滑鼠停著的只亮一點點，深色背景上看不出來停在哪一個。"""
    dialog = glass_dialog(setup, monkeypatch)
    dialog.nav.setCurrentRow(1)
    switch = dialog.locked.switch
    unchosen = next(s for s in dialog.layout_samples.values() if not s.isChecked())

    def edges(w: QWidget) -> tuple[int, int]:
        """左、右邊框有多亮（疊在黑底上）。"""
        image = QImage(w.size(), QImage.Format.Format_RGB32)
        image.fill(QColor("black"))
        w.render(image, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
        y = w.height() // 2
        return image.pixelColor(1, y).lightness(), image.pixelColor(w.width() - 2, y).lightness()

    for page, w in ((1, dialog.interval), (2, unchosen)):
        dialog.nav.setCurrentRow(page)
        qtbot.wait(300)
        before = edges(w)
        w.setAttribute(Qt.WidgetAttribute.WA_UnderMouse, True)
        w.update()
        qtbot.waitUntil(lambda w=w: min(edges(w)) > 180)
        assert before[1] < 120  # 右邊平常幾乎是暗的
        w.setAttribute(Qt.WidgetAttribute.WA_UnderMouse, False)
        w.update()
        qtbot.waitUntil(lambda w=w, b=before: edges(w) == b)

    dialog.nav.setCurrentRow(1)
    flow = switch._flow  # pyright: ignore[reportPrivateUsage]
    switch.setAttribute(Qt.WidgetAttribute.WA_UnderMouse, True)
    switch.update()
    qtbot.waitUntil(lambda: flow.glow("mouse") == 1)


class SteppedBackdrop(QObject):
    """玻璃圖由測試一張一張送。"""

    ready = Signal(object, QImage, float)
    failed = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.started: list[tuple[int, dict]] = []
        self.shrinking: list[int] = []

    def start(self, hwnd: int, **options) -> None:
        self.started.append((hwnd, options))

    def shrink(self, hwnd: int, ms: int) -> None:
        self.shrinking.append(hwnd)

    def pause(self, hwnd: int) -> None: ...
    def wake(self) -> None: ...
    def stop(self, wait: float = 0) -> None: ...


def test_glass_lists_grow_like_the_hover_card(setup, qtbot, monkeypatch) -> None:
    """清單從按鈕長出來、字最後才出現；選完縮回去，不會又閃一次。"""
    monkeypatch.setattr(widget_module, "GlassBackdrop", SteppedBackdrop)
    dialog = glass_dialog(setup, monkeypatch)
    dialog.nav.setCurrentRow(1)
    backdrop = setup[0].backdrop
    glass = dialog._popup_glass  # pyright: ignore[reportPrivateUsage]
    assert isinstance(backdrop, SteppedBackdrop) and glass is not None
    combo, me = dialog.interval, int(glass.winId())
    window = combo.view().window()
    effect = Qt.UIEffect.UI_AnimateCombo
    before = QApplication.isEffectEnabled(effect)

    def frame(progress: float) -> None:
        image = QImage(glass.size(), QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(QColor("#203040"))
        backdrop.ready.emit(me, image, progress)

    def open_it() -> None:
        backdrop.started.clear()
        combo.showPopup()
        # 2026-12-26 bug：再出現時 Windows 先秀出上次的畫面，看起來像清單又打開一次
        assert glass.windowOpacity() == window.windowOpacity() == 0
        qtbot.waitUntil(lambda: me in [hwnd for hwnd, _ in backdrop.started])
        frame(0.2)
        assert glass.windowOpacity() == 1 and window.windowOpacity() == 0

    open_it()
    assert QApplication.isEffectEnabled(effect) == before
    options = dict(backdrop.started)[me]
    assert options["skip"] == (int(window.winId()),)  # 字不能被抓進玻璃裡
    assert options["growth"].ms == theme.POPUP_GROW_MS
    assert glass.geometry().contains(window.geometry())
    frame(0.75)
    assert 0 < window.windowOpacity() < 1
    frame(1)
    assert window.windowOpacity() == 1

    spot = combo.view().visualRect(combo.model().index(0, 0)).center()
    QTest.mouseMove(combo.view().viewport(), spot)
    qtbot.wait(QApplication.doubleClickInterval())  # Qt 剛打開時不理會點擊
    QTest.mouseClick(combo.view().viewport(), Qt.MouseButton.LeftButton, pos=spot)
    assert not window.isVisible() and combo.currentIndex() == 0
    assert backdrop.shrinking == [me] and glass.isVisible()
    frame(0.9)
    assert glass.isVisible() and not window.isVisible()
    frame(0)
    assert not glass.isVisible()

    open_it()
    frame(1)
    combo.hidePopup()
    open_it()  # 還在縮就再打開
    combo.hidePopup()
    combo.showPopup()
    combo.hidePopup()  # 玻璃還沒好就關掉：直接消失
    assert not glass.isVisible()

    dialog.nav.setCurrentRow(0)
    menu, more = next((p.order_menu, p.more) for p in dialog.usage_panels.values())
    menu.popup(more.mapToGlobal(more.rect().bottomLeft()))
    assert glass.isVisible() and glass.geometry().contains(menu.geometry())
    menu.hide()


def test_settings_do_not_recount_usage_while_it_is_hidden(setup, qtbot, monkeypatch) -> None:
    """2026-12-26 bug：每次改設定都重算用量頁，開關和清單的動畫停住 0.2 秒以上。"""
    controller, store, states = setup
    dialog = dialog_of(controller)
    counted: list[str] = []
    real = dialog_module.build_service_usage

    def record(provider, *args, **options):
        counted.append(provider[0])
        return real(provider, *args, **options)

    monkeypatch.setattr(dialog_module, "build_service_usage", record)
    monkeypatch.setattr(dialog_module, "USAGE_IDLE_MS", 80)
    store.update(lambda s: replace(s, interval_minutes=30))
    assert counted == []  # 跟用量無關
    store.update(lambda s: replace(s, providers=("claude", "codex")))
    counted.clear()
    store.update(lambda s: replace(s, providers=("codex", "claude")))
    assert counted == []  # 換順序只重排卡片，不然小工具交換的動畫會停住
    assert _card_order(dialog) == ["codex", "claude"]
    store.update(lambda s: replace(s, providers=("claude", "codex")))
    dialog.nav.setCurrentRow(1)
    controller.set_provider_enabled("codex", False)
    controller.set_provider_enabled("codex", True)
    states.update(ProviderState("claude", None, None, False, None))
    assert counted == []
    qtbot.waitUntil(lambda: counted == ["claude", "codex"])  # 沒人動了才補算，只算一次
    counted.clear()
    controller.set_provider_enabled("codex", False)
    dialog.nav.setCurrentRow(0)  # 還沒補算就切過來：馬上算完
    assert counted == ["claude"]
    assert not dialog.usage_panels["codex"].isVisible()
    qtbot.wait(200)
    assert counted == ["claude"]


def test_glass_switch_and_buttons_flow(setup, qtbot, monkeypatch) -> None:
    dialog = glass_dialog(setup, monkeypatch)
    dialog.nav.setCurrentRow(1)
    switch = dialog.locked.switch
    flow = switch._flow  # pyright: ignore[reportPrivateUsage]
    qtbot.waitUntil(lambda: flow.now[1] > 0)  # 畫過第一次
    off = flow.now[0]
    switch.click()
    seen: list[float] = []

    on = switch.width() - off - (flow.now[1] - flow.now[0])
    while not seen or seen[-1] != pytest.approx(on):
        assert len(seen) < 400
        qtbot.wait(5)
        seen.append(flow.now[0])
    assert any(off + 2 < x < on - 2 for x in seen)  # 流過去，不是直接跳
    dialog.locked.set_checked_silently(False)  # 別的地方改的（右鍵選單），也要流回去
    qtbot.waitUntil(lambda: flow.now[0] == off)

    dialog.nav.setCurrentRow(2)
    samples = dialog.layout_samples
    row = samples["bars"].parentWidget()
    assert row is not None
    selection = row.findChild(glass_panes._Selection)  # pyright: ignore[reportPrivateUsage]
    assert selection is not None
    slide = selection._flow  # pyright: ignore[reportPrivateUsage]
    qtbot.waitUntil(lambda: slide.now[1] > 0)
    width = samples["rings"].width() - 2
    samples["rings"].click()
    qtbot.waitUntil(lambda: slide.now[1] - slide.now[0] > width * 1.2)  # 倒過去時拉長
    assert slide.flowing
    qtbot.waitUntil(lambda: slide.now[0] == samples["rings"].x() + 1)
    qtbot.waitUntil(lambda: not slide.flowing)


@pytest.mark.parametrize("acrylic", [True, False])
@pytest.mark.parametrize("answer", ["Yes", "No"])
def test_glass_confirmation(setup, monkeypatch, answer: str, acrylic: bool) -> None:
    dialog = glass_dialog(setup, monkeypatch)
    cleared: list[int] = []
    monkeypatch.setattr(setup[0], "clear_history", lambda: cleared.append(1))
    monkeypatch.setattr(glass_panes.blur, "enable_titled", lambda hwnd: acrylic)
    corners: list[int] = []

    def answer_it(box: QMessageBox) -> int:
        gc.collect()  # Qt 建立的按鈕，Python 物件會被回收；玻璃不能跟著壞掉
        corners.append(box.grab().toImage().pixelColor(2, 2).alpha())
        return getattr(QMessageBox.StandardButton, answer).value

    monkeypatch.setattr(QMessageBox, "exec", answer_it)
    dialog.history_clear.click()
    assert cleared == ([1] if answer == "Yes" else [])
    assert (corners[0] < 255) is acrylic  # 做不到壓克力時要不透明，不然是全黑


@pytest.mark.parametrize("blurs", [True, False])
def test_glass_popup_blurs_or_stays_opaque(setup, monkeypatch, blurs: bool) -> None:
    """折射做不到時：Windows 能模糊就半透明，不能就不透明；字馬上看得到。"""
    monkeypatch.setattr(widget_module, "GlassBackdrop", SteppedBackdrop)
    dialog = glass_dialog(setup, monkeypatch)
    monkeypatch.setattr(glass_panes.blur, "enable", lambda hwnd: blurs)
    glass = dialog._popup_glass  # pyright: ignore[reportPrivateUsage]
    backdrop = setup[0].backdrop
    assert glass is not None and backdrop is not None
    dialog.interval.showPopup()
    window = dialog.interval.view().window()
    backdrop.failed.emit()
    assert window.windowOpacity() == glass.windowOpacity() == 1
    assert glass.geometry() == window.geometry()  # 模糊是整個視窗一起的，不能留邊
    alpha = glass.grab().toImage().pixelColor(glass.rect().center()).alpha()
    assert (alpha < 255) is blurs
    dialog.interval.hidePopup()
    assert not glass.isVisible()


def test_theme_change_restyles(setup) -> None:
    controller, store, _ = setup
    dialog = dialog_of(controller)
    dialog.theme.setCurrentIndex([v for v, _ in THEME_CHOICES].index("light"))
    assert store.current.widget.theme == "light"
    assert theme.DIALOG_LIGHT.window in dialog.styleSheet()


def test_tray_icon_choice_is_saved(setup) -> None:
    controller, store, _ = setup
    dialog = dialog_of(controller)
    assert [dialog.tray_icon.itemData(i) for i in range(dialog.tray_icon.count())] == [
        "auto", "claude", "codex",
    ]  # fmt: skip
    assert dialog.tray_icon.currentData() == "auto"
    dialog.tray_icon.setCurrentIndex(dialog.tray_icon.findData("codex"))
    assert store.current.tray_icon == "codex"


def _wheel(widget: QWidget, notches: int) -> bool:
    """在元件中央送出滑鼠滾輪事件；回傳事件是否被元件接受（沒接受就會往上交給捲動區）。"""
    center = QPointF(widget.rect().center())
    event = QWheelEvent(
        center, QPointF(widget.mapToGlobal(center.toPoint())), QPoint(), QPoint(0, 120 * notches),
        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase,
        False,
    )  # fmt: skip
    QApplication.sendEvent(widget, event)
    return event.isAccepted()


def test_mouse_wheel_does_not_change_dropdowns(setup) -> None:
    """2026-11-04：滑鼠停在下拉選單上捲動頁面時，會不小心切換主題、語言等設定。"""
    controller, store, _ = setup
    dialog = dialog_of(controller)
    before = store.current
    for combo in (dialog.interval, dialog.theme, dialog.language, dialog.tray_icon):
        index = combo.currentIndex()
        for notches in (-1, 1):
            assert _wheel(combo, notches) is False  # 交給捲動區捲動頁面
        assert combo.currentIndex() == index
    assert store.current == before


@pytest.mark.parametrize("answer", ["Yes", "No"])
def test_clear_history_asks_first(setup, monkeypatch: pytest.MonkeyPatch, answer: str) -> None:
    controller, _, _ = setup
    cleared: list[int] = []
    monkeypatch.setattr(controller, "clear_history", lambda: cleared.append(1))
    monkeypatch.setattr(
        QMessageBox, "question", lambda *_args: getattr(QMessageBox.StandardButton, answer)
    )
    dialog = dialog_of(controller)
    dialog.history_clear.click()
    assert cleared == ([1] if answer == "Yes" else [])
    assert dialog.history_clear.isEnabled() is (answer == "No")


def test_service_toggle_enables_codex_column(setup) -> None:
    controller, store, _ = setup
    _, codex_switch = dialog_of(controller).service_cards["codex"]
    codex_switch.switch.click()
    assert store.current.providers == ("claude", "codex")
    assert [c.provider_id for c in controller.widget.vm.columns] == ["claude", "codex"]
    claude_switch = dialog_of(controller).service_cards["claude"][1]
    claude_switch.switch.click()
    assert store.current.providers == ("codex",)
    claude_switch.switch.click()  # 再打開：接在最後面，不回到原本的位置（ADR 0011）
    assert store.current.providers == ("codex", "claude")
    assert [c.provider_id for c in controller.widget.vm.columns] == ["codex", "claude"]
    assert list(dialog_of(controller).service_cards) == ["claude", "codex"]  # 開關清單順序固定


def test_hotkey_capture_saves_and_reports_failure(setup) -> None:
    controller, store, _ = setup
    dialog = dialog_of(controller)
    dialog.hotkey_button.captured.emit("Ctrl+Alt+K")
    assert store.current.widget.hotkey == "Ctrl+Alt+K"
    assert dialog.hotkey_label.text() == "Ctrl + Alt + K"
    if not controller.hotkey_registered:  # 非 Windows 或被占用時要提示
        assert "無法使用" in dialog.hotkey_card.subtitle.text()


def test_language_switch_applies_immediately(setup) -> None:
    """階段 6.5 驗收：切換語言後，小工具、選單、設定視窗立即變成該語言。"""
    controller, store, _ = setup
    old_dialog = dialog_of(controller)
    old_dialog.nav.setCurrentRow(2)
    old_dialog.language.setCurrentIndex(old_dialog.language.findData("en"))
    assert store.current.language == "en"
    assert controller.lang is Lang.EN

    dialog = dialog_of(controller)
    assert dialog is not old_dialog  # 依新語言重建
    assert dialog.isVisible()
    assert dialog.nav.currentRow() == 2  # 留在原本的頁面
    assert dialog.windowTitle() == "Usage Monitor · Settings"
    assert dialog.nav.item(1).text() == "General"
    assert dialog.interval.currentText() == "Every 5 min"
    assert dialog.visible.label.text() == "On"
    assert controller.widget.vm.columns[0].note == "Loading…"
    assert controller.widget_menu.actions()[0].text() == "Open dashboard"

    dialog.language.setCurrentIndex(dialog.language.findData("zh-TW"))
    assert controller.lang is Lang.ZH_TW
    assert dialog_of(controller).windowTitle() == "用量監控 · 設定"
    assert controller.widget.vm.columns[0].note == "讀取中…"


def test_system_language_follows_windows(qapp, tmp_path: Path) -> None:
    """預設 "system"：這裡的 Windows 被固定成英文（tests/ui/conftest.py），介面應該是英文。"""
    store = SettingsStore(tmp_path / "settings.json")
    store.load()
    assert store.current.language == "system"
    controller = Controller(
        qapp, store, StateStore(), CATALOG, FakeClock(NOW),
        refresh=lambda: None, log_file=tmp_path / "m.log", on_quit=lambda: None,
    )  # fmt: skip
    try:
        assert controller.lang is Lang.EN
        assert controller.widget.vm.columns[0].note == "Loading…"
    finally:
        controller.shutdown()


def test_language_dropdown_lists_choices(setup) -> None:
    controller, _, _ = setup
    combo = dialog_of(controller).language
    assert [combo.itemData(i) for i in range(combo.count())] == ["system", "zh-TW", "en"]
    assert [combo.itemText(i) for i in range(1, 3)] == ["繁體中文", "English"]


def test_cli_refresh_switch(setup) -> None:
    controller, store, _ = setup
    dialog_of(controller).cli_refresh.switch.click()
    assert store.current.allow_cli_refresh is True


def test_external_changes_sync_back(setup) -> None:
    """右鍵選單改了鎖定、或手動改設定時，設定視窗跟著更新，且不會反過來再寫一次。"""
    controller, store, _ = setup
    dialog = dialog_of(controller)
    controller.set_locked(True)
    assert dialog.locked.isChecked()
    assert dialog.locked.label.text() == "開啟"
    store.update(lambda s: replace(s, interval_minutes=7))
    assert dialog.interval.currentData() == 7  # 不在選項裡的值也會顯示


def test_service_status_lines(setup) -> None:
    controller, store, states = setup
    store.update(lambda s: replace(s, providers=("claude", "codex")))
    usage = Usage(Window(True, 42, None, "5h"), Window(True, 18, None, "7d"), NOW)
    states.update(ProviderState("claude", usage, None, False, "桌面版"))
    states.update(ProviderState("codex", None, PollError(ErrKind.AUTH, "找不到 Codex 登入資訊"),
                                False, None))  # fmt: skip
    cards = dialog_of(controller).service_cards
    assert cards["claude"][0].subtitle.text() == "已連線 · 來源：桌面版"
    assert cards["claude"][0].subtitle.objectName() == "statusOk"
    assert cards["codex"][0].subtitle.text() == "未登入 · 找不到 Codex 登入資訊"
    assert cards["codex"][0].subtitle.objectName() == "statusError"


def test_close_flushes_pending_opacity(setup) -> None:
    controller, store, _ = setup
    dialog = dialog_of(controller)
    dialog.opacity.setValue(50)
    dialog.close()
    assert store.current.widget.opacity == 0.5


def test_broken_settings_file_starts_with_defaults(qapp, tmp_path: Path) -> None:
    """階段 6 驗收：手動改壞 settings.json 時仍能用預設值啟動。"""
    path = tmp_path / "settings.json"
    path.write_text("{ 壞掉", encoding="utf-8")
    store = SettingsStore(path)
    store.load()
    controller = Controller(
        qapp, store, StateStore(), CATALOG, FakeClock(NOW),
        refresh=lambda: None, log_file=tmp_path / "m.log", on_quit=lambda: None,
    )  # fmt: skip
    controller.open_settings()
    try:
        assert dialog_of(controller).interval.currentData() == 5
        assert (tmp_path / "settings.json.broken").exists()
    finally:
        controller.shutdown()


def test_about_page_shows_license_and_disclaimer(setup) -> None:
    controller, store, _ = setup
    dialog = dialog_of(controller)
    assert "與 Anthropic、OpenAI、Google、xAI 無關" in dialog.disclaimer.text()
    store.update(lambda s: replace(s, language="en"))
    assert (
        "not affiliated with Anthropic, OpenAI, Google or xAI"
        in dialog_of(controller).disclaimer.text()
    )


def test_menus_open_dashboard(setup) -> None:
    """右鍵選單（小工具與系統匣）開啟設定視窗的項目叫「開啟儀表板」／"Open dashboard"。"""
    controller, store, _ = setup
    tray_menu = controller.tray._menu  # pyright: ignore[reportPrivateUsage]
    for menu in (controller.widget_menu, tray_menu):
        assert "開啟儀表板" in [a.text() for a in menu.actions()]
    store.update(lambda s: replace(s, language="en"))
    tray_menu = controller.tray._menu  # pyright: ignore[reportPrivateUsage]
    for menu in (controller.widget_menu, tray_menu):
        assert "Open dashboard" in [a.text() for a in menu.actions()]


def test_dashboard_stands_out_at_the_top_of_both_menus(setup) -> None:
    """「開啟儀表板」夾在中間時不容易看到：移到最上面、粗體、和其他項目隔開（2027-01-01）。"""
    controller, _, _ = setup
    tray_menu = controller.tray._menu  # pyright: ignore[reportPrivateUsage]
    for menu in (controller.widget_menu, tray_menu):
        visible = [a for a in menu.actions() if a.isVisible()]  # 沒有新版本時那一項是藏起來的
        assert visible[0].text() == "開啟儀表板"
        assert visible[1].isSeparator()
        assert menu.defaultAction() is visible[0]  # Windows 把預設項目畫成粗體


def test_refresh_says_what_it_refreshes(setup) -> None:
    """只寫「立即更新」看不出更新什麼，也和更新程式的按鈕同名（2027-01-01）。"""
    controller, store, _ = setup

    def texts() -> tuple[list[str], list[str]]:
        tray_menu = controller.tray._menu  # pyright: ignore[reportPrivateUsage]
        menus = (controller.widget_menu, tray_menu)
        widget, tray = ([a.text() for a in menu.actions()] for menu in menus)
        return widget, tray

    widget, tray = texts()
    assert "刷新用量" in widget
    assert "刷新用量" in tray
    store.update(lambda s: replace(s, language="en"))
    widget, tray = texts()
    assert "Refresh usage" in widget
    assert "Refresh usage" in tray


@pytest.mark.parametrize("lang", ["zh-TW", "en"])
def test_double_click_hint_has_a_frame_next_to_refresh(setup, lang: str) -> None:
    """「雙擊」外面有框，畫在「刷新用量」那一列的右邊，不蓋到文字，也不讓選單變寬。"""
    controller, store, _ = setup
    store.update(lambda s: replace(s, language=lang))
    menu = controller.widget_menu
    assert isinstance(menu, HintMenu)
    menu.resize(menu.sizeHint())
    action = next(a for a in menu.actions() if a.text() in ("刷新用量", "Refresh usage"))
    row, frame = menu.actionGeometry(action), menu.hint_rect()
    assert row.contains(frame.toAlignedRect())
    label_end = row.left() + 32 + menu.fontMetrics().horizontalAdvance(action.text())
    assert frame.left() > label_end
    framed = menu.grab().toImage()
    menu.hint = None
    plain = menu.grab().toImage()
    assert framed != plain
    assert menu.sizeHint().width() == menu.width()


def test_dialog_font_is_bold_and_follows_language(setup) -> None:
    """繁體中文用微軟正黑體，英文沿用原本的字型；兩種語言都是粗體。"""
    controller, store, _ = setup
    sheet = dialog_of(controller).styleSheet()
    assert 'font-family: "Microsoft JhengHei", "Segoe UI"' in sheet
    assert "font-weight: 700" in sheet
    store.update(lambda s: replace(s, language="en"))
    sheet = dialog_of(controller).styleSheet()
    assert 'font-family: "Microsoft JhengHei UI", "Segoe UI"' in sheet
    assert "font-weight: 700" in sheet


def _providers_submenu(menu):
    return next(
        a.menu()
        for a in menu.actions()
        if a.menu() and a.text() in ("AI 監控對象", "AI services to monitor")
    )


def test_providers_section_renamed(setup) -> None:
    controller, store, _ = setup
    labels = [w.text() for w in dialog_of(controller).findChildren(QLabel)]
    assert "AI 監控對象" in labels
    store.update(lambda s: replace(s, language="en"))
    labels = [w.text() for w in dialog_of(controller).findChildren(QLabel)]
    assert "AI services to monitor" in labels


def test_menus_toggle_monitored_ai(setup) -> None:
    """右鍵選單（小工具與系統匣）的「AI 監控對象」子選單可以開關服務，與設定視窗同步。"""
    controller, store, _ = setup
    tray_menu = controller.tray._menu  # pyright: ignore[reportPrivateUsage]
    for menu in (controller.widget_menu, tray_menu):
        sub = _providers_submenu(menu)
        menu.aboutToShow.emit()
        assert [(a.text(), a.isChecked()) for a in sub.actions()] == [
            ("Claude", True),
            ("Codex", False),
        ]

    _providers_submenu(controller.widget_menu).actions()[1].trigger()  # 勾選 Codex
    assert store.current.providers == ("claude", "codex")
    assert [c.provider_id for c in controller.widget.vm.columns] == ["claude", "codex"]
    assert dialog_of(controller).service_cards["codex"][1].switch.isChecked()

    _providers_submenu(tray_menu).actions()[0].trigger()  # 取消 Claude
    assert store.current.providers == ("codex",)
    tray_menu.aboutToShow.emit()
    assert [a.isChecked() for a in _providers_submenu(tray_menu).actions()] == [False, True]


class _WindowShows(QObject):
    """記下被顯示成獨立視窗（頂層）的元件類別名稱。"""

    def __init__(self) -> None:
        super().__init__()
        self.shown: list[str] = []

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 - Qt 的命名
        if event.type() == QEvent.Type.Show and isinstance(obj, QWidget) and obj.isWindow():
            self.shown.append(type(obj).__name__)
        return False


def test_opening_dashboard_shows_only_one_window(qapp, tmp_path: Path) -> None:
    """2026-11-04 bug：第一次開啟儀表板與切換語言時，設定卡片的說明文字會先各自閃出一個小視窗。"""
    store = SettingsStore(tmp_path / "settings.json")
    store.load()
    store.update(lambda s: replace(s, language="zh-TW"))
    controller = Controller(
        qapp, store, StateStore(), CATALOG, FakeClock(NOW),
        refresh=lambda: None, log_file=tmp_path / "monitor.log", on_quit=lambda: None,
    )  # fmt: skip
    controller.start()
    watcher = _WindowShows()
    qapp.installEventFilter(watcher)
    try:
        controller.open_settings()
        assert watcher.shown == ["SettingsDialog"]
        watcher.shown.clear()
        store.update(lambda s: replace(s, language="en"))  # 切換語言會重建儀表板
        assert watcher.shown == ["SettingsDialog"]
    finally:
        qapp.removeEventFilter(watcher)
        controller.shutdown()


def test_usage_page_is_first_and_shows_history(qapp, tmp_path: Path) -> None:
    """第 5b 項：「用量」頁是首頁，畫出歷史紀錄；只顯示啟用的服務；清除後圖表變空。"""
    store = SettingsStore(tmp_path / "settings.json")
    store.load()
    store.update(lambda s: replace(s, language="zh-TW"))
    clock = FakeClock(NOW)
    history = History(tmp_path / "history.db", clock)
    states = StateStore()
    states.subscribe(history.record)
    controller = Controller(
        qapp, store, states, CATALOG, clock,
        refresh=lambda: None, log_file=tmp_path / "monitor.log", on_quit=lambda: None,
        history=history,
    )  # fmt: skip
    controller.start()
    try:
        week = NOW + timedelta(days=3)
        for minutes, percent in ((0, 10), (5, 30)):
            at = NOW - timedelta(hours=1) + timedelta(minutes=minutes)
            reset = NOW + timedelta(hours=2)
            usage = Usage(Window(True, percent, reset, "5h"), Window(True, 50, week, "7d"), at)
            states.update(ProviderState("claude", usage, None, False, "cli"))
        controller.open_settings()
        dialog = dialog_of(controller)
        assert dialog.nav.currentRow() == 0
        panel = dialog.usage_panels["claude"]
        assert panel.isVisible() and not dialog.usage_panels["codex"].isVisible()
        assert "5 小時  30%" in panel.current.text()
        assert dialog.usage_grid.columns == 1  # 只啟用一個服務
        assert panel.kpis.isVisible() and panel.pace.isVisible()
        assert [box.title.text() for box in panel.kpis.boxes] == [
            "本期被擋", "上週同期", "1 個 5h ≈",
        ]  # fmt: skip
        assert panel.pace.vm is not None and panel.pace.vm.now_percent == 50
        assert panel.heat.isVisible() and not panel.calendar.isVisible()
        assert panel.view_windows.isVisible()  # 有 5h 才有切換鈕
        panel.view_windows.click()
        assert panel.calendar.isVisible() and not panel.heat.isVisible()
        panel.grab()
        panel.view_heat.click()
        assert panel.heat.isVisible()
        assert panel.overlay.isVisible() and panel.overlay.vm is not None
        assert [line.label for line in panel.overlay.vm.lines] == ["本期"]
        panel.grab()  # 畫得出來、不丟例外

        controller.clear_history()
        assert panel.overlay.vm is None
        panel.grab()
    finally:
        controller.shutdown()


def test_usage_page_without_services(setup) -> None:
    controller, store, _ = setup
    store.update(lambda s: replace(s, providers=[]))
    dialog = dialog_of(controller)
    dialog.refresh()
    assert dialog.usage_none.isVisible()
    assert not any(p.isVisible() for p in dialog.usage_panels.values())


def test_tray_icon_auto_follows_the_service_in_use(setup) -> None:
    """預設「自動」：哪個監控對象的用量剛增加，系統匣圖示就畫哪個。"""
    controller, store, states = setup
    store.update(lambda s: replace(s, providers=["claude", "codex"]))
    reset = NOW + timedelta(hours=2)

    def push(pid: str, percent: float, minutes: int) -> None:
        at = NOW + timedelta(minutes=minutes)
        usage = Usage(Window(True, percent, reset, "5h"), Window(True, 10, reset, "7d"), at)
        states.update(ProviderState(pid, usage, None, False, "cli"))

    push("claude", 40, 0)
    push("codex", 5, 0)
    tray_vm = controller.tray._vm  # pyright: ignore[reportPrivateUsage]
    assert tray_vm.bars[0] is not None and tray_vm.bars[0].percent == 40  # 還不知道：用量最高
    push("codex", 8, 5)
    tray_vm = controller.tray._vm  # pyright: ignore[reportPrivateUsage]
    assert tray_vm.bars[0] is not None and tray_vm.bars[0].percent == 8


def test_pace_chart_draws_every_part(qapp) -> None:
    """配速圖：提前重置、推估線、說明文字、沒有資料時的空狀態都畫得出來。"""
    from usage_monitor.core.i18n import Lang
    from usage_monitor.ui.settings_dialog.charts import PaceChart
    from usage_monitor.ui.settings_dialog.usage_page import KpiRow
    from usage_monitor.ui.usage_vm import EarlyReset, KpiVM, PaceVM

    h = timedelta(hours=1)
    vm = PaceVM(
        start=NOW - 96 * h,
        end=NOW + 72 * h,
        segments=(((NOW - 90 * h, 40.0), (NOW - 50 * h, 55.0)), ((NOW - 49 * h, 9.0),)),
        early_resets=(EarlyReset(NOW - 49 * h, 55, 9),),
        now=NOW,
        now_percent=94,
        time_progress=96 / 168,
        projected_full=NOW + 7 * h,
        note="≈ 11/18 05:00 用完",
        ticks=((NOW - 72 * h, "11/14"),),
    )
    chart = PaceChart(theme.DIALOG_DARK, "還沒有紀錄", Lang.ZH_TW)
    chart.resize(500, theme.PACE_HEIGHT)
    for value in (vm, None):
        chart.set_vm(value)
        chart.grab()
    chart.set_palette(theme.DIALOG_LIGHT)
    chart.set_vm(replace(vm, segments=((),), projected_full=None, note=None))
    chart.grab()
    row = KpiRow()
    row.set_vms((KpiVM("本期被擋", "6 次", "約 11時17分"),) * 3)
    assert row.boxes[2].value.text() == "6 次"
    row.grab()


def _move(widget, x: float, y: float) -> None:
    """送一個滑鼠移動事件（不按鍵）給 widget。"""
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication

    pos = QPointF(x, y)
    event = QMouseEvent(
        QEvent.Type.MouseMove,
        pos,
        widget.mapToGlobal(pos),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(widget, event)


def test_line_charts_show_values_under_the_mouse(qapp) -> None:
    """配速圖與疊圖：滑鼠在繪圖區有提示和亮起的線，離開就消失，沒有資料也不當掉。"""
    from PySide6.QtCore import QEvent

    from usage_monitor.core.i18n import Lang
    from usage_monitor.ui.settings_dialog.charts import OverlayChart, PaceChart
    from usage_monitor.ui.usage_vm import OverlayLine, OverlayVM, PaceVM

    h = timedelta(hours=1)
    pace = PaceChart(theme.DIALOG_DARK, "還沒有紀錄", Lang.ZH_TW)
    pace.resize(40 + 168 * 2 + 8, theme.PACE_HEIGHT)  # 每小時 2 px
    pace.set_vm(
        PaceVM(
            start=NOW - 96 * h,
            end=NOW + 72 * h,
            segments=(((NOW - 90 * h, 40.0), (NOW - 50 * h, 55.0)),),
            early_resets=(),
            now=NOW,
            now_percent=55,
            time_progress=96 / 168,
            projected_full=None,
            note=None,
            ticks=(),
        )
    )
    plot_h = theme.PACE_HEIGHT - 18 - 22
    _move(pace, 40 + 20 * 2, 18 + plot_h * 0.6)  # 第 20 小時、40% 那條線上
    tip = pace.tip_text()
    assert tip is not None and "用量 40%" in tip and "平均配速 12%" in tip
    assert pace.on_line()
    pace.grab()
    _move(pace, 40 + 150 * 2, 30)  # 「現在」之後：只有平均配速
    assert (pace.tip_text() or "").splitlines()[1:] == ["平均配速 89%"]
    pace.grab()
    pace.leaveEvent(QEvent(QEvent.Type.Leave))
    assert pace.mouse is None and pace.tip_text() is None
    pace.set_vm(None)
    _move(pace, 100, 100)
    assert pace.tip_text() is None
    pace.grab()

    overlay = OverlayChart(theme.DIALOG_DARK, "還沒有紀錄", Lang.ZH_TW)
    overlay.resize(40 + 168 * 2 + 8, theme.OVERLAY_HEIGHT)
    overlay.set_vm(
        OverlayVM(
            168,
            (
                OverlayLine("11/06–11/13", ((0.0, 0.0), (100.0, 90.0)), False),
                OverlayLine("本期", ((0.0, 0.0), (80.0, 30.0)), True),
            ),
            150,
        )
    )
    oplot_h = theme.OVERLAY_HEIGHT - 18 - 22
    y_of = lambda percent: 18 + oplot_h * (1 - percent / 150)  # noqa: E731
    _move(overlay, 40 + 120 * 2, y_of(90) + 3)  # 舊的那期附近
    hover = overlay.hover()
    assert hover is not None and hover[1] == 0
    assert overlay.tip_text() == (
        "<p style='white-space:pre'>第 6 天 0 時<br>本期 —<br>"
        f"<b style='color:{theme.HOVER_HIGHLIGHT}'>▶ 11/06–11/13 90%</b><br>平均配速 71%</p>"
    )
    overlay.grab()
    _move(overlay, 40 + 80 * 2, y_of(30))  # 本期的線：亮起時那一行用本期的藍色
    hover = overlay.hover()
    assert hover is not None and hover[1] == 1
    assert f"<b style='color:{theme.DIALOG_DARK.accent}'>▶ 本期 30%</b>" in (
        overlay.tip_text() or ""
    )
    overlay.grab()
    _move(overlay, 40 + 50 * 2, y_of(30) - 60)  # 空白處：沒有亮起的線，提示是純文字
    hover = overlay.hover()
    assert hover is not None and hover[1] is None
    assert "<" not in (overlay.tip_text() or "")
    overlay.grab()
    _move(overlay, 2, 2)  # 繪圖區外
    assert overlay.hover() is None and overlay.tip_text() is None
    overlay.set_vm(None)
    _move(overlay, 100, 100)
    overlay.grab()


def test_today_is_highlighted_in_dates(qapp, monkeypatch) -> None:
    """熱力圖、5h 視窗最後一列（今天）和配速圖今天的刻度，日期用主色藍（其他日期不用）。

    offscreen 沒有字型、畫不出文字，所以記下每個日期有沒有被標成今天。"""
    from datetime import UTC, datetime

    from usage_monitor.core.i18n import Lang
    from usage_monitor.ui.settings_dialog import charts
    from usage_monitor.ui.usage_vm import CalendarBar, CalendarVM, HeatVM, PaceVM

    drawn: list[tuple[str, bool]] = []
    monkeypatch.setattr(
        charts._Chart,  # pyright: ignore[reportPrivateUsage]
        "_date",
        lambda _self, _p, _box, _align, text, today: drawn.append((text, today)),
    )
    days = tuple(f"12/{d:02d}" for d in range(10, 18))
    cells = tuple(tuple(1.0 if r == 3 else 0.0 for _ in range(24)) for r in range(8))
    blocked = tuple(tuple(0 for _ in range(24)) for _ in range(8))
    heat = charts.HeatChart(theme.DIALOG_DARK, "", Lang.ZH_TW)
    heat.set_vm(HeatVM(days, cells, blocked, (0, 0, 0, 24, 0, 0, 0, 0), 1, 7))
    calendar = charts.WindowCalendarChart(theme.DIALOG_DARK, "", Lang.ZH_TW)
    calendar.set_vm(CalendarVM(days, (CalendarBar(3, 1, 2, ((1.0, 50.0),), False, ""),)))
    for chart in (heat, calendar):
        drawn.clear()
        chart.resize(300, theme.HEAT_HEIGHT)
        chart.grab()
        assert [text for text, today in drawn if today] == ["12/17"]
        assert len(drawn) == 8

    now = datetime.now(UTC)
    midnight = now.astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
    h = timedelta(hours=1)
    pace = charts.PaceChart(theme.DIALOG_DARK, "", Lang.ZH_TW)
    pace.resize(40 + 168 * 2 + 8, theme.PACE_HEIGHT)
    pace.set_vm(
        PaceVM(
            start=midnight - 96 * h,
            end=midnight + 72 * h,
            segments=(),
            early_resets=(),
            now=now,
            now_percent=0,
            time_progress=96 / 168,
            projected_full=None,
            note=None,
            ticks=((midnight - 24 * h, "昨天"), (midnight, "今天"), (midnight + 24 * h, "明天")),
        )
    )
    drawn.clear()
    pace.grab()
    assert drawn == [("昨天", False), ("今天", True), ("明天", False)]


def test_calendar_draws_a_window_without_samples_before_midnight(qtbot) -> None:
    """視窗跨午夜、第一筆紀錄在午夜之後（程式剛開）：前一天那段沒有數值，只畫灰框。

    以前會丟 ValueError，整張圖畫到一半（2026-12-26 實機的 log）。
    """
    from usage_monitor.services.history import Sample
    from usage_monitor.ui.settings_dialog.charts import WindowCalendarChart
    from usage_monitor.ui.usage_vm import window_calendar_vm

    midnight = datetime(2026, 11, 17, tzinfo=UTC)
    first = Sample("claude", "session", "5h", midnight + timedelta(hours=1), 40, None)
    sample = replace(first, resets_at=midnight + timedelta(hours=3))
    vm = window_calendar_vm([sample], [], midnight + timedelta(hours=2), UTC)
    assert [bar.steps for bar in vm.bars] == [(), ((1.0, 40),)]
    chart = WindowCalendarChart(theme.DIALOG_DARK, "", Lang.ZH_TW)
    qtbot.addWidget(chart)
    chart.resize(300, theme.HEAT_HEIGHT)
    chart.set_vm(vm)
    with qtbot.captureExceptions() as errors:
        chart.grab()
    assert errors == []


def test_hour_charts_tips_and_long_only_view(qapp) -> None:
    """熱力圖與 5h 視窗：滑鼠停在格子上有說明；只有長週期的服務沒有切換鈕。"""
    from PySide6.QtCore import QPointF

    from usage_monitor.core.i18n import Lang
    from usage_monitor.services.history import Sample
    from usage_monitor.ui.settings_dialog.charts import HeatChart, WindowCalendarChart
    from usage_monitor.ui.settings_dialog.usage_page import UsagePanel
    from usage_monitor.ui.usage_vm import CalendarBar, CalendarVM, HeatVM, build_service_usage

    days = tuple(f"11/{d:02d}" for d in range(10, 18))
    cells = tuple(tuple(7.0 if (r, h) == (4, 19) else 0.0 for h in range(24)) for r in range(8))
    blocked = tuple(tuple(60 if (r, h) == (4, 19) else 0 for h in range(24)) for r in range(8))
    heat = HeatChart(theme.DIALOG_DARK, "", Lang.ZH_TW)
    heat.resize(24 * 10 + 88, theme.HEAT_HEIGHT)  # 每格 10px 寬
    heat.set_vm(HeatVM(days, cells, blocked, (0, 0, 0, 0, 7, 0, 0, 0), 100 / 7, 7))
    row_h = (theme.HEAT_HEIGHT - 22) / 8
    inside = QPointF(44 + 19 * 10 + 5, 4 + 4.5 * row_h)
    assert heat.tip_at(inside) == "11/14 19:00–20:00 · +7% · 被擋 60 分"
    assert heat.tip_at(QPointF(2, 2)) is None
    heat.grab()

    bar = CalendarBar(4, 18.5, 23.5, ((18.6, 40.0), (20.0, 100.0)), True, "說明")
    calendar = WindowCalendarChart(theme.DIALOG_LIGHT, "空", Lang.ZH_TW)
    calendar.resize(heat.size())
    calendar.set_vm(CalendarVM(days, (bar,)))
    assert calendar.tip_at(inside) == "說明"
    assert calendar.tip_at(QPointF(44 + 2 * 10, 4 + 4.5 * row_h)) is None
    calendar.grab()
    calendar.set_vm(CalendarVM(days, ()))
    calendar.grab()  # 空狀態

    end = NOW + timedelta(days=20)
    samples = [Sample("codex", "long", "30d", NOW - timedelta(hours=1), 5, end)]
    panel = UsagePanel("codex", "Codex", theme.DIALOG_DARK, Lang.ZH_TW)
    panel.set_vm(build_service_usage(("codex", "Codex"), None, samples, NOW))
    panel.show()
    try:
        assert panel.heat.isVisible() and not panel.calendar.isVisible()
        assert not panel.view_windows.isVisible()
    finally:
        panel.hide()


def test_usage_grid_columns_follow_the_width(qapp) -> None:
    """寬度 500 → 1 欄、830 → 2 欄、1200 → 3 欄；卡片依閱讀順序（左到右、上到下）。"""
    from usage_monitor.ui.settings_dialog.usage_grid import UsageGrid

    grid = UsageGrid()
    cards = [QWidget() for _ in range(3)]
    for card in cards:
        card.setFixedHeight(40)
    grid.set_cards([(str(i), card) for i, card in enumerate(cards)])
    grid.show()
    try:
        for width, columns, third in ((1200, 3, (0, 2)), (830, 2, (1, 0)), (500, 1, (2, 0))):
            grid.resize(width, 300)
            qapp.processEvents()
            assert grid.columns == columns
            layout = grid._grid  # pyright: ignore[reportPrivateUsage]
            item = layout.itemAtPosition(*third)
            assert item is not None and item.widget() is cards[2]
        grid.resize(1200, 300)
        qapp.processEvents()
        grid.set_cards([("0", cards[0])])  # 停用兩個服務：剩下的重排
        assert grid.columns == 1
    finally:
        grid.hide()


def test_usage_page_default_size_has_two_columns(setup) -> None:
    controller, store, _ = setup
    store.update(lambda s: replace(s, providers=["claude", "codex"]))
    controller.open_settings()
    dialog = dialog_of(controller)
    assert (dialog.width(), dialog.height()) == (1100, 600)  # 維護者 2026-12-04 改矮
    QApplication.processEvents()
    assert dialog.usage_grid.columns == 2
    claude, codex = dialog.usage_panels["claude"], dialog.usage_panels["codex"]
    assert claude.status.minimumHeight() == codex.status.minimumHeight()  # 下面的圖對齊
    store.update(lambda s: replace(s, providers=["codex"]))
    dialog.refresh()
    QApplication.processEvents()
    assert dialog.usage_grid.columns == 1 and not claude.isVisible()


def test_usage_status_rows_align_per_row_to_the_real_height(setup) -> None:
    """實測問題：目前數字區塊被墊得太高（數字卡上面一大塊空白）。
    高度要用實際寬度算（Windows 上換行文字的建議高度會多算行數），而且只對齊同一列的卡片。"""
    controller, store, states = setup
    store.update(lambda s: replace(s, providers=["claude", "codex"]))
    week = NOW + timedelta(days=3)
    fable = Window(True, 20, week, "Fable")
    claude = Usage(Window(True, 10, NOW + timedelta(hours=2), "5h"), Window(True, 50, week, "7d"),
                   NOW, scoped=(fable,))  # fmt: skip
    codex = Usage(Window(True, 5, NOW + timedelta(hours=2), "5h"), Window(True, 9, week, "7d"), NOW)
    states.update(ProviderState("claude", claude, None, False, "cli"))
    states.update(ProviderState("codex", codex, None, False, "codex_cli"))
    controller.open_settings()
    dialog = dialog_of(controller)
    QApplication.processEvents()
    QApplication.processEvents()
    panels = dialog.usage_panels

    def need(pid: str) -> int:
        return panels[pid].status_height()

    assert need("claude") > need("codex")  # Claude 多一行 Fable
    assert dialog.usage_grid.columns == 2  # 同一列：對齊到需要最多的那張，不多墊
    assert panels["claude"].status.minimumHeight() == need("claude")
    assert panels["codex"].status.minimumHeight() == need("claude")

    dialog.resize(700, 760)  # 一欄：各自一列，各用各的高度
    QApplication.processEvents()
    QApplication.processEvents()
    assert dialog.usage_grid.columns == 1
    assert panels["codex"].status.minimumHeight() == need("codex")
    assert panels["claude"].status.minimumHeight() == need("claude")


@pytest.mark.parametrize("setup", [FOUR], indirect=True)
def test_cards_in_a_row_are_the_same_size(setup) -> None:
    """2026-12-26 bug：重新對齊後版面沒跟上，同一列的卡片不一樣高，矮的那張圖表被切掉。"""
    controller, store, states = setup
    week = NOW + timedelta(days=3)
    short = Window(True, 10, NOW + timedelta(hours=2), "5h")
    long = Window(True, 50, week, "7d")
    fable, monthly = Window(True, 20, week, "Fable"), Window(True, 1, week, "30d")
    for pid, usage in (
        ("claude", Usage(short, long, NOW, scoped=(fable,))),
        ("codex", Usage(Window(), monthly, NOW)),
        ("antigravity", Usage(short, long, NOW)),
        ("grok_build", Usage(Window(), monthly, NOW, scoped=(fable, fable))),
    ):
        states.update(ProviderState(pid, usage, None, False, "cli"))
    order = ["claude", "codex", "antigravity", "grok_build"]
    store.update(lambda s: replace(s, providers=tuple(order)))
    dialog = dialog_of(controller)
    for width in (1100, 1000, 1400, 1700, 1100):
        for _ in order:
            order.append(order.pop(0))
            store.update(lambda s: replace(s, providers=tuple(order)))
            dialog.resize(width, 600)
            for _ in range(3):
                QApplication.processEvents()
            for row in dialog.usage_grid.rows():
                assert len({(card.y(), card.height()) for card in row}) == 1, (width, order)
                for card in row:
                    assert isinstance(card, UsagePanel)
                    assert card.height() >= card.needed_height()


def flowing(dialog: SettingsDialog) -> CardFlow | None:
    flow = dialog.usage_grid._flow  # pyright: ignore[reportPrivateUsage]
    return flow if flow is not None and not flow.finished else None


@pytest.mark.parametrize("width", [400, 800])
@pytest.mark.parametrize("scroll", [0, 700])
@pytest.mark.parametrize("order", ["bacd", "dabc", "bcda", "acbd"])
def test_cards_pass_each_other_in_sight(qtbot, order: str, scroll: int, width: int) -> None:
    """2026-12-26：卡片比視窗高。錯身要在看得到的地方，內容不能疊在一起，畫面不能空掉。"""
    area = QScrollArea()
    qtbot.addWidget(area)
    area.setWidgetResizable(True)
    area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    grid = UsageGrid()
    area.setWidget(grid)
    cards = {pid: QWidget() for pid in "abcd"}
    for card in cards.values():
        card.setFixedHeight(870)
    grid.set_cards(list(cards.items()))
    area.resize(width, 500)
    area.show()
    QApplication.processEvents()
    area.verticalScrollBar().setValue(scroll)
    before = grid.places()
    screen = QApplication.primaryScreen()
    grid.set_cards([(pid, cards[pid]) for pid in order])
    QApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest.value)
    grid.flow_from(before, QColor("#80202020"))
    flow = grid._flow  # pyright: ignore[reportPrivateUsage]
    assert flow is not None
    flow._timer.stop()  # pyright: ignore[reportPrivateUsage]
    view = QRectF(0, scroll, width, 500)
    for pid, drop in flow.drops.items():  # 看得到的部分從原本的位置、原本的大小開始
        seen = QRectF(before[pid]).intersected(view)
        assert drop.rect().intersected(view) == seen
    last = {pid: drop.rect().center() for pid, drop in flow.drops.items()}
    frames = 0
    while not flow.finished:
        rects = {pid: drop.rect() for pid, drop in flow.drops.items()}
        shown = flow.shown()
        for p, q in combinations(rects, 2):
            both = rects[p].intersected(rects[q])
            if both.width() * both.height() > 0.35 * rects[p].width() * rects[p].height():
                assert shown[p] + shown[q] < 1.11, (frames, p, q)  # 一張淡出、另一張才淡入
        if len(rects) == 2 and not flow._still:  # pyright: ignore  # 只有兩張：完全不用淡掉
            assert min(shown.values()) > 0.7, frames
        assert any(
            r.intersected(view).height() > 60 and r.intersected(view).width() > 60
            for r in rects.values()
        ) or not rects, frames  # fmt: skip
        flow.grab()
        flow.advance(1 / 60)
        frames += 1
        assert frames < 200
        for pid, drop in flow.drops.items():
            now = drop.rect().center()
            assert (now - last[pid]).manhattanLength() < 110, (frames, pid)  # 不會瞬間跳過去
            last[pid] = now
    if any(before[pid] != cards[pid].geometry() for pid in flow.drops):
        assert frames > 20
    assert grid.places() == {pid: cards[pid].geometry() for pid in order}
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    assert screen.geometry().isValid()  # 刪掉動畫元件不能連 QScreen 一起失效


@pytest.mark.parametrize("setup", [FOUR], indirect=True)
def test_new_order_makes_the_cards_flow(setup, monkeypatch) -> None:
    dialog = glass_dialog(setup, monkeypatch)
    store = setup[1]
    store.update(lambda s: replace(s, providers=("claude", "codex", "antigravity", "grok_build")))
    QApplication.processEvents()
    cards = dialog.usage_grid._cards  # pyright: ignore[reportPrivateUsage]
    assert flowing(dialog) is None
    store.update(lambda s: replace(s, providers=("codex", "claude", "antigravity", "grok_build")))
    assert flowing(dialog) is not None
    assert min(card.height() for _, card in cards) > 40  # 還沒有資料的卡片也看得到


@pytest.mark.parametrize("setup", [FOUR], indirect=True)
@pytest.mark.parametrize("width", [860, 1100, 1500])
@pytest.mark.parametrize("order", ["bacd", "acbd", "cabd", "abdc", "bcad"])
def test_cards_that_stay_look_the_same_while_others_move(
    setup, monkeypatch, order: str, width: int
) -> None:
    """2026-12-26：別的卡片在移動時，沒動的卡片會變黑（內容淡掉、只剩玻璃）。"""
    dialog, store = glass_dialog(setup, monkeypatch), setup[1]
    names = dict(zip("abcd", ("claude", "codex", "antigravity", "grok_build"), strict=True))
    store.update(lambda s: replace(s, providers=tuple(names.values())))
    dialog.resize(width, 700)
    for _ in range(3):
        QApplication.processEvents()
    grid = dialog.usage_grid
    ratio = dialog.devicePixelRatioF()

    def look(card: QWidget) -> QImage:
        area = QRect(card.mapTo(dialog, QPoint()), card.size())
        shown = area & QRect(grid.mapTo(dialog, QPoint()), grid.size()) & dialog.rect()
        whole = dialog.grab().toImage()
        return whole.copy(QRectF(QRectF(shown).topLeft() * ratio, shown.size() * ratio).toRect())

    before = grid.places()
    cards = dict(grid._cards)  # pyright: ignore[reportPrivateUsage]
    looks = {pid: look(card) for pid, card in cards.items() if not card.visibleRegion().isEmpty()}
    store.update(lambda s: replace(s, providers=tuple(names[k] for k in order)))
    flow = flowing(dialog)
    assert flow is not None
    flow._timer.stop()  # pyright: ignore[reportPrivateUsage]
    stay = [pid for pid in looks if cards[pid].geometry() == before[pid]]
    for frame in range(60):
        if flow.finished:
            break
        for pid in stay:
            now = look(cards[pid])
            # 被經過的卡片蓋住的地方不算
            passing = [
                d.rect().adjusted(-3, -3, 3, 3).translated(-cards[pid].pos())
                for d in flow.drops.values()
            ]
            spots = [
                (now.pixelColor(x, y), looks[pid].pixelColor(x, y))
                for x in range(4, now.width() - 4, 9)
                for y in range(4, now.height() - 4, 9)
                if not any(r.contains(QPointF(x, y) / ratio) for r in passing)
            ]
            off = max(
                abs(getattr(a, part)() - getattr(b, part)())
                for a, b in spots
                for part in ("red", "green", "blue")
            )
            assert off <= 4, (frame, pid, off)
        for _ in range(4):
            if not flow.finished:
                flow.advance(1 / 60)


def test_layout_in_use_is_brighter_than_the_one_under_the_mouse(setup, monkeypatch) -> None:
    """2026-12-26：使用中的版面外框太暗，看不出選了哪個。比右邊那條邊：玻璃本身在那裡最淡。"""
    dialog = glass_dialog(setup, monkeypatch)
    dialog.pages.setCurrentIndex(2)
    QApplication.processEvents()

    def edge(name: str) -> float:
        sample = dialog.layout_samples[name]
        box = QRect(sample.mapTo(dialog, QPoint()), sample.size())
        image, ratio = dialog.grab().toImage(), dialog.devicePixelRatioF()
        y = round(box.center().y() * ratio)
        xs = range(round((box.right() - 5) * ratio), round(box.right() * ratio))
        return sum(luminance(image.pixelColor(x, y)) for x in xs)

    other = dialog.layout_samples["rings"]
    monkeypatch.setattr(other, "underMouse", lambda: True)
    other._flow._glow["mouse"] = 1.0  # pyright: ignore[reportPrivateUsage]
    assert edge("bars") > edge("rings") * 1.1


def test_card_flow_can_be_interrupted(setup, monkeypatch) -> None:
    dialog = glass_dialog(setup, monkeypatch)
    controller, store, _ = setup

    def order(*pids: str) -> None:
        store.update(lambda s: replace(s, providers=pids))

    order("claude", "codex")
    QApplication.processEvents()
    order("codex", "claude")
    flow = flowing(dialog)
    assert flow is not None
    for _ in range(8):
        flow.advance(1 / 60)
    halfway = dialog.usage_grid.places()
    order("claude", "codex")  # 流到一半又換：從現在的地方繼續
    again = flowing(dialog)
    assert again is not None and again is not flow and flow.finished
    for pid, place in dialog.usage_grid.places().items():
        assert (place.topLeft() - halfway[pid].topLeft()).manhattanLength() <= 1

    order("claude")  # 關掉一個服務：直接就位
    assert flowing(dialog) is None
    order("claude", "codex")
    assert flowing(dialog) is None
    order("codex", "claude")
    dialog.resize(dialog.width() + 60, dialog.height())
    QApplication.processEvents()
    assert flowing(dialog) is None
    order("claude", "codex")
    assert flowing(dialog) is not None
    dialog.usage_grid._scroll_area().verticalScrollBar().valueChanged.emit(5)  # pyright: ignore
    assert flowing(dialog) is None  # 捲動了：直接就位
    order("codex", "claude")
    assert flowing(dialog) is not None
    dialog.hide()
    assert flowing(dialog) is None

    dialog.show()
    store.update(lambda s: replace(s, widget=replace(s.widget, glass=False)))
    order("claude", "codex")
    assert flowing(dialog_of(controller)) is None  # 一般樣式：直接換位置


def test_plan_badge_is_compact(setup) -> None:
    """實測問題：方案標籤被標題列撐成整列高，外框比文字大很多。"""
    controller, _, states = setup
    week = NOW + timedelta(days=3)
    usage = Usage(Window(True, 10, NOW + timedelta(hours=2), "5h"), Window(True, 50, week, "7d"),
                  NOW, plan="Pro")  # fmt: skip
    states.update(ProviderState("claude", usage, None, False, "cli"))
    controller.open_settings()
    dialog = dialog_of(controller)
    dialog.show()
    QApplication.processEvents()
    panel = dialog.usage_panels["claude"]
    badge, title = panel.badge, panel.title
    assert badge.isVisible() and badge.text() == "PRO"
    assert badge.height() == theme.USAGE_BADGE_HEIGHT < theme.HEADER_ROW_HEIGHT
    assert abs(badge.geometry().center().y() - title.geometry().center().y()) <= 1  # 垂直置中


def _card_order(dialog: SettingsDialog) -> list[str]:
    return [pid for pid, _ in dialog.usage_grid._cards]  # pyright: ignore[reportPrivateUsage]


@pytest.mark.parametrize("glass", [True, False])
def test_usage_card_menu_stays_inside_the_dashboard(setup, monkeypatch, glass: bool) -> None:
    """2026-12-26 bug：最右邊那張卡的「⋯」選單往右展開，超出儀錶板視窗。"""
    dialog = glass_dialog(setup, monkeypatch) if glass else dialog_of(setup[0])
    dialog.setGeometry(20, 20, 640, 600)  # 測試的虛擬螢幕只有 800 寬
    QApplication.processEvents()
    panel = max(dialog.usage_panels.values(), key=lambda p: p.more.mapToGlobal(QPoint()).x())
    seen: list[tuple[int, int]] = []

    def look() -> None:
        menu, more = panel.order_menu, panel.more
        seen.append((menu.geometry().right(), more.mapToGlobal(more.rect().topRight()).x()))
        menu.close()

    QTimer.singleShot(50, look)
    panel.more.showMenu()  # 選單關掉才回來
    menu_right, button_right = seen[0]
    assert abs(menu_right - button_right) <= 1
    assert menu_right <= dialog.geometry().right()


def test_usage_cards_reorder_from_the_menu(setup) -> None:
    """「⋯」選單移動卡片：改的是 providers（小工具跟著變）；兩端的項目不能按；
    只剩一張時沒有把手；可恢復預設。"""
    controller, store, _ = setup
    store.update(lambda s: replace(s, providers=["claude", "codex"]))
    controller.open_settings()
    dialog = dialog_of(controller)
    claude, codex = dialog.usage_panels["claude"], dialog.usage_panels["codex"]
    assert _card_order(dialog) == ["claude", "codex"]
    assert not claude.order_items["prev"].isEnabled()
    assert claude.order_items["last"].isEnabled()
    assert not codex.order_items["next"].isEnabled()

    codex.order_items["first"].trigger()
    assert store.current.providers == ("codex", "claude")
    assert _card_order(dialog) == ["codex", "claude"]
    assert [c.provider_id for c in controller.widget.vm.columns] == ["codex", "claude"]
    assert not codex.order_items["first"].isEnabled()
    assert claude.order_items["prev"].isEnabled()

    codex.order_action.emit("reset")  # 回到 Claude／Codex／Antigravity／Grok Build 的固定順序
    assert store.current.providers == ("claude", "codex")
    assert _card_order(dialog) == ["claude", "codex"]

    store.update(lambda s: replace(s, providers=["claude"]))
    dialog.refresh()
    assert _card_order(dialog) == ["claude"]
    assert claude.grip.isHidden()
    assert not claude.order_items["next"].isEnabled()

    claude.order_action.emit("reset")
    assert store.current.providers == ("claude",)


def _contrast(menu, action) -> int:
    """選單某一列文字跟背景最大的亮度差（越小越淡）。"""
    image = menu.grab().toImage()
    rect = menu.actionGeometry(action)
    background = image.pixelColor(rect.left() + 2, rect.center().y()).lightness()
    return max(
        abs(image.pixelColor(x, y).lightness() - background)
        for x in range(rect.left(), rect.right(), 2)
        for y in range(rect.top(), rect.bottom())
    )


def test_disabled_order_items_look_gray(setup) -> None:
    """實測問題：樣式表的 QWidget 文字色蓋掉了停用項目的灰色，看起來能按、其實按不了。"""
    controller, store, _ = setup
    store.update(lambda s: replace(s, providers=["claude", "codex"]))
    controller.open_settings()
    panel = dialog_of(controller).usage_panels["claude"]  # 第一張：往前不能按、往後可以
    menu = panel.order_menu
    menu.popup(QPoint(0, 0))
    QApplication.processEvents()
    try:
        enabled = _contrast(menu, panel.order_items["next"])
        disabled = _contrast(menu, panel.order_items["prev"])
        assert disabled < enabled * 0.6
    finally:
        menu.hide()


def _grip_event(grip, kind: QEvent.Type, global_pos: QPoint) -> None:
    from PySide6.QtGui import QMouseEvent

    buttons = (
        Qt.MouseButton.NoButton
        if kind == QEvent.Type.MouseButtonRelease
        else Qt.MouseButton.LeftButton
    )
    event = QMouseEvent(
        kind,
        QPointF(grip.mapFromGlobal(global_pos)),
        QPointF(global_pos),
        Qt.MouseButton.LeftButton if kind != QEvent.Type.MouseMove else Qt.MouseButton.NoButton,
        buttons,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(grip, event)


def _drag(grip, *points: QPoint, release: bool = True) -> None:
    """按住把手、依序移到 `points`（螢幕座標），最後在最後一點放開。"""
    _grip_event(grip, QEvent.Type.MouseButtonPress, grip.mapToGlobal(grip.rect().center()))
    for point in points:
        _grip_event(grip, QEvent.Type.MouseMove, point)
    if release:
        _grip_event(grip, QEvent.Type.MouseButtonRelease, points[-1])


def test_usage_cards_drag_with_the_grip(setup) -> None:
    """拖拉：一欄看上下半、多欄看左右半；拖的時候有插入線，放開就存新的順序。"""
    controller, store, _ = setup
    store.update(lambda s: replace(s, providers=["claude", "codex"]))
    controller.open_settings()
    dialog = dialog_of(controller)
    QApplication.processEvents()
    grid = dialog.usage_grid
    assert grid.columns == 2
    codex = dialog.usage_panels["codex"].geometry()
    assert grid.target_at(QPoint(codex.left() + 5, codex.top() + 5)) == ("codex", False)
    assert grid.target_at(QPoint(codex.right() - 5, codex.top() + 5)) == ("codex", True)

    grip = dialog.usage_panels["claude"].grip
    right_of_codex = grid.mapToGlobal(QPoint(codex.right() - 5, codex.center().y()))
    _drag(grip, right_of_codex, release=False)
    assert grid.indicator.isVisible()
    _grip_event(grip, QEvent.Type.MouseButtonRelease, right_of_codex)
    assert store.current.providers == ("codex", "claude")
    assert _card_order(dialog) == ["codex", "claude"]
    assert [c.provider_id for c in controller.widget.vm.columns] == ["codex", "claude"]
    assert not grid.indicator.isVisible()

    dialog.resize(700, 760)  # 一欄：看上下半
    QApplication.processEvents()
    top = dialog.usage_panels["codex"].geometry()
    assert grid.columns == 1
    assert grid.target_at(QPoint(top.center().x(), top.top() + 5)) == ("codex", False)
    assert grid.target_at(QPoint(top.center().x(), top.bottom() - 5)) == ("codex", True)


def test_usage_card_drag_outside_cancels(setup) -> None:
    """拖到捲動區外（例如導覽列）放開＝取消；只按一下把手不算拖拉。"""
    controller, store, _ = setup
    store.update(lambda s: replace(s, providers=["claude", "codex"]))
    controller.open_settings()
    dialog = dialog_of(controller)
    QApplication.processEvents()
    grip = dialog.usage_panels["claude"].grip
    _drag(grip, dialog.nav.mapToGlobal(dialog.nav.rect().center()))
    assert tuple(store.current.providers) == ("claude", "codex")
    assert not dialog.usage_grid.indicator.isVisible()
    _drag(grip, grip.mapToGlobal(grip.rect().center()))  # 沒移動就放開
    assert tuple(store.current.providers) == ("claude", "codex")


def test_usage_card_drag_scrolls_at_the_edge(setup, qtbot) -> None:
    """實測問題：Windows 的系統拖拉（QDrag）會讓事件迴圈停住，拖到邊緣不會自動捲動。
    改成自己處理拖拉後，停在捲動區下緣不動也會一直捲。"""
    controller, store, _ = setup
    store.update(lambda s: replace(s, providers=["claude", "codex"]))
    controller.open_settings()
    dialog = dialog_of(controller)
    dialog.usage_grid.setMinimumHeight(1800)  # 內容比視窗高才捲得動
    dialog.resize(700, 600)
    QApplication.processEvents()
    grid = dialog.usage_grid
    area = grid._scroll_area()  # pyright: ignore[reportPrivateUsage]
    assert area is not None
    bar = area.verticalScrollBar()
    assert bar.maximum() > 0 and bar.value() == 0
    viewport = area.viewport()
    near_bottom = viewport.mapToGlobal(QPoint(viewport.width() // 2, viewport.height() - 10))
    _drag(dialog.usage_panels["claude"].grip, near_bottom, release=False)
    qtbot.waitUntil(lambda: bar.value() >= 60, timeout=2000)  # 滑鼠沒再動，還是一直捲
    _grip_event(dialog.usage_panels["claude"].grip, QEvent.Type.MouseButtonRelease, near_bottom)
    at = bar.value()
    qtbot.wait(150)
    assert bar.value() == at  # 放開就停


def test_kpi_text_wraps_and_rows_align(qapp, tmp_path: Path) -> None:
    """實測問題：說明文字太長會換成兩行，固定高度的數字卡把第二行切掉。
    改成文字換行、數字卡高度跟著需要的行數，同一列的卡片對齊到最高那張（維護者選）。"""
    store = SettingsStore(tmp_path / "settings.json")
    store.load()
    store.update(lambda s: replace(s, language="zh-TW", providers=("claude", "codex")))
    clock = FakeClock(NOW)
    history = History(tmp_path / "history.db", clock)
    states = StateStore()
    states.subscribe(history.record)
    controller = Controller(
        qapp, store, states, CATALOG, clock,
        refresh=lambda: None, log_file=tmp_path / "monitor.log", on_quit=lambda: None,
        history=history,
    )  # fmt: skip
    controller.start()
    try:
        week = NOW + timedelta(days=3)
        for pid in ("claude", "codex"):
            for minutes, percent in ((0, 10), (5, 30)):
                at = NOW - timedelta(hours=1) + timedelta(minutes=minutes)
                usage = Usage(Window(True, percent, NOW + timedelta(hours=2), "5h"),
                              Window(True, 50, week, "7d"), at)  # fmt: skip
                states.update(ProviderState(pid, usage, None, False, "cli"))
        controller.open_settings()
        dialog = dialog_of(controller)
        dialog.show()
        for _ in range(3):
            QApplication.processEvents()
        claude, codex = dialog.usage_panels["claude"], dialog.usage_panels["codex"]
        assert dialog.usage_grid.columns == 2
        wait = "用滿 2 個 5h 後才算得出來"
        box = claude.kpis.boxes[2]
        assert box.detail.text() == wait  # 完整文字，不截斷
        one_line = box.detail.fontMetrics().height()
        assert box.detail.heightForWidth(box.detail.width()) > one_line * 1.5  # 真的換行了
        for panel in (claude, codex):  # 每張數字卡都裝得下
            for b in panel.kpis.boxes:
                layout = b.layout()
                assert layout is not None
                assert layout.totalHeightForWidth(b.width()) <= b.height()
        assert claude.kpis.height() == codex.kpis.height() > theme.KPI_HEIGHT  # 同一列對齊
    finally:
        controller.shutdown()


def test_group_buttons_choose_the_group(qapp) -> None:
    """Antigravity 有兩組以上時標題列有分組切換；點了就送出訊號，選擇只存在記憶體。"""
    from usage_monitor.core.i18n import Lang
    from usage_monitor.services.history import Sample
    from usage_monitor.ui.settings_dialog.usage_page import UsagePanel
    from usage_monitor.ui.usage_vm import build_service_usage

    reset = NOW + timedelta(days=2)
    samples = [
        Sample("antigravity", "scoped", "Gem", NOW, 30, reset),
        Sample("antigravity", "scoped", "C/G", NOW, 50, reset),
    ]
    provider = ("antigravity", "Antigravity")
    panel = UsagePanel("antigravity", "Antigravity", theme.DIALOG_DARK, Lang.ZH_TW)
    panel.set_vm(build_service_usage(provider, None, samples, NOW))
    assert panel.group == "C/G"
    chosen: list[str] = []
    panel.group_chosen.connect(chosen.append)
    panel._group_buttons["Gem"].click()  # pyright: ignore[reportPrivateUsage]
    assert chosen == ["Gem"] and panel.group == "Gem"
    panel.set_vm(build_service_usage(provider, None, samples, NOW, group=panel.group))
    assert panel._group_buttons["Gem"].isChecked()  # pyright: ignore[reportPrivateUsage]
    panel.set_vm(build_service_usage(provider, None, samples[:1], NOW, group="Gem"))
    assert panel.groups_box.isHidden()  # 只剩一組：不用切換
    panel.grab()


def test_widget_layout_is_picked_by_clicking_a_sample(setup, qtbot) -> None:
    controller, store, _ = setup
    dialog = dialog_of(controller)
    bars, rings = dialog.layout_samples["bars"], dialog.layout_samples["rings"]
    assert (bars.text(), rings.text()) == ("長條", "圓環")
    assert bars.isChecked()
    dialog.nav.setCurrentRow(2)
    qtbot.mouseClick(rings, Qt.MouseButton.LeftButton)
    assert store.current.widget.layout == "rings"
    assert not bars.isChecked()
    qtbot.keyClick(rings, Qt.Key.Key_Left)  # 只用鍵盤也能選
    assert store.current.widget.layout == "bars"

    store.update(lambda s: replace(s, widget=replace(s.widget, layout="rings")))
    dialog.refresh()
    assert rings.isChecked()


@pytest.mark.usefixtures("qapp")
@pytest.mark.parametrize("palette", [theme.DIALOG_DARK, theme.DIALOG_LIGHT, theme.DIALOG_GLASS])
def test_layout_samples_draw_the_real_widget(palette: theme.DialogPalette) -> None:
    def warned(layout: str, width: int) -> int:
        """示範數字的 Codex 是 76%：樣本裡要看得到黃色。"""
        sample = LayoutSample(layout, "x", palette, Lang.EN)
        sample.resize(width, sample.sizeHint().height())
        image = sample.grab().toImage()
        warn = QColor(theme.dialog_levels(palette).warn)
        glows = palette == theme.DIALOG_GLASS and layout == "rings"

        def yellow(c: QColor) -> bool:
            if glows:  # 亮度從中間往外變，只有色相一樣
                near = abs(c.hue() - QColor(theme.RING_LIGHT_WARN).hue()) <= 6
                return near and c.saturation() > 90 and c.value() > 200
            return c.rgb() == warn.rgb()

        xs = [
            x
            for x in range(image.width())
            for y in range(image.height())
            if yellow(image.pixelColor(x, y))
        ]
        assert max(xs) < image.width() - 10  # 窄的時候要縮小，不能被切掉
        return len(xs)

    for layout in ("bars", "rings"):
        assert warned(layout, 420) > 0
        assert warned(layout, 200) > 0
