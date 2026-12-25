"""把小工具、系統匣、懸停卡、設定與排程接在一起（主執行緒）。

負責：依狀態重畫、顯示／隱藏（手動與全螢幕分開記錄）、拖曳貼齊與位置存取、
螢幕變更、主題、全域快捷鍵、定期重設 TOPMOST、認證錯誤通知。
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import (
    QAbstractNativeEventFilter,
    QLocale,
    QObject,
    QPoint,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QGuiApplication, QScreen
from PySide6.QtWidgets import QApplication

from usage_monitor.core import app_info
from usage_monitor.core.i18n import Lang, resolve_language, t
from usage_monitor.core.interfaces import Clock
from usage_monitor.core.models import ProviderState
from usage_monitor.platform import autostart, fullscreen, hotkey, launch, power, relaunch, topmost
from usage_monitor.services.history import History, Sample
from usage_monitor.services.self_update import InstallError, InstallStatus
from usage_monitor.services.settings.schema import Settings, WidgetSettings
from usage_monitor.services.settings.store import SettingsStore
from usage_monitor.services.state_store import StateStore
from usage_monitor.services.update_check import UpdateChecker, UpdateState
from usage_monitor.ui import theme
from usage_monitor.ui.bridge import Bridge
from usage_monitor.ui.diagnose_window import DiagnoseWindow, RunDiagnostics
from usage_monitor.ui.hovercard import HoverCard
from usage_monitor.ui.settings_dialog.dialog import SettingsDialog
from usage_monitor.ui.theme import DialogPalette, Palette
from usage_monitor.ui.tray.tray import Tray
from usage_monitor.ui.viewmodel import (
    AuthNotifier,
    ColumnVM,
    ProviderInfo,
    RecentUse,
    build_tray_vm,
    build_widget_vm,
    update_menu_text,
)
from usage_monitor.ui.widget import menu, placement
from usage_monitor.ui.widget.glass import GlassBackdrop
from usage_monitor.ui.widget.widget import UsageWidget

log = logging.getLogger(__name__)

HOTKEY_ID = 0x5531
ABOUT_PAGE = 4

DownloadUpdate = Callable[[UpdateState, Path, Callable[[int], None]], Path]
"""下載並核對新版 exe 到指定資料夾（第三個參數收下載百分比），回傳新檔路徑；
失敗丟 InstallError（bootstrap 注入）。"""
RELAUNCH_DELAY_MS = 100
"""先讓「正在啟動」畫出來，再啟動新版。"""
SWAP_DELAY_MS = 100
"""重建設定視窗時，新視窗隱形多久才換掉舊的。"""


class _NativeFilter(QAbstractNativeEventFilter):
    """快捷鍵（WM_HOTKEY）與睡眠喚醒（WM_POWERBROADCAST）。"""

    def __init__(self, on_hotkey: Callable[[], None], on_resume: Callable[[], None]) -> None:
        super().__init__()
        self._on_hotkey = on_hotkey
        self._on_resume = on_resume

    def nativeEventFilter(self, event_type, message):  # noqa: N802 - Qt 的介面
        if event_type != b"windows_generic_MSG":
            return False, 0
        if hotkey.is_hotkey_message(int(message), HOTKEY_ID):
            QTimer.singleShot(0, self._on_hotkey)
            return True, 0
        if power.is_resume_message(int(message)):
            QTimer.singleShot(0, self._on_resume)  # 不攔截：其他視窗也要收到
        return False, 0


def system_ui_languages() -> list[str]:
    """Windows 顯示語言（例如 ["zh-Hant-TW", "zh-TW", …]）；獨立成函式，測試可以固定它。"""
    return list(QLocale.system().uiLanguages())


def resolve_palette(choice: str, scheme: Qt.ColorScheme) -> Palette:
    if choice == "light":
        return theme.LIGHT
    if choice == "dark":
        return theme.DARK
    return theme.LIGHT if scheme == Qt.ColorScheme.Light else theme.DARK


def screen_infos() -> list[placement.ScreenInfo]:
    primary = QGuiApplication.primaryScreen()
    result: list[placement.ScreenInfo] = []
    for s in QGuiApplication.screens():
        g = s.availableGeometry()
        result.append(
            placement.ScreenInfo(
                s.name(), placement.Rect(g.x(), g.y(), g.width(), g.height()), s is primary
            )
        )
    return result


class Controller(QObject):
    install_progress = Signal(int)
    """「立即更新」下載百分比（數字有變才送；queued 送回主執行緒）。"""
    install_finished = Signal(object)
    """「立即更新」背景下載結束：新 exe 的 Path，失敗是 None（queued 送回主執行緒）。"""

    def __init__(
        self,
        app: QApplication,
        settings_store: SettingsStore,
        states: StateStore,
        catalog: Sequence[ProviderInfo],
        clock: Clock,
        *,
        refresh: Callable[[], None],
        log_file: Path,
        on_quit: Callable[[], None],
        settings_file: Path | None = None,
        updates: UpdateChecker | None = None,
        history: History | None = None,
        diagnose: RunDiagnostics | None = None,
        download_update: DownloadUpdate | None = None,
        updated_to: str | None = None,
    ) -> None:
        """`catalog`：所有可用的服務；實際顯示哪些依設定的 providers 決定。"""
        super().__init__()
        self._app = app
        self._store = settings_store
        self._settings: Settings = settings_store.current
        self._states = states
        self._catalog = list(catalog)
        self._providers = self._enabled_providers(self._settings)
        self._settings_file = settings_file or settings_store.path
        self._dialog: SettingsDialog | None = None
        self._updates = updates
        self._history = history
        self._recent = RecentUse()
        self._diagnose = diagnose
        """bootstrap 注入的「執行診斷並回傳文字」（ui 不能直接 import diagnose）。"""
        self._diagnose_window: DiagnoseWindow | None = None
        self._download_update = download_update
        self._install_status = InstallStatus.IDLE
        self._install_percent: int | None = None
        self._updated_to = updated_to
        """「立即更新」啟動的新版：自己的版本號，啟動後通知一次「已更新到 vX」。"""
        self._on_notification_click: Callable[[], None] = self.run_diagnose
        """點通知要做什麼：認證錯誤 → 執行診斷；新版本 → 開「關於」頁。"""
        self._clock = clock
        self._refresh = refresh
        self._log_file = log_file
        self._on_quit = on_quit
        self._home: placement.Rect | None = None
        """使用者最後擺放小工具的範圍；換版面都從這裡算，換回來才會在原位。"""
        self._fs_active = False
        self._fs_suppressed = False
        """使用者在全螢幕時手動叫出小工具：這次全螢幕結束前不再自動隱藏。"""
        self._hotkey_registered = False
        self._notifier = AuthNotifier()
        self._lang = self._resolve_lang(self._settings)

        palette = self._palette()
        self.widget = UsageWidget(
            self._widget_vm(),
            palette,
            self.opacity,
            self._settings.widget.layout,
            self._settings.widget.upright,
        )
        self.card = HoverCard(palette)
        self._set_glass(self._settings.widget.glass)
        self.card.set_lang(self._lang)
        self.widget_menu = menu.build_widget_menu(self)
        self.tray = Tray(self._tray_vm(), menu.build_tray_menu(self))

        self._bridge = Bridge(states, settings_store, updates)
        self._bridge.update_changed.connect(self._on_update)
        self.install_progress.connect(self._on_install_progress)
        self.install_finished.connect(self._on_install_finished)
        self._bridge.state_changed.connect(self._on_state)
        self._bridge.settings_changed.connect(self._on_settings)

        self.widget.refresh_requested.connect(self.refresh)
        self.widget.menu_requested.connect(self._show_widget_menu)
        self.widget.drag_finished.connect(self._on_drag_finished)
        self.widget.spin_finished.connect(self._refresh_dialog_services)
        self.widget.hover_column.connect(self._on_hover)
        self.tray.toggle_requested.connect(self.toggle_widget)
        self.tray.notification_clicked.connect(lambda: self._on_notification_click())

        hints = QGuiApplication.styleHints()
        hints.colorSchemeChanged.connect(lambda _scheme: self._apply_palette())

        self._repaint = QTimer(self)
        self._repaint.setInterval(theme.REPAINT_MS)
        self._repaint.timeout.connect(self._render)
        self._housekeeping = QTimer(self)
        self._housekeeping.setInterval(theme.HOUSEKEEPING_MS)
        self._housekeeping.timeout.connect(self._on_housekeeping)

        self._hotkey_filter = _NativeFilter(self.toggle_widget, self._on_resume)
        app.installNativeEventFilter(self._hotkey_filter)

        app.screenAdded.connect(self._on_screens_changed)
        app.screenRemoved.connect(self._on_screens_changed)
        app.primaryScreenChanged.connect(self._on_screens_changed)
        for screen in app.screens():
            self._watch_screen(screen)

    # ---------------------------------------------------------------- 啟動／結束

    def start(self) -> None:
        self.tray.show()
        self._place()
        self._register_hotkey()
        self._apply_visibility()
        self._repaint.start()
        self._housekeeping.start()
        if self._updated_to is not None:
            self._on_notification_click = self.open_about
            self.tray.notify(
                t(self._lang, "notify_updated_title", version=self._updated_to),
                t(self._lang, "notify_updated_body"),
            )

    def shutdown(self) -> None:
        self._repaint.stop()
        self._housekeeping.stop()
        if self._hotkey_registered:
            hotkey.unregister(self.widget.hwnd, HOTKEY_ID)
        self._bridge.close()
        if self._dialog is not None:
            self._dialog.hide()
        if self._diagnose_window is not None:
            self._diagnose_window.hide()
        self.card.hide()
        self.tray.hide()
        self.widget.hide()
        self._set_glass(False)

    # ---------------------------------------------------------------- MenuHost

    @property
    def locked(self) -> bool:
        return self._settings.widget.locked

    @property
    def layout(self) -> str:
        return self._settings.widget.layout

    @property
    def opacity(self) -> float:
        return self._settings.widget.opacity

    @property
    def glass(self) -> bool:
        return self._settings.widget.glass

    @property
    def widget_visible(self) -> bool:
        return self._settings.widget.visible

    @property
    def autostart_enabled(self) -> bool:
        return autostart.is_enabled()

    @property
    def hotkey(self) -> str:
        return self._settings.widget.hotkey

    def refresh(self) -> None:
        self._refresh()

    def _on_resume(self) -> None:
        """睡眠喚醒：先重畫（已過重置時間的週期馬上清空），再立即更新。"""
        log.info("從睡眠喚醒，立即更新")
        self._render()
        self._refresh()

    def set_locked(self, locked: bool) -> None:
        self._update_widget_settings(locked=locked)

    def set_layout(self, layout: str) -> None:
        self._update_widget_settings(layout=layout)

    @property
    def upright(self) -> bool:
        return self._settings.widget.upright

    def set_upright(self, upright: bool) -> None:
        self._update_widget_settings(upright=upright)

    def set_opacity(self, opacity: float) -> None:
        self._update_widget_settings(opacity=opacity)

    def reset_position(self) -> None:
        self._update_widget_settings(screen=None, pos=None, upright=False)
        self._place()

    def set_widget_visible(self, visible: bool) -> None:
        if visible and self._fs_active:
            self._fs_suppressed = True
        self._update_widget_settings(visible=visible)

    def toggle_widget(self) -> None:
        self.set_widget_visible(not self.widget.isVisible())

    def set_autostart(self, enabled: bool) -> None:
        try:
            autostart.set_enabled(enabled)
        except OSError as e:
            log.warning("無法變更開機啟動：%s", e)
        if self._dialog is not None:
            self._dialog.refresh()

    def provider_enabled(self, provider_id: str) -> bool:
        return provider_id in self._settings.providers

    def set_provider_enabled(self, provider_id: str, enabled: bool) -> None:
        """開關一個 AI 監控對象（右鍵選單與設定視窗共用）。

        打開的接在最後面，關掉的拿掉、其他順序不變：providers 也是小工具與用量頁的順序（ADR 0011）。
        """

        def change(s: Settings) -> Settings:
            if (provider_id in s.providers) == enabled:
                return s
            rest = tuple(pid for pid in s.providers if pid != provider_id)
            return replace(s, providers=(*rest, provider_id) if enabled else rest)

        self.update_settings(change)

    def open_settings(self) -> None:
        if self._dialog is None:
            self._dialog = SettingsDialog(self)
        self._dialog.show_and_raise()

    def open_about(self) -> None:
        """系統匣「有新版本」與新版通知：開儀表板的「關於」頁（在那裡按「立即更新」）。"""
        self.open_settings()
        if self._dialog is not None:
            self._dialog.nav.setCurrentRow(ABOUT_PAGE)

    def check_updates_from_menu(self) -> None:
        """右鍵與系統匣的「檢查版本更新」：開「關於」頁並立即檢查，結果與更新按鈕都在那裡。"""
        self.open_about()
        self.check_updates_now()

    def open_log(self) -> None:
        launch.open_path(self._log_file)

    # ---------------------------------------------------------------- SettingsHost

    @property
    def settings(self) -> Settings:
        return self._settings

    @property
    def catalog(self) -> Sequence[ProviderInfo]:
        return self._catalog

    @property
    def hotkey_registered(self) -> bool:
        return self._hotkey_registered

    @property
    def settings_file(self) -> Path:
        return self._settings_file

    @property
    def log_file(self) -> Path:
        return self._log_file

    def update_settings(self, change: Callable[[Settings], Settings]) -> None:
        try:
            self._store.update(change)
        except OSError as e:
            log.warning("設定寫不進去（%s），只在這次執行中生效", type(e).__name__)
            self._on_settings(change(self._settings))

    def provider_state(self, provider_id: str) -> ProviderState | None:
        return self._states.get(provider_id)

    def now(self) -> datetime:
        return self._clock.now()

    @property
    def lang(self) -> Lang:
        return self._lang

    @property
    def backdrop(self) -> GlassBackdrop | None:
        """玻璃樣式的下拉清單也用小工具的這一個。"""
        return self.widget.backdrop

    def dialog_palette(self) -> DialogPalette:
        return theme.DIALOG_LIGHT if self._palette() is theme.LIGHT else theme.DIALOG_DARK

    def open_log_folder(self) -> None:
        launch.open_path(self._log_file.parent)

    def run_diagnose(self) -> None:
        """開診斷結果視窗並在背景執行（儀表板「進階」與登入錯誤通知共用）。"""
        if self._diagnose is None:
            log.warning("沒有注入診斷函式，無法執行診斷")
            return
        if self._diagnose_window is None:
            self._diagnose_window = DiagnoseWindow(
                self._diagnose, self._lang, self.dialog_palette()
            )
        self._diagnose_window.show_and_run()

    def clear_history(self) -> None:
        if self._history is not None:
            self._history.clear()
        if self._dialog is not None:
            self._dialog.refresh_usage()

    def history_samples(self, provider_id: str, since: datetime) -> list[Sample]:
        return [] if self._history is None else self._history.samples(provider_id, since)

    # ---------------------------------------------------------------- 更新檢查

    @property
    def update_state(self) -> UpdateState | None:
        return self._updates.state if self._updates is not None else None

    @property
    def update_menu_label(self) -> str | None:
        return update_menu_text(self.update_state, self._lang)

    def check_updates_now(self) -> None:
        if self._updates is not None:
            self._updates.check_now()

    def open_release_page(self) -> None:
        state = self.update_state
        launch.open_url(state.url if state is not None else app_info.RELEASES_URL)

    @property
    def install_status(self) -> InstallStatus:
        return self._install_status

    @property
    def install_percent(self) -> int | None:
        return self._install_percent

    @property
    def can_install_update(self) -> bool:
        """「立即更新」可用：打包版、有注入下載函式、Release 有 exe 與 SHA256SUMS.txt。"""
        state = self.update_state
        return (
            self._download_update is not None
            and relaunch.frozen_exe() is not None
            and state is not None
            and state.should_alert
            and state.exe_url is not None
            and state.sums_url is not None
        )

    def install_update(self) -> None:
        """「立即更新」：背景下載並核對，完成後（主執行緒）啟動新版並結束自己。"""
        state, exe, download = self.update_state, relaunch.frozen_exe(), self._download_update
        busy = (InstallStatus.DOWNLOADING, InstallStatus.STARTING)
        if not self.can_install_update or self._install_status in busy:
            return
        assert state is not None and exe is not None and download is not None
        self._install_percent = None
        self._set_install_status(InstallStatus.DOWNLOADING)
        last: list[int] = []

        def report(percent: int) -> None:  # 背景執行緒
            if not last or last[-1] != percent:
                last.append(percent)
                self.install_progress.emit(percent)

        def work() -> None:
            try:
                new_exe: Path | None = download(state, exe.parent, report)
            except InstallError as e:
                log.warning("更新失敗：%s", e)
                new_exe = None
            except Exception:  # 更新出錯也不能讓程式當掉
                log.exception("更新發生未預期錯誤")
                new_exe = None
            self.install_finished.emit(new_exe)

        threading.Thread(target=work, name="self-update", daemon=True).start()

    def _on_install_progress(self, percent: int) -> None:
        self._install_percent = percent
        if self._dialog is not None:
            self._dialog.refresh_update()

    def _on_install_finished(self, new_exe: object) -> None:
        exe = relaunch.frozen_exe()
        if isinstance(new_exe, Path) and exe is not None:
            self._set_install_status(InstallStatus.STARTING)
            QTimer.singleShot(RELAUNCH_DELAY_MS, lambda: self._relaunch(new_exe, exe))
            return
        self._set_install_status(InstallStatus.FAILED)

    def _relaunch(self, new_exe: Path, exe: Path) -> None:
        try:
            relaunch.start_replacement(new_exe, exe)
        except OSError as e:
            log.warning("無法啟動新版：%s", type(e).__name__)
            self._set_install_status(InstallStatus.FAILED)
            return
        self.quit()

    def _set_install_status(self, status: InstallStatus) -> None:
        self._install_status = status
        if self._dialog is not None:
            self._dialog.refresh_update()

    def skip_update(self) -> None:
        if self._updates is not None:
            self._updates.skip_latest()

    def open_url(self, url: str) -> None:
        launch.open_url(url)

    def _on_update(self, _state: object) -> None:
        self._render()
        if self._dialog is not None:
            self._dialog.refresh_update()
        version = self._updates.claim_notification() if self._updates is not None else None
        if version is not None:
            self._on_notification_click = self.open_about
            self.tray.notify(
                t(self._lang, "notify_update_title", version=version),
                t(self._lang, "notify_update_body"),
            )

    def quit(self) -> None:
        self._on_quit()

    # ---------------------------------------------------------------- 設定

    def _update_widget_settings(self, **changes: object) -> None:
        def change(s: Settings) -> Settings:
            return replace(s, widget=replace(s.widget, **changes))  # type: ignore[arg-type]

        self.update_settings(change)

    @staticmethod
    def _resolve_lang(settings: Settings) -> Lang:
        return resolve_language(settings.language, system_ui_languages())

    def _apply_language(self, lang: Lang) -> None:
        """切換語言：重建選單與設定視窗（設定視窗開著就重新開在原本的頁面）。"""
        self._lang = lang
        self.card.set_lang(lang)
        self.widget_menu = menu.build_widget_menu(self)
        self.tray.set_menu(menu.build_tray_menu(self))
        if self._diagnose_window is not None:
            self._diagnose_window.set_lang(lang)
        self._rebuild_dialog()

    def _rebuild_dialog(self) -> None:
        """語言或樣式變了：設定視窗開著就在原地重開，留在同一頁、同樣的捲動位置。"""
        old = self._dialog
        if old is None:
            return
        new = self._dialog = SettingsDialog(self)
        new.nav.setCurrentRow(old.nav.currentRow())
        new.setGeometry(old.geometry())
        if not old.isVisible():
            old.deleteLater()
            return
        scrolled = old.scroll_position()

        def swap() -> None:
            new.scroll_to(scrolled)
            new.repaint()
            topmost.set_cloaked(int(new.winId()), False)
            new.raise_()
            new.activateWindow()
            old.hide()
            old.deleteLater()

        # 新視窗要 0.3 秒左右才畫好，直接顯示會閃一片空白：先隱形，畫好才換掉舊的。
        # 不等 SWAP_DELAY_MS 就現身，內容還沒送到螢幕，仍會閃一下（2026-12-25 連拍量到）
        topmost.set_cloaked(int(new.winId()), True)
        new.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        new.show()
        new.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, False)
        QTimer.singleShot(SWAP_DELAY_MS, new, swap)

    def _enabled_providers(self, settings: Settings) -> list[ProviderInfo]:
        """依設定的順序；設定裡有、但目前程式不認得的服務略過。"""
        names = dict(self._catalog)
        return [(pid, names[pid]) for pid in settings.providers if pid in names]

    def _on_settings(self, settings: Settings) -> None:
        previous, self._settings = self._settings, settings
        old: WidgetSettings = previous.widget
        new = settings.widget
        self._providers = self._enabled_providers(settings)
        if settings.providers != previous.providers:
            self._home = None  # 大小會變，之後從新的範圍算
        if new.opacity != old.opacity:
            self.widget.set_opacity(new.opacity)
        # 拖曳時小工具已經自己換好方向，只剩存檔
        reshaped = new.layout != old.layout or new.upright != self.widget.upright
        if reshaped:
            # 先整個換好並畫出來，再做其他事；不然會看到縮小的視窗裡還是舊畫面
            home = self._home or self._widget_rect()
            screen = placement.screen_for((home.x, home.y), (home.w, home.h), screen_infos())
            with self.widget.switching():
                self.widget.set_layout(new.layout, new.upright)
                if new.pos is None:
                    self._place()
                else:
                    self.widget.move(QPoint(*placement.relayout(home, self._size(), screen.work)))
                    self._home = home
        if new.glass != old.glass:
            self._set_glass(new.glass)
        if new.theme != old.theme:
            self._apply_palette()
        lang = self._resolve_lang(settings)
        if lang is not self._lang:
            self._apply_language(lang)
        elif new.glass != old.glass:
            self._rebuild_dialog()
        if new.hotkey != old.hotkey:
            self._register_hotkey()
        self._render()
        self._apply_visibility()
        if self._updates is not None:
            self._updates.settings_changed()
        if self._dialog is not None:
            # 重算用量頁很慢，只有換了監控對象才要算；換順序只重排卡片
            self._dialog.refresh(services=set(settings.providers) != set(previous.providers))
        if reshaped and new.pos is not None:
            self._save_position()  # 大小變了，存新位置

    # ---------------------------------------------------------------- 重畫

    def _widget_vm(self):
        return build_widget_vm(
            self._providers,
            self._states.all(),
            self._clock.now(),
            locked=self.locked,
            lang=self._lang,
        )

    def _tray_vm(self):
        return build_tray_vm(
            self._providers,
            self._states.all(),
            self._clock.now(),
            lang=self._lang,
            update_available=self.update_state is not None and self.update_state.should_alert,
            icon_provider=self._settings.tray_icon,
            used_at=self._recent.used_at,
        )

    def _render(self) -> None:
        self.widget.set_vm(self._widget_vm())
        self.tray.set_vm(self._tray_vm())

    def _on_state(self, state: ProviderState) -> None:
        self._recent.update(state)
        self._render()
        if state.error is None:
            self.widget.spin()
        for n in self._notifier.update(self._providers, self._states.all(), self._lang):
            self._on_notification_click = self.run_diagnose
            self.tray.notify(n.title, f"{n.body}\n{t(self._lang, 'notify_click')}")
        if not self.widget.spinning:  # 重算用量頁很慢，轉圈會停住：等轉完再更新
            self._refresh_dialog_services()

    def _refresh_dialog_services(self) -> None:
        if self._dialog is not None and self._dialog.isVisible():
            self._dialog.refresh_services()

    def _palette(self) -> Palette:
        return resolve_palette(
            self._settings.widget.theme, QGuiApplication.styleHints().colorScheme()
        )

    def _set_glass(self, enabled: bool) -> None:
        self.card.set_glass(None)  # 先放掉，小工具關玻璃時才不會有人還在用
        self.widget.set_glass(enabled)
        self.card.set_glass(self.widget.backdrop)

    def _apply_palette(self) -> None:
        palette = self._palette()
        self.widget.set_palette(palette)
        self.card.set_palette(palette)
        if self._dialog is not None:
            self._dialog.apply_palette(self.dialog_palette())
        if self._diagnose_window is not None:
            self._diagnose_window.apply_palette(self.dialog_palette())

    # ---------------------------------------------------------------- 顯示／隱藏

    def _apply_visibility(self) -> None:
        hidden_by_fs = (
            self._settings.widget.hide_on_fullscreen and self._fs_active and not self._fs_suppressed
        )
        visible = self._settings.widget.visible and not hidden_by_fs
        if visible and not self.widget.isVisible():
            self.widget.show()
        elif not visible and self.widget.isVisible():
            self.card.hide()
            self.widget.hide()

    def _on_housekeeping(self) -> None:
        fs = (
            fullscreen.is_foreground_fullscreen()
            if self._settings.widget.hide_on_fullscreen
            else False
        )
        if fs != self._fs_active:
            self._fs_active = fs
            if not fs:
                self._fs_suppressed = False
            self._apply_visibility()
        # 右鍵選單（小工具或系統匣）開著時不重設：否則小工具會被抬到選單上面、把選單蓋住
        if self.widget.isVisible() and QApplication.activePopupWidget() is None:
            topmost.reassert_topmost(self.widget.hwnd)

    def _register_hotkey(self) -> None:
        hwnd = self.widget.hwnd
        if self._hotkey_registered:
            hotkey.unregister(hwnd, HOTKEY_ID)
        self._hotkey_registered = hotkey.register(hwnd, HOTKEY_ID, self._settings.widget.hotkey)

    # ---------------------------------------------------------------- 選單、懸停

    def _show_widget_menu(self, pos: QPoint) -> None:
        self.card.hide()
        self.widget_menu.popup(pos)

    def _on_hover(self, column: ColumnVM | None, source: QPoint, beside: bool = False) -> None:
        if column is None:
            self.card.hide()
            return
        anchor = self.widget.geometry()
        screen = QGuiApplication.screenAt(anchor.center()) or QGuiApplication.primaryScreen()
        peers = [c.hover for c in self.widget.vm.columns]
        self.card.show_for(
            column.hover,
            anchor,
            screen.availableGeometry(),
            beside,
            peers,
            source,
            self.widget.radius,
            follow=self._settings.widget.layout == "bars",  # 長條很寬，圓環擠在一起
        )

    # ---------------------------------------------------------------- 位置

    def _size(self) -> placement.Size:
        return self.widget.width(), self.widget.height()

    def _place(self) -> None:
        w = self._settings.widget
        self._home = None
        x, y = placement.restore(w.screen, w.pos, self._size(), screen_infos())
        self.widget.move(QPoint(x, y))

    def _widget_rect(self) -> placement.Rect:
        return placement.Rect(self.widget.x(), self.widget.y(), *self._size())

    def _on_drag_finished(self) -> None:
        pos = (self.widget.x(), self.widget.y())
        screen = placement.screen_for(pos, self._size(), screen_infos())
        self.widget.move(QPoint(*placement.snap(pos, self._size(), screen.work)))
        self._home = self._widget_rect()
        self._save_position()

    def _save_position(self) -> None:
        pos = (self.widget.x(), self.widget.y())
        name, rel = placement.to_saved(pos, self._size(), screen_infos())
        self._update_widget_settings(screen=name, pos=rel, upright=self.widget.upright)

    def _watch_screen(self, screen: QScreen) -> None:
        screen.availableGeometryChanged.connect(lambda _g: self._on_screens_changed())

    def _on_screens_changed(self, screen: QScreen | None = None) -> None:
        if isinstance(screen, QScreen):
            self._watch_screen(screen)
        # 螢幕設定剛變動時幾何資訊可能還沒穩定，稍等再重新放置
        QTimer.singleShot(500, self._place)
