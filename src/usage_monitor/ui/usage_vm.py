"""儀表板「用量」頁的 ViewModel：用量歷史（services.history.Sample）→ 圖表要畫的資料。

純函式、不碰 Qt，可在 Linux 測試。時間一律 UTC aware，只有刻度文字轉成本地時間。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo
from itertools import pairwise
from typing import Literal

from usage_monitor.core.i18n import Lang, t
from usage_monitor.core.levels import Level, level_of
from usage_monitor.core.models import ProviderState
from usage_monitor.services.history import Sample
from usage_monitor.ui.viewmodel import (
    DEFAULT_LABELS,
    HoverLineVM,
    ProviderInfo,
    build_column,
    long_label,
    percent_text,
)

LINE_DAYS = 7
GAP_BREAK = timedelta(hours=2)
"""兩筆紀錄相隔超過這麼久（程式沒開、睡眠）就斷開折線，不畫一條假的連線。"""
MAX_CYCLES = 8
AVERAGE_CYCLES = 4
MIN_AVERAGE_CYCLES = 2
"""只有一期時「平均」沒有意義，至少要兩期已結束的週期才顯示。"""

Point = tuple[datetime, float]


@dataclass(frozen=True)
class LineVM:
    start: datetime
    end: datetime
    segments: tuple[tuple[Point, ...], ...]
    """連續的幾段折線；只有一個點的段落畫成圓點。"""
    ticks: tuple[tuple[datetime, str], ...]
    """每天本地午夜的刻度與「11/03」文字。"""


@dataclass(frozen=True)
class BarVM:
    label: str
    """重置日期「11/08」；進行中的週期是「本期」。"""
    percent: float
    level: Level
    current: bool


@dataclass(frozen=True)
class ServiceUsageVM:
    provider_id: str
    title: str
    lines: tuple[HoverLineVM, ...]
    """目前數字＋重置時間（與懸停卡相同）。"""
    error: str | None
    line_title: str
    line: LineVM
    show_line: bool
    """服務沒有短週期（Codex 只有 30 天額度）且沒有紀錄時不畫折線。"""
    bars_title: str
    bars: tuple[BarVM, ...]
    average: str | None


def line_vm(samples: Sequence[Sample], now: datetime, tz: tzinfo | None = None) -> LineVM:
    start = now - timedelta(days=LINE_DAYS)
    segments: list[list[Point]] = []
    last: datetime | None = None
    for s in samples:
        if s.window != "session" or s.fetched_at < start:
            continue
        if last is None or s.fetched_at - last > GAP_BREAK:
            segments.append([])
        segments[-1].append((s.fetched_at, s.percent))
        last = s.fetched_at
    ticks: list[tuple[datetime, str]] = []
    day = start.astimezone(tz).replace(hour=0, minute=0, second=0, microsecond=0)
    while day <= now:
        if day >= start:
            ticks.append((day, f"{day:%m/%d}"))
        # 用日期往後推再重設午夜：遇到夏令時間也不會偏掉
        day = (day + timedelta(days=1, hours=2)).replace(hour=0)
    return LineVM(start, now, tuple(tuple(seg) for seg in segments), tuple(ticks))


def _cycle_key(resets_at: datetime) -> datetime:
    """重置時間四捨五入到整點：API 回的時間可能差幾秒，不能因此拆成兩個週期。"""
    return (resets_at + timedelta(minutes=30)).replace(minute=0, second=0, microsecond=0)


def cycle_bars(
    samples: Sequence[Sample], now: datetime, tz: tzinfo | None = None, lang: Lang = Lang.ZH_TW
) -> tuple[BarVM, ...]:
    """長週期每一期的最高用量（同一個重置時間＝同一期），最多 MAX_CYCLES 期。"""
    peaks: dict[datetime, float] = {}
    for s in samples:
        if s.window == "long" and s.resets_at is not None:
            key = _cycle_key(s.resets_at)
            peaks[key] = max(peaks.get(key, 0.0), s.percent)
    bars: list[BarVM] = []
    for key in sorted(peaks)[-MAX_CYCLES:]:
        current = key > now
        label = t(lang, "usage_current") if current else f"{key.astimezone(tz):%m/%d}"
        bars.append(BarVM(label, peaks[key], level_of(peaks[key]), current))
    return tuple(bars)


def average_text(bars: Sequence[BarVM], lang: Lang = Lang.ZH_TW) -> str | None:
    done = [b.percent for b in bars if not b.current][-AVERAGE_CYCLES:]
    if len(done) < MIN_AVERAGE_CYCLES:
        return None
    return t(lang, "usage_average", n=len(done), percent=percent_text(sum(done) / len(done)))


def build_service_usage(
    provider: ProviderInfo,
    state: ProviderState | None,
    samples: Sequence[Sample],
    now: datetime,
    tz: tzinfo | None = None,
    lang: Lang = Lang.ZH_TW,
) -> ServiceUsageVM:
    hover = build_column(provider, state, now, tz, lang).hover
    usage = state.usage if state is not None else None
    session_label = (usage.session.label if usage else None) or DEFAULT_LABELS[0]
    long_labels = [s.label for s in samples if s.window == "long" and s.label]
    long = (usage.long.label if usage else None) or (long_labels[-1] if long_labels else None)
    bars = cycle_bars(samples, now, tz, lang)
    line = line_vm(samples, now, tz)
    reports_session = usage is not None and usage.session.available
    return ServiceUsageVM(
        provider_id=provider[0],
        title=provider[1],
        lines=hover.lines,
        error=hover.error,
        line_title=t(lang, "usage_line_title", period=long_label(session_label, lang)),
        line=line,
        show_line=reports_session or bool(line.segments),
        bars_title=t(lang, "usage_bars_title", period=long_label(long or DEFAULT_LABELS[1], lang)),
        bars=bars,
        average=average_text(bars, lang),
    )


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
    return [(s, *split_group_label(s.label)) for s in samples if s.window == "scoped" and s.label]


def groups(samples: Sequence[Sample]) -> tuple[str, ...]:
    """分組服務的分組名稱，依第一次出現的順序。"""
    return tuple(dict.fromkeys(name for _, name, _ in _scoped(samples)))


def default_group(samples: Sequence[Sample]) -> str | None:
    """目前（最新一筆）長週期用量最高的分組；同分時取先出現的。"""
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


def window_blocks(
    short_series: Sequence[Sample], deltas: Sequence[Point]
) -> tuple[WindowBlock, ...]:
    blocks: list[WindowBlock] = []
    for run in _window_runs(short_series):
        first, (last, resets_at) = run[0][0], run[-1]
        blocked = sum(
            (
                b.fetched_at - a.fetched_at
                for (a, _), (b, _) in pairwise(run)
                if a.percent >= 100
                and b.percent >= 100
                and b.fetched_at - a.fetched_at <= BLOCKED_MAX_GAP
            ),
            timedelta(),
        )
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
