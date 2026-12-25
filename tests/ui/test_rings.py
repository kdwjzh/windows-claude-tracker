"""圓環版的繪製和切換（ADR 0014）。"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

pytest.importorskip("pytestqt")
pytest.importorskip("PySide6.QtGui", exc_type=ImportError)

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter
from PySide6.QtWidgets import QApplication

from fakes import FakeClock, FakeProvider
from usage_monitor.core.errors import ErrKind, PollError
from usage_monitor.core.models import ProviderState, Usage, Window
from usage_monitor.platform.clock import SystemClock
from usage_monitor.services.scheduler import Scheduler
from usage_monitor.services.settings.store import SettingsStore
from usage_monitor.services.state_store import StateStore
from usage_monitor.ui import theme
from usage_monitor.ui.controller import Controller
from usage_monitor.ui.hovercard import HoverCard
from usage_monitor.ui.viewmodel import build_widget_vm
from usage_monitor.ui.widget import painter, rings
from usage_monitor.ui.widget.widget import UsageWidget

pytestmark = pytest.mark.qt

NOW = datetime(2026, 12, 25, 8, tzinfo=UTC)
M = theme.RING_METRICS
CATALOG = [("claude", "Claude"), ("codex", "Codex")]


def state(percent: float, long: float = 0) -> ProviderState:
    reset = NOW + timedelta(hours=2)
    u = Usage(Window(True, percent, reset, "5h"), Window(True, long, reset, "7d"), NOW)
    return ProviderState("claude", u, None, False, None)


def draw(s: ProviderState | None, palette: theme.Palette, *, locked: bool = False) -> QImage:
    states = {"claude": s} if s else {}
    vm = build_widget_vm(CATALOG[:1], states, NOW, locked=locked)
    lay = rings.layout(vm)
    image = QImage(lay.width, lay.height, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QColor(0, 0, 0, 0))
    p = QPainter(image)
    rings.paint(p, vm, palette)
    p.end()
    return image


def right_of_ring(image: QImage) -> str:
    """3 點鐘方向的外圈：用量超過 25% 才會亮。"""
    x = M.grip_pad_l + M.grip_w + M.grip_pad_r + M.size - 2
    return image.pixelColor(x, M.pad_t + M.size // 2).name()


@pytest.mark.usefixtures("qapp")
@pytest.mark.parametrize("palette", [theme.DARK, theme.LIGHT, theme.GLASS])
@pytest.mark.parametrize("locked", [True, False])
def test_ring_uses_service_colour_until_warning(palette: theme.Palette, locked: bool) -> None:
    def colour(percent: float) -> str:
        return right_of_ring(draw(state(percent), palette, locked=locked))

    expected = [palette.title_color("claude"), palette.warn, palette.crit]
    if palette is theme.GLASS:  # 會發光：量到的是中間那條亮線
        light = (theme.RING_LIGHT["claude"], theme.RING_LIGHT_WARN, theme.RING_LIGHT_CRIT)
        for percent, c in zip((60, 70, 90), light, strict=True):
            drawn, core = QColor(colour(percent)), rings.core_color(QColor(c))
            pairs = zip(drawn.getRgb(), core.getRgb(), strict=True)  # type: ignore[arg-type]
            assert all(abs(a - b) <= 2 for a, b in pairs)  # 疊著畫會差一點四捨五入
        return
    assert [colour(60), colour(70), colour(90)] == expected
    assert colour(10) not in expected
    draw(None, palette)  # 讀取中也要畫得出來


@pytest.mark.usefixtures("qapp")
def test_columns_do_not_overlap_and_fit() -> None:
    lay = rings.layout(build_widget_vm(CATALOG, {}, NOW))
    first, second = lay.columns
    assert first.right() < second.left()
    assert QRect(0, 0, lay.width, lay.height).contains(second)
    assert lay.radius == lay.height / 2


@pytest.fixture
def setup(qapp, tmp_path: Path) -> Iterator[tuple[Controller, SettingsStore, StateStore]]:
    store = SettingsStore(tmp_path / "settings.json")
    store.load()
    states = StateStore()
    controller = Controller(
        qapp, store, states, CATALOG, FakeClock(NOW), refresh=lambda: None,
        log_file=tmp_path / "monitor.log", on_quit=lambda: None,
    )  # fmt: skip
    controller.start()
    yield controller, store, states
    controller.shutdown()


def switch(store: SettingsStore, layout: str) -> None:
    store.update(lambda s: replace(s, widget=replace(s.widget, layout=layout)))


def test_switching_layout_keeps_the_default_corner(setup, qtbot) -> None:
    controller, store, _ = setup
    widget = controller.widget
    before = widget.geometry()
    switch(store, "rings")
    qtbot.waitUntil(lambda: widget.height() != before.height())
    assert (widget.geometry().right(), widget.geometry().bottom()) == (
        before.right(),
        before.bottom(),
    )
    assert store.current.widget.pos is None  # 沒拖過就不存位置
    assert widget.grab().width() > 0
    switch(store, "bars")
    qtbot.waitUntil(lambda: widget.geometry() == before)


def test_new_data_turns_the_arc_twice(setup, qtbot) -> None:
    controller, store, states = setup
    switch(store, "rings")
    qtbot.waitUntil(lambda: controller.widget.height() == rings.layout(controller.widget.vm).height)
    spin = controller.widget._spin  # pyright: ignore[reportPrivateUsage]
    states.update(state(36, 18))
    qtbot.waitUntil(lambda: 0 < spin.get("claude", (0, 0))[0] < 720)
    outer, inner = spin["claude"]
    assert outer < inner  # 內圈快一點
    qtbot.waitUntil(lambda: spin["claude"] == (720, 720))


def test_arc_follows_the_screen_refresh_rate(setup, qtbot, monkeypatch) -> None:
    """2026-12-25 bug：120 Hz 的螢幕上動畫只有 60 格／秒，轉起來卡卡的。"""
    controller, store, _ = setup
    widget = controller.widget
    switch(store, "rings")
    qtbot.waitUntil(lambda: widget.height() == rings.layout(widget.vm).height)

    class Screen120:
        def refreshRate(self) -> float:  # noqa: N802
            return 120.0

    monkeypatch.setattr(widget, "screen", Screen120)
    widget.spin()
    timer = widget._spin_timer  # pyright: ignore[reportPrivateUsage]
    assert timer.interval() == 8
    qtbot.waitUntil(lambda: not timer.isActive())  # 轉完就停，不會一直重畫


@pytest.mark.usefixtures("qapp")
def test_rings_are_not_taller_than_the_bars() -> None:
    vm = build_widget_vm(CATALOG, {}, NOW)
    assert rings.layout(vm).height <= painter.layout(vm).height


@pytest.mark.parametrize("pos", [None, (100, 100)])
def test_switch_is_drawn_before_anything_slow(setup, monkeypatch, pos) -> None:
    """2026-12-25 bug：視窗先縮小、設定頁忙完才重畫，中間 0.25 秒看到被切掉的長條。"""
    controller, store, _ = setup
    widget = controller.widget
    store.update(lambda s: replace(s, widget=replace(s.widget, pos=pos)))
    controller.open_settings()
    dialog = controller._dialog  # pyright: ignore[reportPrivateUsage]
    assert dialog is not None
    painted: list[QRect] = []
    seen: list[tuple[bool, bool]] = []
    paint, refresh = rings.paint, dialog.refresh

    def record_paint(*args, **kwargs) -> None:
        painted.append(widget.geometry())
        paint(*args, **kwargs)

    def record_refresh(**kwargs) -> None:
        seen.append((bool(painted), kwargs.get("services", True)))
        refresh(**kwargs)

    monkeypatch.setattr(rings, "paint", record_paint)
    monkeypatch.setattr(dialog, "refresh", record_refresh)
    switch(store, "rings")
    assert seen
    assert all(entry == (True, False) for entry in seen)  # 畫好了才更新設定頁，也不重算用量頁
    assert painted[0] == widget.geometry()  # 第一次畫就在最後的位置


@pytest.mark.parametrize("x", [8, 40, 200, 350, 600])
@pytest.mark.parametrize("y", [8, 300, 700])
def test_switching_back_returns_to_the_same_place(setup, x: int, y: int) -> None:
    """2026-12-25 bug：膠囊在中間 → 長條頂到左邊 → 換回來留在左邊。"""
    controller, store, _ = setup
    store.update(lambda s: replace(s, providers=("claude", "codex")))
    switch(store, "rings")
    widget = controller.widget
    widget.move(x, y)
    widget.drag_finished.emit()  # 使用者拖到這裡
    home = widget.geometry()
    screen = widget.screen().availableGeometry()
    for _ in range(3):
        switch(store, "bars")
        assert screen.contains(widget.geometry())
        assert widget.geometry().intersects(home)
        switch(store, "rings")
        assert widget.geometry() == home
    assert store.current.widget.pos == (home.x() - screen.x(), home.y() - screen.y())


@pytest.fixture
def fresh_logos() -> Iterator[None]:
    rings.logo.cache_clear()
    yield
    rings.logo.cache_clear()


@pytest.mark.parametrize("dark", [True, False])
def test_every_service_has_a_logo(dark: bool) -> None:
    for pid in ("claude", "codex", "antigravity", "grok_build"):
        image = rings.logo(pid, dark, 18)
        assert image is not None, pid
        assert (image.width(), image.height()) == (18, 18)


def test_single_colour_logos_follow_the_theme() -> None:
    def brightest(dark: bool) -> int:
        image = rings.logo("codex", dark, 18)
        assert image is not None
        pixels = [image.pixelColor(x, y) for x in range(18) for y in range(18)]
        return max(c.lightness() for c in pixels if c.alpha() > 128)

    assert brightest(dark=True) == 255
    assert brightest(dark=False) == 0


@pytest.mark.usefixtures("qapp", "fresh_logos")
def test_letter_is_drawn_without_a_logo_file(monkeypatch, tmp_path: Path) -> None:
    """新服務還沒有標誌、或圖檔讀不到時，要照樣畫得出來。"""
    letters: list[str] = []
    monkeypatch.setattr(rings, "draw_text", lambda p, r, text, *a: letters.append(text))
    draw(state(50), theme.DARK)
    assert "C" not in letters
    (tmp_path / "claude.png").write_bytes(b"broken")
    monkeypatch.setattr(rings.paths, "logos_dir", lambda: tmp_path)
    rings.logo.cache_clear()
    draw(state(50), theme.DARK)
    assert "C" in letters


def test_rings_turn_on_every_automatic_update(setup, qtbot, monkeypatch) -> None:
    """不只雙擊：排程自己更新也要轉，就算用量沒變。"""
    controller, store, states = setup
    switch(store, "rings")
    # 跑測試的電腦正好在全螢幕看影片時，小工具會隱藏、不轉
    monkeypatch.setattr("usage_monitor.platform.fullscreen.is_foreground_fullscreen", lambda: False)
    monkeypatch.setattr("usage_monitor.services.scheduler.MIN_DELAY_SECONDS", 0.5)
    usage = Usage(Window(True, 42, None, "5h"), Window(True, 60, None, "7d"), NOW)
    provider = FakeProvider("claude", [usage])
    scheduler = Scheduler([provider], states, SystemClock(), interval_minutes=0.05)
    widget = controller.widget
    scheduler.start()
    try:
        for _ in range(2):  # 第一次是啟動時的更新，第二次才是時間到的自動更新
            qtbot.waitUntil(lambda: widget.spinning, timeout=8000)
            spin = widget._spin  # pyright: ignore[reportPrivateUsage]
            qtbot.waitUntil(lambda s=spin: 0 < min(s.get("claude", (0, 0))) < 720)
            qtbot.waitUntil(lambda: not widget.spinning)
        assert provider.poll_count >= 2
    finally:
        scheduler.stop()


def test_open_dashboard_waits_for_the_spin(setup, qtbot, monkeypatch) -> None:
    """2026-12-25 bug：開著儀表板時，每筆新資料都重算用量頁，轉圈停住 0.12 秒以上。"""
    controller, store, states = setup
    switch(store, "rings")
    controller.open_settings()
    dialog = controller._dialog  # pyright: ignore[reportPrivateUsage]
    assert dialog is not None
    seen: list[bool] = []
    refresh = dialog.refresh_services

    def record() -> None:
        seen.append(controller.widget.spinning)
        refresh()

    monkeypatch.setattr(dialog, "refresh_services", record)
    monkeypatch.setattr(theme, "RING_SPIN_MS", 200)
    states.update(state(42, 18))
    qtbot.waitUntil(lambda: controller.widget.spinning)
    states.update(replace(state(50, 20), provider_id="codex"))
    qtbot.waitUntil(lambda: bool(seen))
    assert seen == [False]  # 全部轉完才更新，而且只更新一次

    switch(store, "bars")  # 長條版不會轉，立刻更新
    seen.clear()
    states.update(state(60, 30))
    qtbot.waitUntil(lambda: bool(seen), timeout=150)


@pytest.mark.usefixtures("qapp")
def test_outer_ring_turns_with_the_inner_arc() -> None:
    vm = build_widget_vm(CATALOG[:1], {"claude": state(25)}, NOW)
    lay = rings.layout(vm)

    def lit(spin: float) -> tuple[bool, bool]:
        """（右上, 左下）的外圈有沒有亮。"""
        image = QImage(lay.width, lay.height, QImage.Format.Format_ARGB32_Premultiplied)
        p = QPainter(image)
        rings.paint(p, vm, theme.DARK, spin={"claude": (spin, 0)})
        p.end()
        cx, cy = lay.columns[0].center().x() + 0.5, M.pad_t + M.size / 2
        off = (M.size - M.ring_w) / 2 * 0.7071
        color = theme.DARK.title_color("claude")
        at = [(cx + off, cy - off), (cx - off, cy + off)]
        a, b = (image.pixelColor(int(x), int(y)).name() == color for x, y in at)
        return a, b

    assert lit(0) == (True, False)
    assert lit(180) == (False, True)
    assert lit(720) == (True, False)


@pytest.mark.usefixtures("qapp")
@pytest.mark.parametrize("palette", [theme.GLASS, theme.DARK])
def test_rings_glow_only_on_glass(palette: theme.Palette) -> None:
    vm = build_widget_vm(CATALOG[:1], {"claude": state(25)}, NOW)
    lay = rings.layout(vm)
    image = QImage(lay.width, lay.height, QImage.Format.Format_ARGB32_Premultiplied)
    blank = QImage(image.size(), image.format())
    for target, shown in ((image, vm), (blank, build_widget_vm(CATALOG[:1], {}, NOW))):
        target.fill(QColor("black"))
        p = QPainter(target)
        rings.paint(p, shown, palette)
        p.end()
    x = lay.columns[0].center().x() + 0.5 + (M.size / 2 + 1.5) * 0.7071  # 外圈右上方外面一點
    y = M.pad_t + M.size / 2 - (M.size / 2 + 1.5) * 0.7071
    changed = image.pixelColor(int(x), int(y)) != blank.pixelColor(int(x), int(y))
    assert changed is (palette is theme.GLASS)


def test_all_rings_start_together_at_different_speeds(setup, qtbot) -> None:
    """2026-12-25：各服務的資料差 0.3–1.4 秒到，圓環看起來一個接一個開始。"""
    controller, store, states = setup
    widget = controller.widget
    store.update(lambda s: replace(s, providers=("claude", "codex")))
    switch(store, "rings")
    spin = widget._spin  # pyright: ignore[reportPrivateUsage]
    states.update(state(36, 18))
    qtbot.waitUntil(lambda: spin.get("claude", (0, 0))[0] > 90)
    assert (0, 0) < spin["codex"] < spin["claude"]  # 第一筆資料到就一起開始，後面的欄慢一點
    before = dict(spin)
    states.update(replace(state(50, 20), provider_id="codex"))  # 轉到一半才到：不重來
    qtbot.wait(50)
    assert spin["codex"] > before["codex"]
    qtbot.waitUntil(lambda: not widget.spinning)
    assert set(spin.values()) == {(720, 720)}


@pytest.mark.usefixtures("qapp")
def test_stale_ring_does_not_turn() -> None:
    error = PollError(ErrKind.TRANSIENT, "x")
    vm = build_widget_vm(
        CATALOG[:1], {"claude": replace(state(25, 30), error=error, stale=True)}, NOW
    )

    def image(angle: float) -> QImage:
        lay = rings.layout(vm)
        image = QImage(lay.width, lay.height, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(QColor(0, 0, 0, 0))
        p = QPainter(image)
        rings.paint(p, vm, theme.DARK, spin={"claude": (angle, angle)})
        p.end()
        return image

    assert image(0) == image(180)


@pytest.mark.usefixtures("qapp")
@pytest.mark.parametrize("locked", [True, False])
def test_upright_rings_fit_and_look_the_same(locked: bool) -> None:
    vm = build_widget_vm(CATALOG, {"claude": state(60, 30)}, NOW, locked=locked)
    lay = rings.layout(vm, upright=True)
    assert lay.width < lay.height
    first, second = lay.columns
    assert first.bottom() < second.y()
    assert QRect(0, 0, lay.width, lay.height).contains(second)

    def ring(upright: bool) -> QImage:
        size = rings.layout(vm, upright=upright)
        image = QImage(size.width, size.height, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(QColor(0, 0, 0, 0))
        p = QPainter(image)
        rings.paint(p, vm, theme.DARK, upright=upright)
        p.end()
        column = size.columns[0]
        x = column.x() + (column.width() - M.size) // 2
        return image.copy(x, column.y() + M.pad_t, M.size, M.size + M.text_gap + M.text_h)

    assert ring(True) == ring(False)


class Drag:
    """按住小工具上的一點拖曳；座標是小工具左上角要到的位置。"""

    def __init__(self, widget: UsageWidget) -> None:
        self.widget = widget
        self.cursor = widget.pos() + QPoint(15, 15)
        self._send(QEvent.Type.MouseButtonPress)

    def _send(self, kind: QEvent.Type) -> None:
        button = Qt.MouseButton.LeftButton
        local = QPointF(self.widget.mapFromGlobal(self.cursor))
        none = Qt.KeyboardModifier.NoModifier
        event = QMouseEvent(kind, local, QPointF(self.cursor), button, button, none)
        QApplication.sendEvent(self.widget, event)

    def to(self, x: int, y: int) -> None:
        self.cursor += QPoint(x, y) - self.widget.pos()
        self._send(QEvent.Type.MouseMove)

    def drop(self) -> None:
        self._send(QEvent.Type.MouseButtonRelease)


def upright(widget: UsageWidget) -> bool:
    return widget.width() < widget.height()


@pytest.mark.parametrize("side", ["left", "right"])
def test_rings_turn_while_held_at_the_side(setup, qtbot, monkeypatch, side: str) -> None:
    monkeypatch.setattr(theme, "FLIP_HOLD_MS", 100)
    controller, store, _ = setup
    switch(store, "rings")
    widget = controller.widget
    screen = widget.screen().availableGeometry()
    wide = widget.size()
    drag = Drag(widget)

    def edge() -> int:
        return screen.x() - 20 if side == "left" else screen.right() + 21 - widget.width()

    drag.to(edge(), 300)
    assert not upright(widget)
    qtbot.waitUntil(lambda: upright(widget))  # 還按著就換好了
    gap = widget.x() - screen.x() if side == "left" else screen.right() - widget.geometry().right()
    assert gap == theme.SNAP_MARGIN
    drag.to(edge(), -20)  # 角落：維持直向
    qtbot.wait(200)
    assert upright(widget)
    drag.drop()
    assert store.current.widget.upright

    drag = Drag(widget)
    drag.to(350, 300)
    qtbot.wait(200)
    assert upright(widget)  # 畫面中間不換
    drag.to(350, screen.y() - 5)
    qtbot.waitUntil(lambda: not upright(widget))
    assert widget.y() == screen.y() + theme.SNAP_MARGIN
    qtbot.wait(200)
    assert not upright(widget)
    drag.drop()
    assert widget.size() == wide
    assert not store.current.widget.upright


def test_quick_drags_only_move_the_widget(setup, qtbot, monkeypatch) -> None:
    """2026-12-25：只是想調整位置，不該換方向。"""
    monkeypatch.setattr(theme, "FLIP_HOLD_MS", 150)
    controller, store, _ = setup
    switch(store, "rings")
    widget = controller.widget
    drag = Drag(widget)
    for y in range(100, 400, 30):  # 沿著邊緣一直移動，總共超過停留時間
        drag.to(-5, y)
        qtbot.wait(25)
    drag.drop()
    qtbot.wait(250)  # 放開後也不會補換
    assert not upright(widget)
    assert widget.x() == widget.screen().availableGeometry().x() + theme.SNAP_MARGIN

    drag = Drag(widget)
    drag.to(-5, 300)
    qtbot.wait(50)
    drag.to(0, 300)  # 換方向前退回螢幕裡；貼著邊緣不算
    qtbot.wait(250)
    assert not upright(widget)
    drag.drop()


def test_bars_never_turn(setup, qtbot, monkeypatch) -> None:
    monkeypatch.setattr(theme, "FLIP_HOLD_MS", 20)
    controller, _, _ = setup
    wide = controller.widget.size()
    drag = Drag(controller.widget)
    drag.to(-5, 300)
    qtbot.wait(100)
    drag.drop()
    assert controller.widget.size() == wide


def test_direction_is_kept_until_the_position_is_reset(setup, qtbot, monkeypatch) -> None:
    monkeypatch.setattr(theme, "FLIP_HOLD_MS", 20)
    controller, store, _ = setup
    switch(store, "rings")
    widget = controller.widget
    drag = Drag(widget)
    drag.to(-5, 300)
    qtbot.waitUntil(lambda: upright(widget))
    drag.drop()
    size = widget.size()
    switch(store, "bars")
    assert not upright(widget)
    switch(store, "rings")
    assert widget.size() == size
    saved = store.current.widget
    restarted = UsageWidget(widget.vm, theme.DARK, 1.0, saved.layout, saved.upright)
    assert restarted.size() == size
    restarted.deleteLater()
    controller.reset_position()
    assert not upright(widget)
    assert not store.current.widget.upright


@pytest.mark.usefixtures("qapp")
@pytest.mark.parametrize("x", [8, 1872])
@pytest.mark.parametrize("y", [8, 500, 1000])
def test_card_is_beside_an_upright_widget(x: int, y: int) -> None:
    area = QRect(0, 0, 1920, 1040)
    anchor = QRect(x, y, 40, 40)
    card = HoverCard(theme.DARK)
    card.show_for(build_widget_vm(CATALOG, {}, NOW).columns[0].hover, anchor, area, beside=True)
    assert area.contains(card.geometry())
    assert not card.geometry().intersects(anchor)
    assert (card.x() > x) == (x == 8)  # 朝螢幕中間
    card.hide()
    card.deleteLater()


@pytest.mark.parametrize("beside", [False, True])
@pytest.mark.parametrize("pos", [(8, 8), (800, 150), (800, 600), (1750, 990)])
def test_card_stays_put_for_every_service(setup, pos: tuple[int, int], beside: bool) -> None:
    """2026-12-25 bug：卡片跟著滑鼠停的那一欄往右跑，寬度也每個服務不同。"""
    controller, store, _ = setup
    switch(store, "rings")
    controller.widget.move(*pos)
    far = NOW + timedelta(days=10)
    usage = Usage(Window(True, 42, far, "5h"), Window(True, 95, far, "7d"), NOW)
    states = {"claude": ProviderState("claude", usage, None, False, "desktop")}
    vm = build_widget_vm(CATALOG, states, NOW)
    controller.widget.set_vm(vm)
    controller.widget.move(*pos)
    cards = []
    for column in vm.columns:
        controller._on_hover(column, QPoint(*pos), beside)
        cards.append(controller.card.geometry())
        controller._on_hover(None, QPoint())
    assert len({c.height() for c in cards}) > 1  # 內容不一樣高
    assert len({(c.x(), c.width()) for c in cards}) == 1
    if beside:
        near = [c.center().y() for c in cards]
        if pos[1] in (8, 990):
            return  # 貼著螢幕上下緣，高的卡片只能往裡面移
    elif cards[0].y() > controller.widget.y():
        near = [c.y() for c in cards]
    else:
        near = [c.bottom() for c in cards]
    assert max(near) - min(near) <= 1


def test_card_is_above_the_service_on_bars(setup) -> None:
    """長條很寬，卡片要在滑鼠停的那個服務正上方；每張一樣寬，碰到螢幕邊緣往裡面移。"""
    controller, _, _ = setup
    far = NOW + timedelta(days=10)
    usage = Usage(Window(True, 42, far, "5h"), Window(True, 95, far, "7d"), NOW)
    states = {"claude": ProviderState("claude", usage, None, False, "desktop")}
    vm = build_widget_vm(CATALOG, states, NOW)
    widget = controller.widget
    widget.set_vm(vm)
    area = controller.widget.screen().availableGeometry()

    def cards(x: int) -> tuple[list[QRect], list[int]]:
        widget.move(x, area.bottom() - 80)
        found, middles = [], []
        for i, column in enumerate(vm.columns):
            middle = widget.mapToGlobal(widget._layout.columns[i].center())
            controller._on_hover(column, middle)
            found.append(controller.card.card_rect)
            middles.append(middle.x())
            controller._on_hover(None, QPoint())
        return found, middles

    found, middles = cards(area.center().x() - widget.width() // 2)
    assert len({c.width() for c in found}) == 1
    assert middles[-1] - middles[0] > 100
    for card, middle in zip(found, middles, strict=True):
        assert abs(card.center().x() - middle) <= 1
        assert card.bottom() < widget.y()
    found, _ = cards(area.left() + 8)
    assert found[0].left() == area.left()


@pytest.mark.parametrize("x", [8, 300, 671])
@pytest.mark.parametrize("y", [8, 300, 752])
def test_direction_set_by_hand_stays_in_place(setup, x: int, y: int) -> None:
    """選單和「外觀」頁：任何位置都能改，改回來要在原位。"""
    controller, store, _ = setup
    switch(store, "rings")
    widget = controller.widget
    screen = widget.screen().availableGeometry()
    drag = Drag(widget)
    drag.to(x, y)
    drag.drop()
    home = widget.geometry()
    for _ in range(2):
        controller.set_upright(True)
        assert upright(widget)
        assert screen.contains(widget.geometry())
        controller.set_upright(False)
        assert widget.geometry() == home
    assert store.current.widget.pos == (home.x() - screen.x(), home.y() - screen.y())


def test_direction_set_by_hand_at_the_default_position(setup) -> None:
    controller, store, _ = setup
    switch(store, "rings")
    controller.set_upright(True)
    corner = controller.widget.geometry().bottomRight()
    screen = controller.widget.screen().availableGeometry().bottomRight()
    assert upright(controller.widget)
    assert screen - corner == QPoint(theme.SNAP_MARGIN, theme.SNAP_MARGIN)
