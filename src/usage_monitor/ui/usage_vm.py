"""儀表板「用量」頁的 ViewModel：用量歷史（services.history.Sample）→ 圖表要畫的資料（ADR 0010）。

純函式、不碰 Qt，可在 Linux 測試。時間一律 UTC aware，只有刻度文字轉成本地時間。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo
from itertools import pairwise
from typing import Literal, TypeVar

from usage_monitor.core import timefmt
from usage_monitor.core.i18n import Lang, t
from usage_monitor.core.models import ProviderState
from usage_monitor.services.history import Sample
from usage_monitor.ui.viewmodel import (
    EMPTY,
    HoverLineVM,
    ProviderInfo,
    build_column,
    long_label,
    percent_text,
)

Point = tuple[datetime, float]


@dataclass(frozen=True)
class ServiceUsageVM:
    provider_id: str
    title: str
    lines: tuple[HoverLineVM, ...]
    """目前數字＋重置時間（與懸停卡相同）。"""
    error: str | None
    badge: str | None = None
    """方案標籤「PRO」「MAX 5x」（同小工具）。"""
    groups: tuple[str, ...] = ()
    """分組服務（Antigravity）有兩組以上時的分組名稱，標題列放切換鈕；其他服務空的。"""
    group: str | None = None
    """目前顯示的分組。"""
    kpis: tuple[KpiVM, ...] | None = None
    """None：服務沒回報任何週期也沒有紀錄（Claude Free、Antigravity 沒開過），只顯示狀態文字。"""
    pace_title: str = ""
    pace: PaceVM | None = None
    """None：沒有進行中的長週期（還沒有紀錄，或 Codex 還沒開始用）。"""
    hours_title: str = ""
    hours_empty: str = ""
    heat: HeatVM | None = None
    calendar: CalendarVM | None = None
    """None：服務沒有短週期，只畫熱力圖、沒有切換鈕。"""
    overlay_title: str = ""
    overlay: OverlayVM | None = None


def _cycle_key(resets_at: datetime) -> datetime:
    """重置時間四捨五入到整點：API 回的時間可能差幾秒，不能因此拆成兩個週期。"""
    return (resets_at + timedelta(minutes=30)).replace(minute=0, second=0, microsecond=0)


# ── 用量頁改版（notes 計畫 §2）：資料序列、長週期增量、5h 視窗、每期累積 ──────────

GROUPED_PROVIDERS = frozenset({"antigravity"})
"""這些服務的 session／long 是「各分組最高的那組」，最高組一換重置時間就跳，
用量頁改用 scoped 分組序列（ui 層本來就依服務 id 決定欄名顏色，
見 theme.Palette.provider_titles）。"""
PERIOD_LENGTHS = {"5h": timedelta(hours=5), "7d": timedelta(days=7), "30d": timedelta(days=30)}
DEFAULT_SHORT = timedelta(hours=5)
DEFAULT_LONG = timedelta(days=7)
SAME_WINDOW = timedelta(minutes=10)
"""同一個 5h 視窗的 resets_at 會在相鄰兩分鐘之間跳；跟前一筆比，差這麼多以內算同一個視窗。
不用四捨五入：重置時間剛好在進位邊界附近時，同一個視窗會被拆成兩個。"""
BLOCKED_MAX_GAP = timedelta(minutes=30)
"""停在上限的兩筆相隔超過這麼久（睡眠、程式沒開）就不算被擋的時間。"""
WINDOW_TAIL = timedelta(minutes=5)

Period = Literal["session", "long"]


@dataclass(frozen=True)
class EarlyReset:
    at: datetime
    before: float
    after: float


@dataclass(frozen=True)
class WindowBlock:
    start: datetime
    """resets_at − 5h。"""
    end: datetime
    """min(resets_at, 最後一筆 + 5 分鐘)：提前重置時視窗會提早結束。"""
    peak: float
    blocked_minutes: int
    """停在上限（相鄰兩筆都 ≥ 100%，相隔 ≤ 30 分鐘）的分鐘數。"""
    long_used: float
    """這段時間內長週期增量的加總。"""
    steps: tuple[Point, ...]


@dataclass(frozen=True)
class Cycle:
    start: datetime
    end: datetime
    points: tuple[tuple[float, float], ...]
    """(經過時數, 實際累積 %)：從這期第一筆的 percent 起算，之後只加上升的部分，
    所以提前重置後會接著往上（可能超過 100%）。"""


def split_group_label(label: str) -> tuple[str, Period]:
    """Antigravity 的 scoped 標籤 → (分組, 週期)。

    「Gem」「C/G」（只有週限制的方案）→ 整個標籤是分組、長週期；
    「Gem 5h」「Argon 7d」→ 最後一個字是週期。
    """
    head, _, last = label.rpartition(" ")
    if head and last in PERIOD_LENGTHS:
        return head, "session" if last == "5h" else "long"
    return label, "long"


def _scoped(samples: Sequence[Sample]) -> list[tuple[Sample, str, Period]]:
    """還在回報的分組的紀錄：最新一筆往回一個週期內（該組最長的週期）出現過才算。

    方案異動會讓分組消失（Antigravity Plus 2026-11-30 後沒有 C/G），
    只剩舊紀錄的分組不該再顯示或被預設選到；
    從最新一筆往回算而不是從現在，Antigravity 關了很多天也照樣有分組。
    """
    rows = [(s, *split_group_label(s.label)) for s in samples if s.window == "scoped" and s.label]
    if not rows:
        return []
    newest = max(s.fetched_at for s, _, _ in rows)
    last: dict[str, datetime] = {}
    length: dict[str, timedelta] = {}
    for s, name, period in rows:
        last[name] = max(last.get(name, s.fetched_at), s.fetched_at)
        default = DEFAULT_SHORT if period == "session" else DEFAULT_LONG
        own = PERIOD_LENGTHS.get((s.label or "").rpartition(" ")[2], default)
        length[name] = max(length.get(name, own), own)
    return [row for row in rows if last[row[1]] >= newest - length[row[1]]]


def groups(samples: Sequence[Sample]) -> tuple[str, ...]:
    """分組服務還在回報的分組名稱，依第一次出現的順序。"""
    return tuple(dict.fromkeys(name for _, name, _ in _scoped(samples)))


def default_group(samples: Sequence[Sample]) -> str | None:
    """還在回報的分組中，目前（最新一筆）長週期用量最高的；同分時取先出現的。"""
    latest: dict[str, float] = {}
    for s, name, period in _scoped(samples):
        if period == "long":
            latest[name] = s.percent
    return max(latest, key=latest.__getitem__, default=None)


def series(
    samples: Sequence[Sample], provider_id: str, group: str | None = None
) -> tuple[tuple[Sample, ...], tuple[Sample, ...]]:
    """(短週期序列, 長週期序列)；分組服務只取 `group` 那組。"""
    if provider_id not in GROUPED_PROVIDERS:
        return (
            tuple(s for s in samples if s.window == "session"),
            tuple(s for s in samples if s.window == "long"),
        )
    picked = [(s, period) for s, name, period in _scoped(samples) if name == group]
    return (
        tuple(s for s, period in picked if period == "session"),
        tuple(s for s, period in picked if period == "long"),
    )


def _keyed(long_series: Sequence[Sample]) -> list[tuple[Sample, datetime]]:
    """長週期樣本與它的週期 key；沒有重置時間的分不出是哪一期，略過。"""
    return [(s, _cycle_key(s.resets_at)) for s in long_series if s.resets_at is not None]


def _periods(long_series: Sequence[Sample]) -> list[tuple[Sample, datetime]]:
    """同 _keyed，但 0% 又換了 key 的不算：Codex 還沒開始用時 resets_at 是「現在＋30 天」，
    每次輪詢都往後移，不是真的一期。"""
    out: list[tuple[Sample, datetime]] = []
    for s, key in _keyed(long_series):
        if s.percent > 0 or (out and out[-1][1] == key):
            out.append((s, key))
    return out


def long_deltas(
    long_series: Sequence[Sample],
) -> tuple[tuple[Point, ...], tuple[EarlyReset, ...]]:
    """相鄰兩筆 → (增量, 提前重置事件)。序列第一筆之前用了多少不知道，不算增量。"""
    deltas: list[Point] = []
    resets: list[EarlyReset] = []
    for (a, ka), (b, kb) in pairwise(_keyed(long_series)):
        if ka != kb:
            if b.percent > 0:  # 換期：重置後到這筆之間已經用掉的
                deltas.append((b.fetched_at, b.percent))
        elif b.percent > a.percent:
            deltas.append((b.fetched_at, b.percent - a.percent))
        elif b.percent < a.percent:
            resets.append(EarlyReset(b.fetched_at, a.percent, b.percent))
    return tuple(deltas), tuple(resets)


def _window_runs(short_series: Sequence[Sample]) -> list[list[tuple[Sample, datetime]]]:
    runs: list[list[tuple[Sample, datetime]]] = []
    prev: datetime | None = None
    for s in short_series:
        new = prev is None or abs(s.resets_at - prev) > SAME_WINDOW if s.resets_at else True
        if s.resets_at is None or (new and s.percent <= 0):
            prev = None  # 沒有進行中的視窗；0% 不開新視窗（同 _keyed 的 Codex 說明）
            continue
        if new:
            runs.append([])
        runs[-1].append((s, s.resets_at))
        prev = s.resets_at
    return runs


def _blocked_spans(run: Sequence[tuple[Sample, datetime]]) -> list[tuple[datetime, datetime]]:
    """停在上限的時段：相鄰兩筆都 ≥ 100%（小工具「滿」的判斷）且相隔 ≤ 30 分鐘。"""
    return [
        (a.fetched_at, b.fetched_at)
        for (a, _), (b, _) in pairwise(run)
        if a.percent >= 100 and b.percent >= 100 and b.fetched_at - a.fetched_at <= BLOCKED_MAX_GAP
    ]


def window_blocks(
    short_series: Sequence[Sample], deltas: Sequence[Point]
) -> tuple[WindowBlock, ...]:
    blocks: list[WindowBlock] = []
    for run in _window_runs(short_series):
        first, (last, resets_at) = run[0][0], run[-1]
        blocked = sum((b - a for a, b in _blocked_spans(run)), timedelta())
        lo, hi = first.fetched_at - WINDOW_TAIL, last.fetched_at + timedelta(minutes=1)
        blocks.append(
            WindowBlock(
                start=resets_at - DEFAULT_SHORT,
                end=min(resets_at, last.fetched_at + WINDOW_TAIL),
                peak=max(s.percent for s, _ in run),
                blocked_minutes=round(blocked.total_seconds() / 60),
                long_used=sum(p for at, p in deltas if lo <= at <= hi),
                steps=tuple((s.fetched_at, s.percent) for s, _ in run),
            )
        )
    return tuple(blocks)


def _period_length(label: str | None, keys: Sequence[datetime]) -> timedelta:
    """標籤的最後一個字（「7d」「Gem 7d」）→ 長度；不認得時用相鄰兩期 key 的最小差。"""
    known = PERIOD_LENGTHS.get((label or "").rpartition(" ")[2])
    if known is not None:
        return known
    gaps = [b - a for a, b in pairwise(keys) if b > a]
    return min(gaps) if gaps else DEFAULT_LONG


def cycles(long_series: Sequence[Sample]) -> tuple[Cycle, ...]:
    """每一期 (start, end, 實際累積點列)，依重置時間排序。"""
    by_key: dict[datetime, list[Sample]] = {}
    for s, key in _periods(long_series):
        by_key.setdefault(key, []).append(s)
    keys = sorted(by_key)
    if not keys:
        return ()
    length = _period_length(by_key[keys[-1]][-1].label, keys)
    out: list[Cycle] = []
    for key in keys:
        start = key - length
        items = by_key[key]
        total = items[0].percent
        points = [((items[0].fetched_at - start) / timedelta(hours=1), total)]
        for a, b in pairwise(items):
            total += max(0.0, b.percent - a.percent)
            points.append(((b.fetched_at - start) / timedelta(hours=1), total))
        out.append(Cycle(start, key, tuple(points)))
    return tuple(out)


# ── 用量頁改版階段 2：數字卡、本期配速 ────────────────────────────────

PROJECTION_WINDOW = timedelta(hours=24)
"""推估用完時間：用最近 24 小時的增量算速度。"""
MIN_PROJECTION_DATA = timedelta(hours=1)
"""最近 24 小時的紀錄涵蓋不到 1 小時就不推估（剛開機、剛開始記錄）。"""
PER_WINDOW_SPAN = timedelta(days=14)
MIN_FULL_WINDOWS = 2
RECENT_SPAN = timedelta(days=8)


@dataclass(frozen=True)
class KpiVM:
    title: str
    value: str
    detail: str


@dataclass(frozen=True)
class PaceVM:
    start: datetime
    end: datetime
    segments: tuple[tuple[Point, ...], ...]
    """API 用量（與小工具相同），遇到提前重置就斷段。"""
    early_resets: tuple[EarlyReset, ...]
    now: datetime
    now_percent: float
    time_progress: float
    """0–1。"""
    projected_full: datetime | None
    note: str | None
    ticks: tuple[tuple[datetime, str], ...]


def _current(all_cycles: Sequence[Cycle], now: datetime) -> Cycle | None:
    """進行中的那一期（重置時間還沒到）。"""
    return next((c for c in reversed(all_cycles) if c.start <= now < c.end), None)


def _total_at(cycle: Cycle, hours: float) -> float | None:
    """這一期經過 `hours` 小時時的實際累積；那時還沒有紀錄時 None。"""
    before = [total for h, total in cycle.points if h <= hours]
    return before[-1] if before else None


def _length_label(length: timedelta) -> str:
    """週期長度 → 「7d」「30d」「5h」（給 long_label 轉成文字）。"""
    if length % timedelta(days=1):
        return f"{int(length / timedelta(hours=1))}h"
    return f"{length.days}d"


def _long_length(long_series: Sequence[Sample], all_cycles: Sequence[Cycle]) -> timedelta:
    if all_cycles:
        return all_cycles[-1].end - all_cycles[-1].start
    return _period_length(long_series[-1].label if long_series else None, ())


def _same_time_kpi(
    all_cycles: Sequence[Cycle], current: Cycle | None, now: datetime, week: bool, lang: Lang
) -> KpiVM:
    title = t(lang, "usage_kpi_same_time_week" if week else "usage_kpi_same_time")
    earlier = [c for c in all_cycles if current is not None and c.end <= current.start]
    then = (
        _total_at(earlier[-1], (now - current.start) / timedelta(hours=1))
        if earlier and current is not None
        else None
    )
    if then is None or current is None:
        return KpiVM(title, EMPTY, t(lang, "usage_kpi_no_previous"))
    detail = t(lang, "usage_kpi_same_time_detail", percent=percent_text(current.points[-1][1]))
    return KpiVM(title, percent_text(then), detail)


def kpi_vm(
    short_series: Sequence[Sample],
    long_series: Sequence[Sample],
    now: datetime,
    has_short: bool,
    tz: tzinfo | None = None,
    lang: Lang = Lang.ZH_TW,
) -> tuple[KpiVM, KpiVM, KpiVM]:
    """三張數字卡：只放小工具沒有的資訊（notes 計畫 §4.1）。"""
    all_cycles = cycles(long_series)
    current = _current(all_cycles, now)
    deltas, _ = long_deltas(long_series)
    length = _long_length(long_series, all_cycles)
    period = long_label(_length_label(length), lang)
    same = _same_time_kpi(all_cycles, current, now, length == timedelta(days=7), lang)
    if has_short:
        blocks = [b for b in window_blocks(short_series, deltas) if b.blocked_minutes]
        mine = [b for b in blocks if current is not None and b.end > current.start]
        minutes = sum(b.blocked_minutes for b in mine)
        blocked = KpiVM(
            t(lang, "usage_kpi_blocked"),
            t(lang, "usage_kpi_blocked_value", n=len(mine)),
            t(lang, "usage_kpi_blocked_detail", time=timefmt.countdown(
                now + timedelta(minutes=minutes), now, lang
            )) if mine else EMPTY,
        )  # fmt: skip
        full = [b.long_used for b in blocks if b.end > now - PER_WINDOW_SPAN]
        title = t(lang, "usage_kpi_per_window")
        per_window = (
            KpiVM(
                title,
                percent_text(sum(full) / len(full)),
                t(lang, "usage_kpi_per_window_detail", period=period),
            )
            if len(full) >= MIN_FULL_WINDOWS
            else KpiVM(title, EMPTY, t(lang, "usage_kpi_per_window_wait"))
        )
        return blocked, same, per_window
    used = KpiVM(
        t(lang, "usage_kpi_used"),
        percent_text(long_series[-1].percent) if long_series else EMPTY,
        t(lang, "usage_kpi_time_progress", percent=percent_text(
            100 * (now - current.start) / (current.end - current.start)
        )) if current is not None else EMPTY,
    )  # fmt: skip
    recent = sum(p for at, p in deltas if at > now - RECENT_SPAN)
    return (
        used,
        same,
        KpiVM(
            t(lang, "usage_kpi_recent"),
            percent_text(recent),
            t(lang, "usage_kpi_per_window_detail", period=period),
        ),
    )


def _pace_ticks(
    start: datetime, end: datetime, tz: tzinfo | None
) -> tuple[tuple[datetime, str], ...]:
    """7 天週期每天午夜一個刻度；更長的週期每 5 天一個。"""
    step = 1 if end - start <= timedelta(days=7) else 5
    ticks: list[tuple[datetime, str]] = []
    day = start.astimezone(tz).replace(hour=0, minute=0, second=0, microsecond=0)
    i = 0
    while day <= end:
        if day >= start:
            if i % step == 0:
                ticks.append((day, f"{day:%m/%d}"))
            i += 1
        day = (day + timedelta(days=1, hours=2)).replace(hour=0)  # 夏令時間也不會偏掉
    return tuple(ticks)


def pace_vm(
    long_series: Sequence[Sample],
    now: datetime,
    tz: tzinfo | None = None,
    lang: Lang = Lang.ZH_TW,
) -> PaceVM | None:
    """本期的 API 用量走勢與用完時間推估（notes 計畫 §4.2）。"""
    current = _current(cycles(long_series), now)
    if current is None:
        return None
    items = [s for s, key in _periods(long_series) if key == current.end]
    segments: list[list[Point]] = [[]]
    resets: list[EarlyReset] = []
    prev: Sample | None = None
    for s in items:
        if prev is not None and s.percent < prev.percent:
            resets.append(EarlyReset(s.fetched_at, prev.percent, s.percent))
            segments.append([])
        segments[-1].append((s.fetched_at, s.percent))
        prev = s
    now_percent = items[-1].percent
    progress = min(1.0, max(0.0, (now - current.start) / (current.end - current.start)))

    projected: datetime | None = None
    note: str | None = None
    recorded = [s.fetched_at for s in long_series if now - PROJECTION_WINDOW < s.fetched_at <= now]
    deltas, _ = long_deltas(long_series)
    rate = sum(p for at, p in deltas if now - PROJECTION_WINDOW < at <= now) / (
        PROJECTION_WINDOW / timedelta(hours=1)
    )
    if now_percent >= 100:
        note = t(lang, "usage_pace_used_up")
    elif recorded and recorded[-1] - recorded[0] >= MIN_PROJECTION_DATA and rate > 0:
        full = now + timedelta(hours=(100 - now_percent) / rate)
        if full < current.end:
            projected = full
            note = t(lang, "usage_pace_full_at", time=f"{full.astimezone(tz):%m/%d %H:%M}")
        else:
            note = t(lang, "usage_pace_enough")
    return PaceVM(
        start=current.start,
        end=current.end,
        segments=tuple(tuple(seg) for seg in segments),
        early_resets=tuple(resets),
        now=now,
        now_percent=now_percent,
        time_progress=progress,
        projected_full=projected,
        note=note,
        ticks=_pace_ticks(current.start, current.end, tz),
    )


# ── 用量頁改版階段 3：熱力圖、5h 視窗日曆 ──────────────────────────────

HEAT_DAYS = 8
MIN_HEAT_SCALE = 5.0
"""熱力圖顏色上限至少 5%：幾天都只用了一點點時，不會因為相對最大值而整片變深。"""


@dataclass(frozen=True)
class HeatVM:
    days: tuple[str, ...]
    """8 天的本地日期「11/10」，舊的在前。"""
    cells: tuple[tuple[float, ...], ...]
    """[日][時] 長週期增量（%）。"""
    blocked: tuple[tuple[int, ...], ...]
    """[日][時] 停在 5h 上限的分鐘數（0–60）；沒有短週期時全 0。"""
    day_totals: tuple[float, ...]
    daily_budget: float
    """平均每天可以用多少：100 ÷ 週期天數（7d → 14.3）。"""
    scale_max: float

    @property
    def empty(self) -> bool:
        return not any(self.day_totals) and not any(any(row) for row in self.blocked)


@dataclass(frozen=True)
class CalendarBar:
    row: int
    start: float
    """當天本地時間的小時數（0–24）；跨午夜的視窗拆成兩段。"""
    end: float
    steps: tuple[tuple[float, float], ...]
    """(小時, 5h %)：畫階梯色塊；這一段開始前已有的數值放在 start。"""
    blocked: bool
    tip: str


@dataclass(frozen=True)
class CalendarVM:
    days: tuple[str, ...]
    bars: tuple[CalendarBar, ...]


def _midnights(now: datetime, tz: tzinfo | None) -> list[datetime]:
    """最近 HEAT_DAYS 天的本地午夜，再加上明天午夜（最後一列的結束），舊的在前。"""
    day = now.astimezone(tz).replace(hour=0, minute=0, second=0, microsecond=0)
    days = [(day + timedelta(days=1, hours=2)).replace(hour=0), day]
    for _ in range(HEAT_DAYS - 1):
        # 減一小時再回到午夜：遇到夏令時間也不會偏掉
        days.append((days[-1] - timedelta(hours=1)).replace(hour=0))
    return days[::-1]


def _row_of(at: datetime, midnights: Sequence[datetime]) -> int | None:
    for row, (lo, hi) in enumerate(pairwise(midnights)):
        if lo <= at < hi:
            return row
    return None


def heat_vm(
    short_series: Sequence[Sample],
    long_series: Sequence[Sample],
    now: datetime,
    tz: tzinfo | None = None,
) -> HeatVM:
    """過去 8 天 × 24 小時：長週期增量與被擋時間（notes 計畫 §5.1）。"""
    midnights = _midnights(now, tz)
    cells = [[0.0] * 24 for _ in range(HEAT_DAYS)]
    blocked = [[0.0] * 24 for _ in range(HEAT_DAYS)]
    deltas, _ = long_deltas(long_series)
    for at, percent in deltas:
        row = _row_of(at, midnights)
        if row is not None:
            cells[row][at.astimezone(tz).hour] += percent
    spans = [span for run in _window_runs(short_series) for span in _blocked_spans(run)]
    for start, end in spans:
        cursor = start
        while cursor < end:
            local = cursor.astimezone(tz)
            hour_end = local.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
            stop = min(end, hour_end)
            row = _row_of(cursor, midnights)
            if row is not None:
                blocked[row][local.hour] += (stop - cursor) / timedelta(minutes=1)
            cursor = stop
    length = _long_length(long_series, cycles(long_series))
    return HeatVM(
        days=tuple(f"{m:%m/%d}" for m in midnights[:-1]),
        cells=tuple(tuple(row) for row in cells),
        blocked=tuple(tuple(min(60, round(m)) for m in row) for row in blocked),
        day_totals=tuple(sum(row) for row in cells),
        daily_budget=100 / (length / timedelta(days=1)),
        scale_max=max([MIN_HEAT_SCALE, *(c for row in cells for c in row)]),
    )


def window_calendar_vm(
    short_series: Sequence[Sample],
    long_series: Sequence[Sample],
    now: datetime,
    tz: tzinfo | None = None,
    lang: Lang = Lang.ZH_TW,
) -> CalendarVM:
    """過去 8 天的每個 5h 視窗：灰框＋5h % 階梯色塊（notes 計畫 §5.2）。"""
    midnights = _midnights(now, tz)
    deltas, _ = long_deltas(long_series)
    period = long_label(_length_label(_long_length(long_series, cycles(long_series))), lang)
    bars: list[CalendarBar] = []
    for block in window_blocks(short_series, deltas):
        start_local = block.start.astimezone(tz)
        tip = t(
            lang,
            "usage_window_tip",
            start=f"{start_local:%m/%d %H:%M}",
            end=f"{block.end.astimezone(tz):%H:%M}",
            peak=percent_text(block.peak),
            period=period,
            used=percent_text(block.long_used),
        )
        if block.blocked_minutes:
            minutes = t(lang, "usage_heat_tip_blocked", minutes=block.blocked_minutes)
            tip = f"{tip} · {minutes}"
        for row, (lo, hi) in enumerate(pairwise(midnights)):
            first, last = max(block.start, lo), min(block.end, hi)
            if first >= last:
                continue

            def hours(at: datetime, origin: datetime = lo) -> float:
                return (at - origin) / timedelta(hours=1)

            inside = [(hours(at), p) for at, p in block.steps if first <= at < last]
            before = [p for at, p in block.steps if at < first]
            if before and not (inside and inside[0][0] == hours(first)):
                inside.insert(0, (hours(first), before[-1]))
            bars.append(
                CalendarBar(
                    row, hours(first), hours(last), tuple(inside), block.blocked_minutes > 0, tip
                )
            )
    return CalendarVM(tuple(f"{m:%m/%d}" for m in midnights[:-1]), tuple(bars))


# ── 用量頁改版階段 4：週期疊圖、多欄版面 ────────────────────────────────

OVERLAY_PERIODS = 4
OVERLAY_PERIODS_LONG = 3
"""30 天週期最多 3 期：紀錄只留 90 天。"""
MIN_OVERLAY_TOP = 150.0
MIN_COLUMN_WIDTH = 360
MAX_COLUMNS = 3
HISTORY_DAYS = 8
"""熱力圖與數字卡要的天數；疊圖另外要 4 期，兩者取長、不超過紀錄保留的天數。"""


@dataclass(frozen=True)
class OverlayLine:
    label: str
    """「本期」或「11/06–11/13」。"""
    points: tuple[tuple[float, float], ...]
    """(經過時數, 實際累積 %)。"""
    current: bool


@dataclass(frozen=True)
class OverlayVM:
    length_hours: float
    lines: tuple[OverlayLine, ...]
    """舊的在前，本期（若有）在最後。"""
    y_max: float
    """max(150, 向上取到 50 的倍數)。"""


def overlay_vm(
    long_series: Sequence[Sample],
    now: datetime,
    tz: tzinfo | None = None,
    lang: Lang = Lang.ZH_TW,
) -> OverlayVM | None:
    """本期與前幾期的實際累積用量（提前重置後接著往上，notes 計畫 §6.1）。"""
    all_cycles = cycles(long_series)
    if not all_cycles:
        return None
    length = _long_length(long_series, all_cycles)
    keep = OVERLAY_PERIODS if length <= timedelta(days=7) else OVERLAY_PERIODS_LONG
    current = _current(all_cycles, now)
    lines = tuple(
        OverlayLine(
            t(lang, "usage_current")
            if c is current
            else f"{c.start.astimezone(tz):%m/%d}–{c.end.astimezone(tz):%m/%d}",
            c.points,
            c is current,
        )
        for c in all_cycles[-keep:]
    )
    top = max(total for line in lines for _, total in line.points)
    return OverlayVM(length / timedelta(hours=1), lines, max(MIN_OVERLAY_TOP, -(-top // 50) * 50))


# ── 線圖滑鼠停留：游標時間點的數值與提示文字 ─────────────────────────


_X = TypeVar("_X", datetime, float)


def _last_before(points: Sequence[tuple[_X, float]], at: _X) -> float | None:
    """`at` 之前（含）最後一筆的值，跟畫出來的階梯線一致；之前沒有紀錄時 None。"""
    before = [value for x, value in points if x <= at]
    return before[-1] if before else None


@dataclass(frozen=True)
class PaceTip:
    at: datetime
    percent: float | None
    """API 用量；「現在」之後或那時還沒有紀錄時 None。"""
    even: float
    """平均配速（時間進度 × 100%）。"""
    reset: EarlyReset | None
    """`at` 之前最近一次提前重置；「現在」之後 None。"""


def pace_at(vm: PaceVM, ratio: float) -> PaceTip | None:
    """配速圖橫軸位置（0–1）→ 那個時間點的數值；圖外 None。"""
    if not 0 <= ratio <= 1:
        return None
    at = vm.start + (vm.end - vm.start) * ratio
    if at > vm.now:  # 還沒發生：只有平均配速
        return PaceTip(at, None, ratio * 100, None)
    points = [pt for seg in vm.segments for pt in seg]
    reset = next((r for r in reversed(vm.early_resets) if r.at <= at), None)
    return PaceTip(at, _last_before(points, at), ratio * 100, reset)


def pace_tip_text(tip: PaceTip, tz: tzinfo | None = None, lang: Lang = Lang.ZH_TW) -> str:
    lines = [f"{tip.at.astimezone(tz):%m/%d %H:%M}"]
    if tip.percent is not None:
        lines.append(t(lang, "usage_tip_used", percent=percent_text(tip.percent)))
    lines.append(t(lang, "usage_tip_even", percent=percent_text(tip.even)))
    if tip.reset is not None:
        before, after = percent_text(tip.reset.before), percent_text(tip.reset.after)
        lines.append(t(lang, "usage_early_reset", before=before, after=after))
    return "\n".join(lines)


@dataclass(frozen=True)
class OverlayTip:
    hours: float
    """這期過了幾小時。"""
    values: tuple[float | None, ...]
    """各期在那個時間點的實際累積，順序同 OverlayVM.lines；本期最後一筆之後 None。"""
    even: float


def overlay_at(vm: OverlayVM, ratio: float) -> OverlayTip | None:
    """疊圖橫軸位置（0–1）→ 各期那個時間點的值；圖外 None。"""
    if not 0 <= ratio <= 1 or vm.length_hours <= 0:
        return None
    hours = vm.length_hours * ratio
    values = tuple(
        None
        if line.current and line.points and hours > line.points[-1][0]
        else _last_before(line.points, hours)
        for line in vm.lines
    )
    return OverlayTip(hours, values, ratio * 100)


def nearest_line(ys: Sequence[float | None], y: float, tolerance: float) -> int | None:
    """垂直距離 `y` 最近、且不超過 `tolerance` 的線的索引；平手時取後面的（本期、較新的期在後）。"""
    best: int | None = None
    best_distance = tolerance
    for i, line_y in enumerate(ys):
        if line_y is not None and abs(line_y - y) <= best_distance:
            best, best_distance = i, abs(line_y - y)
    return best


def overlay_tip_text(
    vm: OverlayVM, tip: OverlayTip, selected: int | None = None, lang: Lang = Lang.ZH_TW
) -> str:
    """時間、本期在前再由新到舊各期的值、平均配速；選中的那期前面加「▶」。"""
    hours = int(tip.hours)
    lines = [t(lang, "usage_tip_day", day=hours // 24 + 1, hour=hours % 24)]
    order = sorted(range(len(vm.lines)), key=lambda i: (not vm.lines[i].current, -i))
    for i in order:
        value = tip.values[i]
        mark = "▶ " if i == selected else ""
        text = percent_text(value) if value is not None else EMPTY
        lines.append(f"{mark}{vm.lines[i].label} {text}")
    lines.append(t(lang, "usage_tip_even", percent=percent_text(tip.even)))
    return "\n".join(lines)


def column_count(width: int, cards: int, spacing: int) -> int:
    """用量頁的欄數：每欄至少 MIN_COLUMN_WIDTH，1–3 欄，不超過卡片數。"""
    fit = (width + spacing) // (MIN_COLUMN_WIDTH + spacing)
    return max(1, min(fit, MAX_COLUMNS, max(cards, 1)))


Move = Literal["first", "prev", "next", "last"]


def effective_order(saved: Sequence[str], catalog_ids: Sequence[str]) -> tuple[str, ...]:
    """用量頁的卡片順序：存過的在前（不認得的代碼略過），沒存到的照監控對象清單接在後面。"""
    known = [pid for pid in saved if pid in catalog_ids]
    return tuple(dict.fromkeys([*known, *catalog_ids]))


def reorder(order: Sequence[str], pid: str, neighbor: str, after: bool) -> tuple[str, ...]:
    """把 `pid` 移到 `neighbor` 的前面（after=False）或後面。拖拉放開時用。"""
    if pid == neighbor or pid not in order or neighbor not in order:
        return tuple(order)
    rest = [i for i in order if i != pid]
    rest.insert(rest.index(neighbor) + after, pid)
    return tuple(rest)


def move_card(order: Sequence[str], shown: Sequence[str], pid: str, how: Move) -> tuple[str, ...]:
    """「⋯」選單：以畫面上看得到的卡片（`shown`）為準移動，關掉的服務留在原位。"""
    if pid not in shown:
        return tuple(order)
    i = shown.index(pid)
    target = {
        "first": (0, False),
        "prev": (i - 1, False),
        "next": (i + 1, True),
        "last": (len(shown) - 1, True),
    }[how]
    if not 0 <= target[0] < len(shown):
        return tuple(order)
    return reorder(order, pid, shown[target[0]], target[1])


def history_span(state: ProviderState | None, retention_days: int) -> timedelta:
    """用量頁要讀多久以前的紀錄：max(8 天, 4 × 週期長度)，不超過保留天數。"""
    label = state.usage.long.label if state is not None and state.usage is not None else None
    length = PERIOD_LENGTHS.get(label or "", DEFAULT_LONG)
    return min(
        max(timedelta(days=HISTORY_DAYS), OVERLAY_PERIODS * length),
        timedelta(days=retention_days),
    )


def build_service_usage(
    provider: ProviderInfo,
    state: ProviderState | None,
    samples: Sequence[Sample],
    now: datetime,
    tz: tzinfo | None = None,
    lang: Lang = Lang.ZH_TW,
    group: str | None = None,
) -> ServiceUsageVM:
    """整張卡片。`group`：分組服務使用者選的分組；不在清單裡（或 None）就用預設分組。"""
    pid = provider[0]
    column = build_column(provider, state, now, tz, lang)
    usage = state.usage if state is not None else None
    grouped = pid in GROUPED_PROVIDERS
    names = groups(samples) if grouped else ()
    if grouped and group not in names:
        group = default_group(samples)
    short, longs = series(samples, pid, group)
    reports_session = usage is not None and usage.session.available
    has_short = bool(short) or (reports_session and not grouped)
    has_long = bool(longs) or (usage is not None and usage.long.available)
    hover = column.hover
    if not (has_short or has_long):
        return ServiceUsageVM(pid, provider[1], hover.lines, hover.error, column.badge)
    return ServiceUsageVM(
        provider_id=pid,
        title=provider[1],
        lines=hover.lines,
        error=hover.error,
        badge=column.badge,
        groups=names if len(names) > 1 else (),
        group=group,
        kpis=kpi_vm(short, longs, now, has_short, tz, lang),
        pace_title=t(lang, "usage_pace_title"),
        pace=pace_vm(longs, now, tz, lang),
        hours_title=t(lang, "usage_hours_title"),
        hours_empty=t(lang, "usage_empty_hours", service=provider[1]),
        heat=heat_vm(short, longs, now, tz),
        calendar=window_calendar_vm(short, longs, now, tz, lang) if has_short else None,
        overlay_title=t(lang, "usage_overlay_title"),
        overlay=overlay_vm(longs, now, tz, lang),
    )
