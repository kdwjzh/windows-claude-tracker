"""玻璃背景接到小工具上的行為；抓畫面與 OpenGL 用假的代替（真的在 tests/windows_only）。"""

from __future__ import annotations

import threading
import time
from datetime import UTC, datetime

import pytest

pytest.importorskip("pytestqt")
pytest.importorskip("PySide6.QtGui", exc_type=ImportError)

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, Qt, Signal
from PySide6.QtGui import QColor, QEnterEvent, QImage, QPainter
from PySide6.QtWidgets import QApplication

from usage_monitor.core.models import ProviderState, Usage, Window
from usage_monitor.platform.backdrop import Frame
from usage_monitor.ui import theme
from usage_monitor.ui.hovercard import HoverCard
from usage_monitor.ui.viewmodel import build_widget_vm
from usage_monitor.ui.widget import glass as glass_module
from usage_monitor.ui.widget import painter
from usage_monitor.ui.widget import widget as widget_module
from usage_monitor.ui.widget.liquid import Growth
from usage_monitor.ui.widget.widget import UsageWidget

pytestmark = pytest.mark.qt

NOW = datetime(2026, 12, 25, tzinfo=UTC)


class FakeBackdrop(QObject):
    ready = Signal(object, QImage, float, float)
    failed = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.calls: list[str] = []
        self.growths: dict[int, object] = {}

    def start(
        self,
        hwnd: int,
        *,
        retry: bool = True,
        radius: float | None = None,
        growth: object = None,
        skip: tuple[int, ...] = (),
        adapt: bool = False,
    ) -> None:
        self.calls.append("start")
        self.radius = radius
        self.growths[hwnd] = growth

    def pause(self, hwnd: int) -> None:
        self.calls.append("pause")

    def stop(self, wait: float = 0) -> None:
        self.calls.append("stop")

    def wake(self) -> None:
        self.calls.append("wake")


@pytest.fixture
def widget(qtbot, monkeypatch: pytest.MonkeyPatch) -> UsageWidget:
    monkeypatch.setattr(widget_module, "GlassBackdrop", FakeBackdrop)
    monkeypatch.setattr(glass_module.blur, "enable", lambda hwnd: False)
    w = UsageWidget(build_widget_vm([("claude", "Claude")], {}, NOW), theme.DARK, 1.0)
    qtbot.addWidget(w)
    return w


def glass_image(w: UsageWidget) -> QImage:
    image = QImage(w.size(), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QColor("#ff00ff"))
    return image


def backdrop_of(w: UsageWidget) -> FakeBackdrop:
    found = w.findChild(FakeBackdrop)
    assert isinstance(found, FakeBackdrop)
    return found


def corner(w: UsageWidget) -> str:
    """右下角內側：沒有文字，只看得到背景。"""
    return w.grab().toImage().pixelColor(w.width() - 12, w.height() - 4).name()


def test_glass_is_off_by_default(widget: UsageWidget, qtbot) -> None:
    widget.show()
    qtbot.wait(glass_module.GLASS_START_MS + 50)
    assert widget.findChild(FakeBackdrop) is None


def test_glass_runs_only_while_visible(widget: UsageWidget, qtbot) -> None:
    widget.set_glass(True)
    backdrop = backdrop_of(widget)
    assert backdrop.calls == []  # 還沒顯示就抓，「略過自己」會沒效
    widget.show()
    qtbot.waitUntil(lambda: "start" in backdrop.calls)
    backdrop.calls.clear()
    widget.move(widget.x() + 5, widget.y())
    assert "wake" in backdrop.calls
    widget.hide()
    assert backdrop.calls[-1] == "pause"
    backdrop.calls.clear()
    widget.show()
    qtbot.waitUntil(lambda: "start" in backdrop.calls)


