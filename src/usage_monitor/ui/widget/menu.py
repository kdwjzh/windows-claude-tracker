"""小工具與系統匣的右鍵選單（設計稿畫板 3-B、4）。

選單項目的狀態（打勾）在每次打開前從 MenuHost 重新讀取；文字依 host.lang，
切換語言時 controller 會重建選單。
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Protocol

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QAction, QActionGroup, QColor, QFontMetricsF, QPainter, QPaintEvent
from PySide6.QtWidgets import QMenu

from usage_monitor.core.i18n import Lang, t
from usage_monitor.ui import theme
from usage_monitor.ui.viewmodel import ProviderInfo


class MenuHost(Protocol):
    @property
    def lang(self) -> Lang: ...
    @property
    def locked(self) -> bool: ...
    @property
    def layout(self) -> str: ...
    @property
    def opacity(self) -> float: ...
    @property
    def glass(self) -> bool: ...
    @property
    def widget_visible(self) -> bool: ...
    @property
    def autostart_enabled(self) -> bool: ...
    @property
    def hotkey(self) -> str: ...
    @property
    def catalog(self) -> Sequence[ProviderInfo]: ...
    @property
    def update_menu_label(self) -> str | None:
        """有新版本時系統匣選單最上面那一行；沒有則 None。"""
        ...

    def refresh(self) -> None: ...
    def open_about(self) -> None: ...
    def set_locked(self, locked: bool) -> None: ...
    def set_layout(self, layout: str) -> None: ...
    @property
    def upright(self) -> bool: ...
    def set_upright(self, upright: bool) -> None: ...
    def set_opacity(self, opacity: float) -> None: ...
    def reset_position(self) -> None: ...
    def set_widget_visible(self, visible: bool) -> None: ...
    def set_autostart(self, enabled: bool) -> None: ...
    def provider_enabled(self, provider_id: str) -> bool: ...
    def set_provider_enabled(self, provider_id: str, enabled: bool) -> None: ...
    def open_settings(self) -> None: ...
    def check_updates_from_menu(self) -> None: ...
    def open_log(self) -> None: ...
    def quit(self) -> None: ...


class HintMenu(QMenu):
    """某一項的右邊多一個有框的小字（「雙擊」）。選單樣式自己不會畫框。"""

    MARGIN = 13
    """離右邊多遠：和快捷鍵文字、子選單箭頭的右邊對齊。"""
    PAD = 6

    def __init__(self) -> None:
        super().__init__()
        self.hint: tuple[QAction, str] | None = None

    def hint_rect(self) -> QRectF:
        if self.hint is None:
            return QRectF()
        action, text = self.hint
        row, metrics = QRectF(self.actionGeometry(action)), QFontMetricsF(self.font())
        width, height = metrics.horizontalAdvance(text) + self.PAD * 2, metrics.height() + 1
        right = self.width() - self.MARGIN
        return QRectF(right - width, row.center().y() - height / 2, width, height)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 - Qt 的命名
        super().paintEvent(event)
        if self.hint is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect, color = self.hint_rect(), self.palette().text().color()
        p.setFont(self.font())
        p.setPen(color)
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.hint[1])
        p.setPen(QColor(color.red(), color.green(), color.blue(), 130))
        p.drawRoundedRect(rect.toAlignedRect().toRectF().adjusted(0.5, 0.5, -0.5, -0.5), 4, 4)
        p.end()


def _action(
    menu: QMenu,
    text: str,
    slot: Callable[[], None],
) -> QAction:
    action = menu.addAction(text)
    action.triggered.connect(slot)
    return action


def _check(menu: QMenu, text: str, slot: Callable[[bool], None]) -> QAction:
    action = menu.addAction(text)
    action.setCheckable(True)
    action.triggered.connect(slot)
    return action


def _providers_menu(menu: QMenu, host: MenuHost) -> Callable[[], None]:
    """「AI 監控對象 ›」子選單：每個服務一個可勾選項目；回傳打開選單前更新勾選狀態的函式。"""
    sub = menu.addMenu(t(host.lang, "menu_providers"))
    items: list[tuple[str, QAction]] = []
    for pid, name in host.catalog:
        a = sub.addAction(name)
        a.setCheckable(True)
        a.triggered.connect(lambda checked, p=pid: host.set_provider_enabled(p, checked))
        items.append((pid, a))

    def refresh() -> None:
        for pid, a in items:
            a.setChecked(host.provider_enabled(pid))

    return refresh


def _add_dashboard(menu: QMenu, host: MenuHost) -> None:
    """「開啟儀表板」放最上面：夾在中間時不容易看到。預設項目 Windows 會畫成粗體。"""
    menu.setDefaultAction(_action(menu, t(host.lang, "menu_settings"), host.open_settings))
    menu.addSeparator()


def build_widget_menu(host: MenuHost) -> QMenu:
    lang = host.lang
    menu = HintMenu()
    _add_dashboard(menu, host)
    refresh = _action(menu, t(lang, "menu_refresh"), host.refresh)
    menu.hint = (refresh, t(lang, "menu_double_click"))
    menu.addSeparator()
    lock = _check(menu, t(lang, "menu_lock"), host.set_locked)

    layout_menu = menu.addMenu(t(lang, "layout"))
    layout_group = QActionGroup(layout_menu)
    layout_actions: list[tuple[str, QAction]] = []
    for layout, key in theme.LAYOUT_CHOICES:
        a = layout_menu.addAction(t(lang, key))
        a.setCheckable(True)
        layout_group.addAction(a)
        a.triggered.connect(lambda _=False, v=layout: host.set_layout(v))
        layout_actions.append((layout, a))

    direction_menu = menu.addMenu(t(lang, "direction"))
    direction_group = QActionGroup(direction_menu)
    direction_actions: list[tuple[bool, QAction]] = []
    for upright, key in theme.DIRECTION_CHOICES:
        a = direction_menu.addAction(t(lang, key))
        a.setCheckable(True)
        direction_group.addAction(a)
        a.triggered.connect(lambda _=False, v=upright: host.set_upright(v))
        direction_actions.append((upright, a))

    opacity_menu = menu.addMenu(t(lang, "menu_opacity"))
    group = QActionGroup(opacity_menu)
    opacity_actions: list[tuple[float, QAction]] = []
    for value in theme.OPACITY_CHOICES:
        a = opacity_menu.addAction(f"{round(value * 100)}%")
        a.setCheckable(True)
        group.addAction(a)
        a.triggered.connect(lambda _=False, v=value: host.set_opacity(v))
        opacity_actions.append((value, a))

    menu.addSeparator()
    hide = _action(menu, t(lang, "menu_hide"), lambda: host.set_widget_visible(False))
    refresh_providers = _providers_menu(menu, host)
    _action(menu, t(lang, "menu_check_updates"), host.check_updates_from_menu)
    _action(menu, t(lang, "menu_open_log"), host.open_log)
    menu.addSeparator()
    _action(menu, t(lang, "menu_quit"), host.quit)

    def refresh_state() -> None:
        lock.setChecked(host.locked)
        refresh_providers()
        hide.setText(f"{t(lang, 'menu_hide')}\t{host.hotkey}")
        opacity_menu.menuAction().setVisible(not host.glass)  # 玻璃有自己的深淺，不透明度用不到
        for layout, a in layout_actions:
            a.setChecked(layout == host.layout)
        direction_menu.menuAction().setVisible(host.layout == "rings")  # 長條沒有直向
        for upright, a in direction_actions:
            a.setChecked(upright == host.upright)
        for value, a in opacity_actions:
            a.setChecked(abs(value - host.opacity) < 0.01)

    menu.aboutToShow.connect(refresh_state)
    refresh_state()
    return menu


def build_tray_menu(host: MenuHost) -> QMenu:
    lang = host.lang
    menu = QMenu()
    update = _action(menu, "", host.open_about)  # 開「關於」頁，在那裡更新（ADR 0007）
    update_separator = menu.addSeparator()
    _add_dashboard(menu, host)
    visible = _check(menu, t(lang, "menu_show"), host.set_widget_visible)
    _action(menu, t(lang, "menu_refresh"), host.refresh)
    menu.addSeparator()
    lock = _check(menu, t(lang, "menu_lock"), host.set_locked)
    _action(menu, t(lang, "menu_reset_position"), host.reset_position)
    menu.addSeparator()
    autostart = _check(menu, t(lang, "menu_autostart"), host.set_autostart)
    refresh_providers = _providers_menu(menu, host)
    _action(menu, t(lang, "menu_check_updates"), host.check_updates_from_menu)
    _action(menu, t(lang, "menu_open_log"), host.open_log)
    menu.addSeparator()
    _action(menu, t(lang, "menu_quit"), host.quit)

    def refresh_state() -> None:
        label = host.update_menu_label
        update.setText(label or "")
        update.setVisible(label is not None)
        update_separator.setVisible(label is not None)
        visible.setChecked(host.widget_visible)
        lock.setChecked(host.locked)
        autostart.setChecked(host.autostart_enabled)
        refresh_providers()

    menu.aboutToShow.connect(refresh_state)
    refresh_state()
    return menu
