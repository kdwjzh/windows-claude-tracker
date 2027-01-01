"""ProviderState → 畫面要顯示的東西（純函式，不依賴 Qt）。

畫面程式碼只讀這裡產生的 VM，不對資料做任何假設；任何欄位缺漏都在這裡變成「—」。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo
from enum import Enum

from usage_monitor.core import i18n, timefmt
from usage_monitor.core.errors import ErrKind, ErrReason, PollError
from usage_monitor.core.i18n import Lang, t
from usage_monitor.core.levels import Level, level_of
from usage_monitor.core.models import ProviderState, Usage, WeeklyPart, Window
from usage_monitor.services.self_update import InstallStatus
from usage_monitor.services.update_check import UpdateState, UpdateStatus

SEGMENTS = 10
DEFAULT_LABELS = ("5h", "7d")
TOOLTIP_MAX = 127
EMPTY = "—"
UNREPORTED_TEXT = "0%"
SOON_SECONDS = 60
"""與 timefmt.countdown 相同：剩不到 60 秒就視為「即將重置」。"""


class RowStyle(Enum):
    NORMAL = "normal"
    STALE = "stale"
    """資料過期：進度條改暗色、文字變暗。"""
    ERROR = "error"
    """需要處理：進度條全灰、紅色「!」、文字「—」。"""
    EMPTY = "empty"
    """還沒有資料（讀取中）。"""


class NoteKind(Enum):
    ERROR = "error"
    MUTED = "muted"


@dataclass(frozen=True)
class RowVM:
    label: str
    filled: float
    """亮了幾格（0–10，可以有小數）：每 1% 是一格的 1/10，例如 42% → 4.2 格。"""
    level: Level | None
    text: str
    style: RowStyle


@dataclass(frozen=True)
class RingVM:
    """圓環版的一個圓環（ADR 0014）。"""

    letter: str
    text: str
    """圓環下面的百分比，跟外圈是同一個週期。"""
    filled: float
    level: Level | None
    inner_filled: float
    inner_level: Level | None
    """長週期；沒有另外的長週期時 None（不畫）。"""
    style: RowStyle


@dataclass(frozen=True)
class HoverLineVM:
    label: str
    """「5 小時」「7 天」"""
    percent: str
    level: Level | None
    detail: str


@dataclass(frozen=True)
class HoverVM:
    title: str
    source: str | None
    lines: tuple[HoverLineVM, ...]
    error: str | None
    updated: str | None
    hint: str = t(Lang.ZH_TW, "menu_refresh")
    """右下角的提示，和右鍵選單同樣的說法：加框的 hint_key（「雙擊」）＋「刷新用量」。"""
    hint_key: str = t(Lang.ZH_TW, "menu_double_click")
    parts: tuple[HoverLineVM, ...] = ()
    """每週額度用在哪裡。和 lines 分開：用量頁共用 lines，但不顯示這個。"""


@dataclass(frozen=True)
class ColumnVM:
    provider_id: str
    title: str
    note: str | None
    note_kind: NoteKind | None
    rows: tuple[RowVM, ...]
    ring: RingVM
    hover: HoverVM
    badge: str | None = None
    """欄名旁的方案標籤（「PRO」「MAX 5x」）；放不下時畫面會省略，不撐寬小工具。"""


@dataclass(frozen=True)
class WidgetVM:
    columns: tuple[ColumnVM, ...]
    locked: bool = False


class Dot(Enum):
    RED = "red"
    """需要處理：找不到登入、登入過期、被拒絕。"""
    GRAY = "gray"
    """資料過期：暫時連不上。"""


@dataclass(frozen=True)
class TrayBar:
    percent: float
    level: Level


@dataclass(frozen=True)
class TrayVM:
    bars: tuple[TrayBar | None, TrayBar | None]
    dot: Dot | None
    tooltip: str
    update_dot: bool = False
    """右下角藍點：有新版本（與紅點、灰點不同位置，可同時出現）。"""


@dataclass(frozen=True)
class Notification:
    provider_id: str
    title: str
    body: str


ProviderInfo = tuple[str, str]
"""(provider_id, display_name)"""


# ---------------------------------------------------------------- 文字


def segments_for(percent: float) -> float:
    """每 1% 是一格的 1/10：42% → 4.2 格、6% → 0.6 格、0% → 0 格。

    先四捨五入成整數百分比，進度條才會跟旁邊顯示的「42%」一致。
    """
    whole = min(SEGMENTS * 10, max(0, int(percent + 0.5)))
    return whole / 10


def percent_text(percent: float) -> str:
    return f"{int(percent + 0.5)}%"


def reset_passed(w: Window, now: datetime) -> bool:
    """重置時間已過、還沒拿到新資料（例如睡眠喚醒後）：舊百分比已經不對了。"""
    return w.available and w.resets_at is not None and w.resets_at <= now


def window_text(w: Window, now: datetime, tz: tzinfo | None = None, lang: Lang = Lang.ZH_TW) -> str:
    """「42% · 2時13分」「42% · 2h 13m」；已滿時「滿 · 20:15 重置」「Full · resets 20:15」，
    24 小時以上才重置時「滿 · 17天」「Full · 17d」（只寫時刻會被誤會成今天）。"""
    if not w.available:
        return EMPTY
    if reset_passed(w, now):
        return t(lang, "reset_updating")
    if w.percent >= 100:
        if w.resets_at is None:
            return t(lang, "full")
        if w.resets_at - now >= timedelta(days=1):
            return f"{t(lang, 'full')} · {timefmt.countdown(w.resets_at, now, lang)}"
        return t(lang, "full_resets", time=timefmt.clock(w.resets_at, tz))
    if w.resets_at is None:
        return percent_text(w.percent)
    return f"{percent_text(w.percent)} · {timefmt.countdown(w.resets_at, now, lang)}"


def long_label(label: str, lang: Lang = Lang.ZH_TW) -> str:
    """ "5h" → 「5 小時」「5-hour」、"7d" → 「7 天」「7-day」。"""
    if label.endswith("h") and label[:-1].isdigit():
        return t(lang, "period_hours", n=label[:-1])
    if label.endswith("d") and label[:-1].isdigit():
        return t(lang, "period_days", n=label[:-1])
    return label


def plan_badge(plan: str | None) -> str | None:
    """方案名稱 → 標籤文字：英文字大寫、其他照舊（"Max 5x" → "MAX 5x"）。"""
    if not plan:
        return None
    return " ".join(w.upper() if w.isalpha() else w for w in plan.split())


def source_text(source: str, lang: Lang = Lang.ZH_TW) -> str:
    """來源代碼 → 當前語言（「desktop」→「桌面版」）；不認得的代碼原樣顯示。"""
    key = f"source_{source}"
    return t(lang, key) if i18n.has(key) else source


def _reason(error: PollError) -> ErrReason | None:
    """舊程式或測試沒帶 reason 時，從 kind／status／訊息推回來。"""
    if error.reason is not None:
        return error.reason
    if error.kind is ErrKind.AUTH:
        if error.status in (401, 403):
            return ErrReason.REJECTED
        return ErrReason.EXPIRED if "過期" in error.message else ErrReason.NO_CREDENTIALS
    if error.kind is ErrKind.UNSUPPORTED:
        return ErrReason.UNSUPPORTED
    return None


def error_note(error: PollError, lang: Lang = Lang.ZH_TW) -> str:
    """欄名旁的短原因：未登入／已過期／被拒絕／不支援／連線失敗。"""
    key = {
        ErrReason.NO_CREDENTIALS: "note_not_signed_in",
        ErrReason.EXPIRED: "note_expired",
        ErrReason.REJECTED: "note_rejected",
        ErrReason.UNSUPPORTED: "note_unsupported",
        ErrReason.FREE_PLAN: "note_unsupported",
        ErrReason.NOT_RUNNING: "note_not_running",
    }.get(_reason(error), "note_offline")  # type: ignore[arg-type]
    return t(lang, key)


def error_detail(error: PollError, name: str, lang: Lang = Lang.ZH_TW) -> str:
    """完整的錯誤說明（懸停卡、設定視窗）。沒有 reason 時：中文顯示原訊息，英文顯示通用說明。"""
    reason = error.reason
    if reason is None:
        return error.message if lang is Lang.ZH_TW else t(lang, "error_unexpected")
    status = error.status if error.status is not None else "?"
    return t(lang, f"error_{reason.value}", name=name, status=status)


QUIET_REASONS = frozenset({ErrReason.FREE_PLAN, ErrReason.NOT_RUNNING})
"""沒有用量資料但不是錯誤：Claude Free 方案、Antigravity 沒開。照實說明，不紅、不通知。"""


def is_free_plan(state: ProviderState | None) -> bool:
    return (
        state is not None and state.error is not None and state.error.reason is ErrReason.FREE_PLAN
    )


def is_quiet(state: ProviderState | None) -> bool:
    return state is not None and state.error is not None and state.error.reason in QUIET_REASONS


def needs_action(state: ProviderState) -> bool:
    """需要使用者處理（紅色）：認證錯誤，或從來沒成功過的錯誤。QUIET_REASONS 不算。"""
    if state.error is None or is_quiet(state):
        return False
    return state.error.kind is ErrKind.AUTH or state.usage is None


# ---------------------------------------------------------------- 小工具


def _windows(usage: Usage | None) -> tuple[Window, Window]:
    if usage is None:
        return Window(label=DEFAULT_LABELS[0]), Window(label=DEFAULT_LABELS[1])
    return usage.session, usage.long


GROUPED_ROWS = frozenset({"antigravity"})
"""scoped 是配額分組的服務。Grok Build 的 scoped（Auto／API）也剛好兩個，但小工具要顯示總數。"""


def group_rows(state: ProviderState | None) -> tuple[Window, Window] | None:
    """沒有短週期、但剛好有兩個分組時（Antigravity 免費／Plus 方案），小工具一列畫一個分組。"""
    usage = state.usage if state else None
    if state is None or state.provider_id not in GROUPED_ROWS or usage is None:
        return None
    if usage.session.available or len(usage.scoped) != 2:
        return None
    return usage.scoped[0], usage.scoped[1]


def extra_scoped(state: ProviderState | None) -> tuple[Window, ...]:
    """懸停卡和提示文字在 5h／7d 之後另外列的分組／模型限制。

    已經是小工具兩列的分組不重複；沒有 5h、唯一的分組又跟 7d 一樣時
    （Antigravity Plus 2026-11-30 後只剩 Gemini），它就是 7d，也不重複。
    """
    usage = state.usage if state else None
    if usage is None or group_rows(state) is not None:
        return ()
    if not usage.session.available and len(usage.scoped) == 1:
        only = usage.scoped[0]
        if (only.percent, only.resets_at) == (usage.long.percent, usage.long.resets_at):
            return ()
    return usage.scoped


def _label(w: Window, index: int) -> str:
    return w.label or DEFAULT_LABELS[index]


def _row(
    w: Window, index: int, style: RowStyle, now: datetime, tz: tzinfo | None, lang: Lang
) -> RowVM:
    label = _label(w, index)
    if style is RowStyle.ERROR:
        return RowVM(label, 0, None, EMPTY, RowStyle.ERROR)
    if style is RowStyle.EMPTY:
        return RowVM(label, 0, None, EMPTY, RowStyle.EMPTY)
    if not w.available:
        # 服務沒有這個週期（例如 Codex 只有 30 天額度）：照樣畫空的計量條並顯示 0%
        return RowVM(label, 0, Level.OK, UNREPORTED_TEXT, style)
    if reset_passed(w, now):
        return RowVM(label, 0, Level.OK, window_text(w, now, tz, lang), style)
    return RowVM(
        label, segments_for(w.percent), level_of(w.percent), window_text(w, now, tz, lang), style
    )


RING_LETTERS = {"codex": "X"}
"""沒有標誌時圓環中間的字母：預設用名稱的第一個字，Codex 會跟 Claude 一樣所以另外指定。"""


def _ring(provider: ProviderInfo, usage: Usage | None, style: RowStyle, now: datetime) -> RingVM:
    """外圈是短週期，沒有短週期的服務用長週期（Antigravity 分組時是最高的那組）。"""
    pid, title = provider
    letter = RING_LETTERS.get(pid, title[:1])
    if usage is None or style in (RowStyle.ERROR, RowStyle.EMPTY):
        return RingVM(letter, EMPTY, 0, None, 0, None, style)

    def percent(w: Window) -> float:
        return w.percent if w.available and not reset_passed(w, now) else 0

    session, long = usage.session, usage.long
    main = percent(session if session.available else long)
    inner = percent(long) if session.available and long.available else None
    return RingVM(
        letter,
        percent_text(main),
        segments_for(main),
        level_of(main),
        segments_for(inner) if inner is not None else 0,
        level_of(inner) if inner is not None else None,
        style,
    )


def _part_label(part: WeeklyPart, lang: Lang) -> str:
    """標籤欄放不下全名：「Claude Duet」→「Duet」。沒見過的項目用 API 的名稱。"""
    if part.key in ("chat", "other"):
        return t(lang, f"part_{part.key}")
    return part.name.removeprefix("Claude ")


def _parts(usage: Usage, now: datetime, lang: Lang) -> tuple[HoverLineVM, ...]:
    """每週額度用在哪裡；顯示出來是 0% 的不列。重置時間已過就不列，那是上週的。"""
    if reset_passed(usage.long, now):
        return ()
    texts = [(part, percent_text(part.percent)) for part in usage.weekly_parts]
    detail = t(lang, "hover_part")
    return tuple(
        HoverLineVM(_part_label(part, lang), text, None, detail)
        for part, text in texts
        if text != percent_text(0)
    )


def _hover(
    title: str, state: ProviderState | None, now: datetime, tz: tzinfo | None, lang: Lang
) -> HoverVM:
    hint, hint_key = t(lang, "menu_refresh"), t(lang, "menu_double_click")
    if state is None:
        return HoverVM(title, None, (), None, None, hint, hint_key)
    if state.usage is not None and state.usage.plan:
        title = f"{title} · {state.usage.plan}"
    lines: list[HoverLineVM] = []
    if state.usage is not None:
        periods: list[tuple[str, Window]] = []
        if group_rows(state) is None:
            windows = enumerate(_windows(state.usage))
            periods = [(long_label(_label(w, i), lang), w) for i, w in windows]
            scoped = extra_scoped(state)
        else:
            scoped = state.usage.scoped  # 分組列取代 5h／7d
        periods += [(w.label or EMPTY, w) for w in scoped]
        for period, w in periods:
            if not w.available:
                detail = t(lang, "unreported_detail")
                lines.append(HoverLineVM(period, UNREPORTED_TEXT, None, detail))
                continue
            if reset_passed(w, now):
                detail = t(lang, "reset_updating")
                lines.append(HoverLineVM(period, percent_text(0), Level.OK, detail))
                continue
            if w.resets_at is None:
                detail = t(lang, "hover_reset_unknown")
            elif (w.resets_at - now).total_seconds() < SOON_SECONDS:
                # 不到 1 分鐘時倒數會是「即將重置」，不能再套進「（…後）」
                detail = t(lang, "hover_reset_soon")
            else:
                detail = t(
                    lang,
                    "hover_reset_at",
                    moment=timefmt.reset_moment(w.resets_at, now, tz, lang),
                    countdown=timefmt.countdown(w.resets_at, now, lang),
                )
            if w.share is not None:
                detail += t(lang, "hover_scoped_share", percent=percent_text(w.share))
            lines.append(HoverLineVM(period, percent_text(w.percent), level_of(w.percent), detail))
    updated = None
    if state.usage is not None:
        time = timefmt.clock(state.usage.fetched_at, tz)
        if state.stale:
            ago = timefmt.ago(state.usage.fetched_at, now, lang)
            updated = t(lang, "hover_updated_ago", time=time, ago=ago)
        else:
            updated = t(lang, "hover_updated", time=time)
    source = state.source_label
    return HoverVM(
        title=title,
        source=t(lang, "hover_source", source=source_text(source, lang)) if source else None,
        lines=tuple(lines),
        error=error_detail(state.error, title, lang) if state.error else None,
        updated=updated,
        hint=hint,
        hint_key=hint_key,
        parts=_parts(state.usage, now, lang) if state.usage is not None else (),
    )


def build_column(
    provider: ProviderInfo,
    state: ProviderState | None,
    now: datetime,
    tz: tzinfo | None = None,
    lang: Lang = Lang.ZH_TW,
) -> ColumnVM:
    pid, title = provider
    hover = _hover(title, state, now, tz, lang)

    usage = state.usage if state else None

    def drawn(windows: tuple[Window, Window], style: RowStyle) -> tuple[tuple[RowVM, ...], RingVM]:
        """長條版的兩列和圓環版的圓環。"""
        rows = tuple(_row(w, i, style, now, tz, lang) for i, w in enumerate(windows))
        return rows, _ring(provider, usage, style, now)

    if state is None:
        return ColumnVM(
            pid, title, t(lang, "loading"), NoteKind.MUTED, *drawn(_windows(None), RowStyle.EMPTY),
            hover,
        )  # fmt: skip

    windows = group_rows(state) or _windows(state.usage)
    badge = plan_badge(state.usage.plan) if state.usage else None
    if is_quiet(state):
        note = error_note(state.error, lang)  # type: ignore[arg-type]
        badge = "FREE" if is_free_plan(state) else badge
        return ColumnVM(
            pid, title, note, NoteKind.MUTED, *drawn(windows, RowStyle.EMPTY), hover, badge
        )
    if needs_action(state):
        assert state.error is not None
        note = error_note(state.error, lang)
        return ColumnVM(
            pid, title, note, NoteKind.ERROR, *drawn(windows, RowStyle.ERROR), hover, badge
        )

    if state.stale and state.usage is not None:
        note = timefmt.ago(state.usage.fetched_at, now, lang)
        return ColumnVM(
            pid, title, note, NoteKind.MUTED, *drawn(windows, RowStyle.STALE), hover, badge
        )

    return ColumnVM(pid, title, None, None, *drawn(windows, RowStyle.NORMAL), hover, badge)


def build_widget_vm(
    providers: Sequence[ProviderInfo],
    states: Mapping[str, ProviderState],
    now: datetime,
    *,
    locked: bool = False,
    tz: tzinfo | None = None,
    lang: Lang = Lang.ZH_TW,
) -> WidgetVM:
    """只為已啟用的服務產生欄位；沒有啟用任何服務時欄位為空。"""
    columns = tuple(build_column(p, states.get(p[0]), now, tz, lang) for p in providers)
    return WidgetVM(columns=columns, locked=locked)


# ---------------------------------------------------------------- 系統匣


def _tooltip_line(
    column: ColumnVM, state: ProviderState | None, lang: Lang, scoped: tuple[str, ...] = ()
) -> str:
    if state is None or state.usage is None or needs_action(state):
        return t(lang, "tray_error_line", name=column.title, note=column.note or EMPTY)
    stale = t(lang, "tray_stale") if state.stale else ""
    parts = " | ".join([*(f"{row.label} {row.text}" for row in column.rows), *scoped])
    return f"{column.title}{stale} {parts}"


def truncate(text: str, limit: int = TOOLTIP_MAX) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


TRAY_AUTO = "auto"
"""設定 tray_icon 的特殊值（預設）：圖示畫最近有在用的監控對象。"""


class RecentUse:
    """記住每個監控對象最後一次「用量增加」的時間：增加了就代表剛剛有在用它。

    只看百分比有沒有變高，不看程式有沒有開著，所以之後新增的監控對象也適用。
    重置時百分比下降不算；失敗或過期的資料不算。
    """

    def __init__(self) -> None:
        self._seen: dict[str, Usage] = {}
        self.used_at: dict[str, datetime] = {}

    def update(self, state: ProviderState) -> None:
        usage = state.usage
        if usage is None or state.error is not None or state.stale:
            return
        prev = self._seen.get(state.provider_id)
        self._seen[state.provider_id] = usage
        if prev is None or prev.fetched_at == usage.fetched_at:
            return
        pairs = ((usage.session, prev.session), (usage.long, prev.long))
        if any(new.available and old.available and new.percent > old.percent for new, old in pairs):
            self.used_at[state.provider_id] = usage.fetched_at


def _peak(state: ProviderState | None, now: datetime) -> float | None:
    """這個服務目前最高的百分比；沒有可用資料時 None。重置時間已過的週期算 0。"""
    if state is None or state.usage is None or needs_action(state):
        return None
    windows = (state.usage.session, state.usage.long)
    return max((0.0 if reset_passed(w, now) else w.percent for w in windows if w.available),
               default=0.0)  # fmt: skip


def _highest(ids: Sequence[str], states: Mapping[str, ProviderState], now: datetime) -> str | None:
    """還不知道最近用哪個時：優先看同時有短週期與長週期（5h＋7d，付費方案）的，再比用量。"""
    peaks = [(p, pid) for pid in ids if (p := _peak(states.get(pid), now)) is not None]

    def both(pid: str) -> bool:
        usage = states[pid].usage
        return usage is not None and usage.session.available and usage.long.available

    pool = [item for item in peaks if both(item[1])] or peaks
    return max(pool, key=lambda item: item[0])[1] if pool else None  # 同分時保留先出現的


def icon_provider_id(
    providers: Sequence[ProviderInfo],
    states: Mapping[str, ProviderState],
    now: datetime,
    choice: str | None,
    used_at: Mapping[str, datetime] | None = None,
) -> str | None:
    """系統匣圖示要畫的監控對象。

    "auto"：最近用量有增加的（`used_at`）；還沒看到增加時用 _highest()。
    選的監控對象沒啟用（或不認得）時用第一個啟用的。
    """
    ids = [pid for pid, _ in providers]
    if choice == TRAY_AUTO:
        recent = [
            (at, pid)
            for pid in ids
            if (at := (used_at or {}).get(pid)) is not None
            and _peak(states.get(pid), now) is not None
        ]
        pick = max(recent, key=lambda item: item[0])[1] if recent else _highest(ids, states, now)
        if pick is not None:
            return pick
    elif choice in ids:
        return choice
    return ids[0] if ids else None


def build_tray_vm(
    providers: Sequence[ProviderInfo],
    states: Mapping[str, ProviderState],
    now: datetime,
    tz: tzinfo | None = None,
    lang: Lang = Lang.ZH_TW,
    update_available: bool = False,
    icon_provider: str | None = None,
    used_at: Mapping[str, datetime] | None = None,
) -> TrayVM:
    """圖示畫一個監控對象的兩個週期（`icon_provider`：代碼或 "auto"，預設第一個）；

    提示文字每個服務一行，最多 127 字元；模型專屬限制（例如 Fable）放得下才加，放不下整段省略。
    """
    lines: list[str] = []
    full: list[str] = []
    for p in providers:
        state = states.get(p[0])
        column = build_column(p, state, now, tz, lang)
        lines.append(_tooltip_line(column, state, lang))
        scoped = extra_scoped(state)
        extra = tuple(f"{w.label} {window_text(w, now, tz, lang)}" for w in scoped)
        full.append(_tooltip_line(column, state, lang, extra))
    if len("\n".join(full)) <= TOOLTIP_MAX:
        lines = full

    bars: tuple[TrayBar | None, TrayBar | None] = (None, None)
    pid = icon_provider_id(providers, states, now, icon_provider, used_at)
    if pid is not None:
        first = states.get(pid)
        if first is not None and first.usage is not None and not needs_action(first):

            def bar(w: Window) -> TrayBar | None:
                if not w.available:
                    return None
                percent = 0.0 if reset_passed(w, now) else w.percent
                return TrayBar(percent, level_of(percent))

            bars = (bar(first.usage.session), bar(first.usage.long))

    active = [states[p[0]] for p in providers if p[0] in states]
    dot: Dot | None = None
    if any(needs_action(s) for s in active):
        dot = Dot.RED
    elif any(s.stale for s in active):
        dot = Dot.GRAY
    return TrayVM(
        bars=bars,
        dot=dot,
        tooltip=truncate("\n".join(lines) or t(lang, "tray_none")),
        update_dot=update_available,
    )


# ---------------------------------------------------------------- 更新檢查


def update_status_text(
    state: UpdateState | None,
    lang: Lang = Lang.ZH_TW,
    install: InstallStatus = InstallStatus.IDLE,
    percent: int | None = None,
) -> str:
    """「關於」頁版本下方那一行；「立即更新」下載中（含百分比）、啟動中或失敗時優先顯示。"""
    if state is None:
        return t(lang, "update_status_unknown")
    version = state.latest_version or ""
    if install is InstallStatus.DOWNLOADING:
        if percent is not None:
            return t(lang, "update_status_downloading_percent", version=version, percent=percent)
        return t(lang, "update_status_downloading", version=version)
    if install is InstallStatus.STARTING:
        return t(lang, "update_status_starting", version=version)
    if install is InstallStatus.FAILED:
        return t(lang, "update_status_install_failed")
    if state.status is UpdateStatus.AVAILABLE:
        key = "update_status_skipped" if state.skipped else "update_status_available"
        return t(lang, key, version=version)
    key = {
        UpdateStatus.CHECKING: "update_status_checking",
        UpdateStatus.UP_TO_DATE: "update_status_up_to_date",
        UpdateStatus.UNAVAILABLE: "update_status_unavailable",
    }.get(state.status, "update_status_unknown")
    return t(lang, key)


def update_menu_text(state: UpdateState | None, lang: Lang = Lang.ZH_TW) -> str | None:
    """系統匣選單最上面那一行；沒有要提醒的新版時回傳 None。"""
    if state is None or not state.should_alert or state.latest_version is None:
        return None
    return t(lang, "update_menu", version=state.latest_version)


# ---------------------------------------------------------------- 設定視窗


class StatusKind(Enum):
    OK = "ok"
    ERROR = "error"
    MUTED = "muted"


@dataclass(frozen=True)
class ServiceStatusVM:
    text: str
    kind: StatusKind


def service_status(
    enabled: bool,
    state: ProviderState | None,
    now: datetime,
    lang: Lang = Lang.ZH_TW,
    name: str = "",
) -> ServiceStatusVM:
    """設定視窗「服務」區每個服務底下那一行（畫板 5：「已連線 · 來源：Claude 桌面版」）。"""
    if not enabled:
        return ServiceStatusVM(t(lang, "status_disabled"), StatusKind.MUTED)
    if state is None:
        return ServiceStatusVM(t(lang, "loading"), StatusKind.MUTED)
    if is_quiet(state):
        assert state.error is not None
        return ServiceStatusVM(error_detail(state.error, name, lang), StatusKind.MUTED)
    if needs_action(state):
        assert state.error is not None
        text = t(
            lang,
            "status_error",
            note=error_note(state.error, lang),
            detail=error_detail(state.error, name or state.provider_id, lang),
        )
        return ServiceStatusVM(text, StatusKind.ERROR)
    if state.stale and state.usage is not None:
        ago = timefmt.ago(state.usage.fetched_at, now, lang)
        return ServiceStatusVM(t(lang, "status_stale", ago=ago), StatusKind.MUTED)
    if state.source_label:
        source = source_text(state.source_label, lang)
        return ServiceStatusVM(t(lang, "status_connected_source", source=source), StatusKind.OK)
    return ServiceStatusVM(t(lang, "status_connected"), StatusKind.OK)


# ---------------------------------------------------------------- 通知


class AuthNotifier:
    """認證錯誤只通知一次；錯誤消失後重置，下次再出錯會再通知。網路錯誤不通知。"""

    def __init__(self) -> None:
        self._notified: set[str] = set()

    def update(
        self,
        providers: Sequence[ProviderInfo],
        states: Mapping[str, ProviderState],
        lang: Lang = Lang.ZH_TW,
    ) -> list[Notification]:
        result: list[Notification] = []
        for pid, name in providers:
            state = states.get(pid)
            error = state.error if state else None
            if error is None or error.kind is not ErrKind.AUTH or is_quiet(state):
                self._notified.discard(pid)
                continue
            if pid in self._notified:
                continue
            self._notified.add(pid)
            key = {
                ErrReason.NO_CREDENTIALS: "notify_not_signed_in",
                ErrReason.EXPIRED: "notify_expired",
            }.get(_reason(error), "notify_rejected")  # type: ignore[arg-type]
            result.append(
                Notification(pid, t(lang, key, name=name), t(lang, "notify_body", name=name))
            )
        return result