def test_glass_image_replaces_background_and_failure_restores_it(widget: UsageWidget) -> None:
    widget.show()
    plain = corner(widget)
    widget.set_glass(True)
    assert corner(widget) == plain  # 第一張圖來之前照舊
    backdrop = backdrop_of(widget)
    backdrop.ready.emit(widget.hwnd, glass_image(widget), 1.0, 0.0)
    assert corner(widget) == "#ff00ff"
    backdrop.failed.emit()
    assert corner(widget) == plain


def test_failed_glass_falls_back_to_blur_until_glass_works(
    widget: UsageWidget, monkeypatch: pytest.MonkeyPatch
) -> None:
    disabled: list[int] = []
    monkeypatch.setattr(glass_module.blur, "enable", lambda hwnd: True)
    monkeypatch.setattr(glass_module.blur, "disable", disabled.append)
    widget.show()
    plain = corner(widget)
    widget.set_glass(True)
    backdrop = backdrop_of(widget)
    backdrop.failed.emit()
    assert corner(widget) != plain
    assert disabled == []
    backdrop.ready.emit(widget.hwnd, glass_image(widget), 1.0, 0.0)  # 之後又能折射了
    assert corner(widget) == "#ff00ff"
    assert disabled == [widget.hwnd]

    backdrop.failed.emit()
    widget.set_glass(False)
    assert corner(widget) == plain
    assert len(disabled) == 2
    backdrop.failed.emit()  # 關掉之後才到的失敗不能再打開模糊
    assert corner(widget) == plain


def test_reshown_widget_keeps_last_glass_until_new_image(widget: UsageWidget) -> None:
    """2026-12-25 bug：按快捷鍵隱藏再顯示，新圖來之前露出深色底，看起來閃黑一下。"""
    widget.show()
    widget.set_glass(True)
    backdrop_of(widget).ready.emit(widget.hwnd, glass_image(widget), 1.0, 0.0)
    widget.hide()
    widget.show()
    assert corner(widget) == "#ff00ff"


def edge(w: UsageWidget) -> QColor:
    return w.grab().toImage().pixelColor(w.width() // 2, 1)


def test_glass_glows_on_hover_and_brighter_while_dragging(widget: UsageWidget, qtbot) -> None:
    widget.show()
    widget.set_glass(True)
    backdrop = backdrop_of(widget)
    black = glass_image(widget)
    black.fill(QColor("#000000"))
    backdrop.ready.emit(widget.hwnd, black, 1.0, 0.0)
    assert edge(widget).lightness() == 0

    p = QPointF(20, 20)
    QApplication.sendEvent(widget, QEnterEvent(p, p, p))
    qtbot.wait(theme.GLOW_FADE_MS + 60)
    hover = edge(widget)
    assert hover.lightness() > 60

    start = QPoint(20, 20)
    qtbot.mousePress(widget, Qt.MouseButton.LeftButton, pos=start)
    qtbot.mouseMove(widget, start + QPoint(10, 0))
    qtbot.wait(theme.GLOW_FADE_MS + 60)
    drag = edge(widget)
    assert drag.lightness() > hover.lightness()
    assert drag.red() == drag.green() == drag.blue()  # 玻璃不用藍框
    qtbot.mouseRelease(widget, Qt.MouseButton.LeftButton, pos=start)

    QApplication.sendEvent(widget, QEvent(QEvent.Type.Leave))
    qtbot.wait(theme.GLOW_FADE_MS + 60)
    assert edge(widget).lightness() == 0


@pytest.mark.parametrize("on_glass", [True, False])
@pytest.mark.parametrize(
    ("layout", "upright"), [("bars", False), ("rings", False), ("rings", True)]
)
def test_columns_flow_to_their_new_order(
    qtbot, monkeypatch, on_glass: bool, layout: str, upright: bool
) -> None:
    monkeypatch.setattr(widget_module, "GlassBackdrop", FakeBackdrop)
    first, second = ("claude", "Claude"), ("codex", "Codex")
    w = UsageWidget(build_widget_vm([first, second], {}, NOW), theme.DARK, 1.0, layout, upright)
    qtbot.addWidget(w)
    w.move(200, 200)
    w.set_glass(on_glass)
    w.show()
    if on_glass:
        backdrop_of(w).ready.emit(w.hwnd, glass_image(w), 1.0, 0.0)

    def order(*columns: tuple[str, str]) -> None:
        w.set_vm(build_widget_vm(list(columns), {}, NOW))

    def picture() -> QImage:
        return w.grab().toImage()

    order(second, first)
    assert (w._swap is not None) is on_glass  # pyright: ignore[reportPrivateUsage]
    if on_glass:
        moving = picture()
        qtbot.waitUntil(lambda: w._swap is None)  # pyright: ignore[reportPrivateUsage]
        assert picture() != moving
    settled = picture()
    order(second, first)  # 順序一樣：不動
    assert w._swap is None  # pyright: ignore[reportPrivateUsage]
    assert picture() == settled

    order(first, second)
    order(first)  # 流到一半關掉一個服務：直接就位
    assert w._swap is None  # pyright: ignore[reportPrivateUsage]
    order(first, second)
    assert w._swap is None  # pyright: ignore[reportPrivateUsage]
    order(second, first)
    w.hide()
    assert w._swap is None  # pyright: ignore[reportPrivateUsage]


@pytest.mark.parametrize("on_glass", [True, False])
def test_empty_segments_show_the_glass_inside_an_edge(on_glass: bool) -> None:
    """2026-12-25：填黑色的話，暗背景上看不見、亮背景上又很突兀。"""
    usage = Usage(Window(True, 50, None, "5h"), Window(True, 0, None, "7d"), NOW)
    vm = build_widget_vm(
        [("claude", "Claude")], {"claude": ProviderState("claude", usage, None, False, None)}, NOW
    )
    lay = painter.layout(vm)
    scale = 2  # 格子上緣在半個像素上，1 倍大小時細邊會分攤到兩列
    image = QImage(lay.width * scale, lay.height * scale, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QColor("#404040"))
    glass = image.copy() if on_glass else None
    palette = theme.GLASS if on_glass else theme.DARK
    image.setDevicePixelRatio(scale)
    p = QPainter(image)
    painter.paint(p, vm, palette, glass=glass)
    p.end()
    m = theme.METRICS
    top = int((m.pad_t + m.title_h + (m.row_h - m.seg_h) / 2) * scale)  # 第一列格子的上緣
    x0 = lay.columns[0].x() + painter.label_width(vm.columns[0], m) + m.seg_w // 2
    step = m.seg_w + m.seg_gap

    def segment(i: int) -> tuple[QColor, QColor]:
        x = (x0 + i * step) * scale
        return image.pixelColor(x, top), image.pixelColor(x, top + m.seg_h)

    lit_edge, _ = segment(2)
    edge, inside = segment(7)
    assert lit_edge.name() == palette.ok  # 亮的格子沒有白邊
    if on_glass:
        assert inside.name() == "#404040"
        assert edge.lightness() > inside.lightness() + 40
    else:
        assert edge.name() == inside.name() == palette.seg_empty


class FakeCapture:
    """跟真的放大鏡元件一樣：不能跨執行緒重疊、關掉一個其他的就壞，而且收拾要一點時間。"""

    lock = threading.Lock()
    alive = 0
    overlapped = False
    grabs = 0
    owner = 0
    closed_one = False
    used_after_close = False

    def __init__(self, hwnd: int) -> None:
        with self.lock:
            me = threading.get_ident()
            FakeCapture.overlapped |= FakeCapture.alive > 0 and FakeCapture.owner != me
            FakeCapture.owner = me
            FakeCapture.alive += 1

    def scale(self) -> float:
        return 1.0

    def window_rect(self) -> tuple[int, int, int, int]:
        return 0, 0, 10, 10

    def grab(self, x: int, y: int, width: int, height: int) -> Frame:
        FakeCapture.grabs += 1
        FakeCapture.used_after_close |= FakeCapture.closed_one
        return Frame(bytes(width * height * 4), width, height, width * 4)

    def pump(self) -> None: ...

    def close(self) -> None:
        time.sleep(0.15)
        with self.lock:
            FakeCapture.alive -= 1
            FakeCapture.closed_one = FakeCapture.alive > 0


class FakeRenderer:
    def __init__(self, surface: object) -> None: ...

    def render(
        self, frame: Frame, width: int, height: int, scale: float, *_shape: object
    ) -> QImage:
        image = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(QColor("#ff00ff"))
        return image

    def close(self) -> None: ...


def test_fast_hide_and_show_never_uses_two_captures(qtbot, monkeypatch) -> None:
    """2026-12-25 bug：快速隱藏再顯示，新舊執行緒同時用放大鏡元件，之後折射就一直失敗。"""
    monkeypatch.setattr(FakeCapture, "overlapped", False)
    monkeypatch.setattr(glass_module, "BackdropCapture", FakeCapture)
    monkeypatch.setattr(glass_module, "GlassRenderer", FakeRenderer)
    w = UsageWidget(build_widget_vm([("claude", "Claude")], {}, NOW), theme.DARK, 1.0)
    qtbot.addWidget(w)
    w.move(200, 200)  # 離開虛擬滑鼠的位置 (0, 0)，不然邊緣會亮光暈
    w.set_glass(True)
    for _ in range(4):
        w.show()
        qtbot.wait(glass_module.GLASS_START_MS + 40)
        w.hide()
    qtbot.wait(50)
    grabs = FakeCapture.grabs
    qtbot.wait(300)
    assert FakeCapture.grabs == grabs  # 隱藏時不抓畫面
    w.show()
    qtbot.waitUntil(lambda: FakeCapture.grabs > grabs)
    qtbot.waitUntil(lambda: corner(w) == "#ff00ff")
    w.set_glass(False)
    assert FakeCapture.alive == 0
    assert not FakeCapture.overlapped


def card_vm():
    usage = Usage(Window(True, 42, None, "5h"), Window(True, 95, None, "7d"), NOW)
    states = {"claude": ProviderState("claude", usage, None, False, "desktop")}
    return build_widget_vm([("claude", "Claude")], states, NOW).columns[0].hover


def show_card(card: HoverCard) -> None:
    card.show_for(card_vm(), QRect(300, 500, 300, 60), QRect(0, 0, 1920, 1040))


@pytest.fixture
def card(qtbot, widget: UsageWidget) -> HoverCard:
    widget.show()
    widget.set_glass(True)
    c = HoverCard(theme.DARK)
    qtbot.addWidget(c)
    c.set_glass(widget.backdrop)
    return c


def card_pixels(card: HoverCard) -> QImage:
    image = QImage(card.size(), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    card.render(image)
    return image


def card_corner(card: HoverCard) -> QColor:
    """上緣中間：沒有文字，只看得到背景。"""
    return card_pixels(card).pixelColor(card.width() // 2, 6)


def test_hover_card_waits_for_its_glass(widget: UsageWidget, card: HoverCard) -> None:
    backdrop = backdrop_of(widget)
    show_card(card)
    assert card_corner(card).alpha() == 0  # 不先閃一般的底
    backdrop.ready.emit(widget.hwnd, glass_image(widget), 1.0, 0.0)  # 小工具的圖不是給懸停卡的
    assert card_corner(card).alpha() == 0
    image = QImage(card.size(), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QColor("#ff00ff"))
    backdrop.ready.emit(int(card.winId()), image, 1.0, 0.0)
    assert card_corner(card).name() == "#ff00ff"
    card.hide()
    show_card(card)
    assert card_corner(card).alpha() == 0  # 上次的圖不能用在新的位置
    card.set_glass(None)
    assert card_corner(card).name() == theme.DARK.bg


def test_reshown_hover_card_never_shows_its_old_content(
    widget: UsageWidget, card: HoverCard
) -> None:
    """2026-12-25 bug：再顯示時 Windows 先秀出上次的卡片，變空白，再出現新的，看起來閃兩下。"""
    backdrop = backdrop_of(widget)
    show_card(card)
    assert card.windowOpacity() == 0
    backdrop.ready.emit(int(card.winId()), glass_image(widget), 1.0, 0.0)
    assert card.windowOpacity() == 1
    card.hide()
    assert card.windowOpacity() == 0  # 顯示之前就要是全透明
    show_card(card)
    assert card.windowOpacity() == 0
    backdrop.failed.emit()
    assert card.windowOpacity() == 1
    card.hide()
    card.set_glass(None)
    assert card.windowOpacity() == 1
    assert widget.windowOpacity() == 1


def test_hover_card_falls_back_when_glass_fails(widget: UsageWidget, card: HoverCard) -> None:
    show_card(card)
    backdrop_of(widget).failed.emit()
    assert card_corner(card).name() == theme.DARK.bg
    card.hide()
    show_card(card)
    assert card_corner(card).name() == theme.DARK.bg  # 之後不用再等


def test_hover_card_grows_out_of_the_widget(
    widget: UsageWidget, card: HoverCard, qtbot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """玻璃樣式的視窗比卡片大一圈（細頸要碰到小工具）；卡片本身的位置跟一般樣式一樣。"""
    backdrop = backdrop_of(widget)
    anchor, area = QRect(300, 500, 204, 40), QRect(0, 0, 1920, 1040)

    def show() -> None:
        card.show_for(card_vm(), anchor, area, source=QPoint(320, 520), radius=20)

    def text_pixels() -> int:
        image = card_pixels(card)
        return sum(
            image.pixelColor(x, y).name() != "#ff00ff"
            for x in range(20, 200)
            for y in range(20, 60)
        )

    show()
    rect = card.card_rect
    assert card.geometry() == rect.adjusted(-6, -6, 6, 6)
    assert card.geometry().bottom() + 1 == anchor.y()  # 剛好碰到、不蓋住小工具
    qtbot.waitUntil(lambda: int(card.winId()) in backdrop.growths)
    growth = backdrop.growths[int(card.winId())]
    assert isinstance(growth, Growth)
    assert growth.source[1] == card.height()
    assert growth.widget_radius == 20

    image = QImage(card.size(), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QColor("#ff00ff"))
    card._glass._on_ready(int(card.winId()), image, 0.3)
    assert text_pixels() == 0  # 還是水滴，先不寫字
    card._glass._on_ready(int(card.winId()), image, 1.0)
    assert text_pixels() > 0

    backdrop.failed.emit()  # 改用模糊：整個視窗都會被模糊，不能留邊
    assert card.geometry() == card.card_rect == rect
    card.hide()
    show()
    assert card.geometry() == rect
    card.hide()
    card.set_glass(None)
    show()
    assert card.geometry() == rect


def test_growing_stops_when_the_card_hides(qtbot, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(glass_module, "BackdropCapture", FakeCapture)
    monkeypatch.setattr(glass_module, "GlassRenderer", FakeRenderer)
    monkeypatch.setattr(FakeCapture, "overlapped", False)
    backdrop = glass_module.GlassBackdrop()
    seen: list[float] = []
    backdrop.ready.connect(lambda _hwnd, _image, progress, _light: seen.append(progress))
    growth = Growth((6, 6, 106, 56), (0, 62, 100, 100), 20, (50, 62))
    backdrop.start(1, growth=growth)
    qtbot.waitUntil(lambda: len(seen) > 3)
    backdrop.pause(1)
    qtbot.wait(50)
    count = len(seen)
    qtbot.wait(100)
    assert len(seen) == count
    assert seen[-1] < 1
    seen.clear()
    backdrop.start(1, growth=growth)
    qtbot.waitUntil(lambda: 1.0 in seen, timeout=2000)
    assert seen == sorted(seen)
    assert seen[0] < 0.2  # 從頭開始
    backdrop.stop(wait=1)
    assert FakeCapture.alive == 0


def test_shrinks_back_from_where_it_is(qtbot, monkeypatch: pytest.MonkeyPatch) -> None:
    """下拉清單關掉：倒著播回按鈕，播完就不再抓畫面；播到一半可以再打開。"""
    monkeypatch.setattr(glass_module, "BackdropCapture", FakeCapture)
    monkeypatch.setattr(glass_module, "GlassRenderer", FakeRenderer)
    backdrop = glass_module.GlassBackdrop()
    seen: list[float] = []
    backdrop.ready.connect(lambda _hwnd, _image, progress, _light: seen.append(progress))
    growth = Growth((6, 6, 106, 56), (0, 62, 100, 100), 20, (50, 62), ms=300)
    backdrop.start(1, growth=growth)
    qtbot.waitUntil(lambda: len(seen) > 5)
    backdrop.shrink(1, 100)
    qtbot.waitUntil(lambda: seen[-1] == 0)
    top = seen.index(max(seen))
    assert seen[top] < 1  # 還沒長好就關：從那裡縮回去，不會先跳到長好
    assert seen[top:] == sorted(seen[top:], reverse=True)
    count, grabs = len(seen), FakeCapture.grabs
    qtbot.wait(150)
    assert (len(seen), FakeCapture.grabs) == (count, grabs)

    seen.clear()
    backdrop.start(1, growth=growth)
    qtbot.waitUntil(lambda: 1.0 in seen)
    backdrop.shrink(1, 1000)
    qtbot.waitUntil(lambda: 0 < seen[-1] < 1)
    seen.clear()
    backdrop.start(1, growth=growth)
    qtbot.waitUntil(lambda: 1.0 in seen)
    assert 0 not in seen[-3:]
    backdrop.stop(wait=1)


def test_widget_and_hover_card_share_captures_until_glass_is_off(qtbot, monkeypatch) -> None:
    """放大鏡元件只要關掉一個，還在用的另一個就會失敗，所以要一起留到最後才關。"""
    for name in ("overlapped", "closed_one", "used_after_close"):
        monkeypatch.setattr(FakeCapture, name, False)
    monkeypatch.setattr(glass_module, "BackdropCapture", FakeCapture)
    monkeypatch.setattr(glass_module, "GlassRenderer", FakeRenderer)
    w = UsageWidget(build_widget_vm([("claude", "Claude")], {}, NOW), theme.DARK, 1.0)
    c = HoverCard(theme.DARK)
    qtbot.addWidget(w)
    qtbot.addWidget(c)
    w.move(200, 200)
    w.set_glass(True)
    c.set_glass(w.backdrop)
    w.show()
    for _ in range(3):
        show_card(c)
        qtbot.waitUntil(lambda: card_corner(c).name() == "#ff00ff")
        c.hide()
    assert FakeCapture.alive == 2
    grabs = FakeCapture.grabs
    qtbot.waitUntil(lambda: FakeCapture.grabs > grabs)  # 小工具還在更新
    c.set_glass(None)
    w.set_glass(False)
    assert FakeCapture.alive == 0
    assert not FakeCapture.overlapped
    assert not FakeCapture.used_after_close


def test_turning_glass_off_ignores_late_images(widget: UsageWidget) -> None:
    widget.show()
    plain = corner(widget)
    widget.set_glass(True)
    backdrop = backdrop_of(widget)
    backdrop.ready.emit(widget.hwnd, glass_image(widget), 1.0, 0.0)
    widget.set_glass(False)
    assert backdrop.calls[-1] == "stop"
    backdrop.ready.emit(widget.hwnd, glass_image(widget), 1.0, 0.0)
    assert corner(widget) == plain


def test_layout_switch_stays_invisible_until_the_new_glass(widget: UsageWidget, qtbot) -> None:
    """2026-12-25 bug：換版面時看得到切掉的舊畫面和被拉扁的玻璃。"""
    widget.show()
    widget.set_glass(True)
    backdrop = backdrop_of(widget)
    old = glass_image(widget)
    backdrop.ready.emit(widget.hwnd, old, 1.0, 0.0)

    with widget.switching():
        assert widget.windowOpacity() == 0
        widget.set_layout("rings")
    assert widget.windowOpacity() == 0
    backdrop.ready.emit(widget.hwnd, old, 1.0, 0.0)  # 換之前就在路上的舊圖，大小不對
    assert widget.windowOpacity() == 0
    backdrop.ready.emit(widget.hwnd, glass_image(widget), 1.0, 0.0)
    assert widget.windowOpacity() == 1

    with widget.switching():
        widget.set_layout("bars")
    qtbot.waitUntil(lambda: widget.windowOpacity() == 1)  # 一直等不到也要出現


def test_layout_switch_without_glass_shows_at_once(widget: UsageWidget) -> None:
    widget.show()
    with widget.switching():
        assert widget.windowOpacity() == 0
        widget.set_layout("rings")
    assert widget.windowOpacity() == 1


def back(*columns: str) -> Frame:
    """10×10 的畫面，由左到右平均分成幾塊顏色。"""
    image = QImage(10, 10, QImage.Format.Format_RGB32)
    for x in range(10):
        for y in range(10):
            image.setPixelColor(x, y, QColor(columns[x * len(columns) // 10]))
    return Frame(bytes(image.constBits()), 10, 10, image.bytesPerLine())


W, B = "#ffffff", "#101010"


@pytest.mark.parametrize(
    ("columns", "was", "expected"),
    [
        ((W,), False, True),
        ((B,), True, False),
        ((W, B), False, False),
        ((W, W, W, W, B), False, True),
        ((W, W, W, B, B), False, False),  # 六成亮：還不到換的程度，也不到換回來的程度
        ((W, W, W, B, B), True, True),
        ((W, B), True, False),
    ],
)
def test_bright_glass_needs_a_mostly_bright_background(
    columns: tuple[str, ...], was: bool, expected: bool
) -> None:
    assert glass_module.is_bright(back(*columns), 0, was) is expected


@pytest.mark.parametrize("adapt", [True, False])
def test_glass_fades_to_bright_and_back(qtbot, monkeypatch, adapt: bool) -> None:
    """亮背景上換成淺色玻璃；儀表板的清單不跟著換（adapt=False）。"""
    screen = {"color": W}

    class Capture(FakeCapture):
        def grab(self, x: int, y: int, width: int, height: int) -> Frame:
            image = QImage(width, height, QImage.Format.Format_RGB32)
            image.fill(QColor(screen["color"]))
            return Frame(bytes(image.constBits()), width, height, image.bytesPerLine())

    monkeypatch.setattr(glass_module, "BackdropCapture", Capture)
    monkeypatch.setattr(glass_module, "GlassRenderer", FakeRenderer)
    backdrop = glass_module.GlassBackdrop()
    seen: list[float] = []
    backdrop.ready.connect(lambda _hwnd, _image, _progress, light: seen.append(light))
    backdrop.start(1, adapt=adapt)
    try:
        qtbot.waitUntil(lambda: bool(seen))
        assert seen[0] == float(adapt)  # 剛出現時直接用對的，不淡入
        screen["color"] = B
        qtbot.waitUntil(lambda: len(seen) > 1 and seen[-1] == 0)
        if adapt:
            assert any(0 < light < 1 for light in seen)
            assert seen == sorted(seen, reverse=True)
    finally:
        backdrop.stop(wait=2)
        backdrop.deleteLater()


def test_text_turns_dark_on_bright_glass(widget: UsageWidget) -> None:
    widget.show()
    widget.set_glass(True)
    glass = widget._glass  # pyright: ignore[reportPrivateUsage]
    ready = backdrop_of(widget).ready
    for light, palette in ((0.0, theme.GLASS), (0.4, theme.GLASS), (1.0, theme.GLASS_BRIGHT)):
        ready.emit(widget.hwnd, glass_image(widget), 1.0, light)
        assert glass.palette is palette
    backdrop_of(widget).failed.emit()  # Windows 的模糊只有深色的
    assert glass.palette is theme.GLASS
