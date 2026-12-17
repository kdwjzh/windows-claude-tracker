"""儀表板「用量」頁的 ViewModel（ADR 0010）：歷史紀錄 → 數字卡、配速、熱力圖、5h 視窗、週期疊圖。"""

from __future__ import annotations

import csv
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

from usage_monitor.core.i18n import Lang
from usage_monitor.core.models import ProviderState, Usage, Window
from usage_monitor.services.history import Sample
from usage_monitor.ui.usage_vm import (
    EarlyReset,
    KpiVM,
    OverlayLine,
    OverlayVM,
    build_service_usage,
    column_count,
    cycles,
    default_group,
    effective_order,
    groups,
    heat_vm,
    history_span,
    kpi_vm,
    long_deltas,
    move_card,
    nearest_line,
    overlay_at,
    overlay_tip_text,
    overlay_vm,
    pace_at,
    pace_tip_text,
    pace_vm,
    reorder,
    series,
    split_group_label,
    window_blocks,
    window_calendar_vm,
)

TPE = timezone(timedelta(hours=8))
NOW = datetime(2026, 11, 4, 12, tzinfo=UTC)  # 台北 20:00


def long(at: datetime, percent: float, resets_at: datetime, label: str = "7d") -> Sample:
    return Sample("claude", "long", label, at, percent, resets_at)


# ── 用量頁改版：資料層 ──────────────────────────────────────────────

FIXTURE = Path(__file__).parents[1] / "fixtures" / "history" / "claude_2026-11.csv"
H = timedelta(hours=1)
M = timedelta(minutes=1)


def short(at: datetime, percent: float, resets_at: datetime | None) -> Sample:
    return Sample("claude", "session", "5h", at, percent, resets_at)


def scoped(at: datetime, label: str, percent: float, resets_at: datetime) -> Sample:
    return Sample("antigravity", "scoped", label, at, percent, resets_at)


def test_split_group_label() -> None:
    assert split_group_label("Gem") == ("Gem", "long")
    assert split_group_label("C/G") == ("C/G", "long")
    assert split_group_label("Gem 5h") == ("Gem", "session")
    assert split_group_label("C/G 7d") == ("C/G", "long")
    assert split_group_label("Argon 7d") == ("Argon", "long")
    assert split_group_label("Some Group") == ("Some Group", "long")


def test_groups_and_default_group() -> None:
    reset = NOW + timedelta(days=3)
    samples = [
        scoped(NOW - H, "Gem 5h", 90, NOW),
        scoped(NOW - H, "Gem 7d", 40, reset),
        scoped(NOW - H, "C/G 7d", 60, reset),
        scoped(NOW, "Gem 7d", 70, reset),  # 最新一筆才算
        scoped(NOW, "C/G 7d", 60, reset),
    ]
    assert groups(samples) == ("Gem", "C/G")
    assert default_group(samples) == "Gem"
    assert default_group([]) is None


def test_groups_skip_groups_not_reported_in_the_last_period() -> None:
    """Antigravity Plus 在 2026-11-30 後不再回報 C/G：只剩舊紀錄的分組不出現，也不會被預設選到。

    「最近一個週期」從最新一筆紀錄往回算，不是從現在：Antigravity 關了很多天也照樣有分組。
    """
    old = NOW - timedelta(days=10)
    samples = [
        scoped(old, "Gem", 20, old + timedelta(days=3)),
        scoped(old, "C/G", 60, old + timedelta(days=3)),
        scoped(NOW, "Gem", 0, NOW + timedelta(days=7)),
    ]
    assert groups(samples) == ("Gem",)
    assert default_group(samples) == "Gem"
    much_later = NOW + timedelta(days=30)
    vm = build_service_usage(("antigravity", "A"), None, samples, much_later, TPE, group="C/G")
    assert vm.group == "Gem" and vm.groups == ()
    # 一個週期內回報過就還在（例如額度用完時那組暫時沒有回報）
    recent = [*samples, scoped(NOW - timedelta(days=6), "C/G", 100, NOW + H)]
    assert groups(recent) == ("Gem", "C/G")
    # 有 5h 的方案：同一組的 5h 和 7d 合在一起看，7d 一週內回報過就算
    pro = [
        scoped(NOW - timedelta(days=2), "C/G 5h", 10, NOW),
        scoped(NOW - timedelta(days=2), "C/G 7d", 30, NOW + timedelta(days=3)),
        scoped(NOW, "Gem 5h", 5, NOW + H),
        scoped(NOW, "Gem 7d", 10, NOW + timedelta(days=3)),
    ]
    assert groups(pro) == ("C/G", "Gem")
    assert default_group(pro) == "C/G"


def test_series_for_plain_and_grouped_providers() -> None:
    a = short(NOW, 10, NOW + H)
    b = long(NOW, 20, NOW + timedelta(days=2))
    assert series([a, b, scoped(NOW, "Fable", 5, NOW)], "claude") == ((a,), (b,))
    g5, g7, c7 = (
        scoped(NOW, "Gem 5h", 1, NOW + H),
        scoped(NOW, "Gem 7d", 2, NOW + timedelta(days=2)),
        scoped(NOW, "C/G 7d", 3, NOW + timedelta(days=2)),
    )
    grouped = [Sample("antigravity", "long", "7d", NOW, 3, NOW), g5, g7, c7]
    assert series(grouped, "antigravity", "Gem") == ((g5,), (g7,))
    assert series(grouped, "antigravity", "C/G") == ((), (c7,))


def test_grouped_series_ignore_which_group_is_highest() -> None:
    """Antigravity 的 long 會在兩組之間跳（各有自己的重置時間），分組序列不受影響。"""
    gem_reset, cg_reset = NOW + timedelta(days=2), NOW + timedelta(days=5)
    samples: list[Sample] = []
    for i, (gem, cg) in enumerate([(10, 30), (40, 30), (40, 50), (60, 50)]):
        at = NOW - timedelta(hours=4 - i)
        samples += [scoped(at, "Gem", gem, gem_reset), scoped(at, "C/G", cg, cg_reset)]
    for group, total in (("Gem", 60.0), ("C/G", 50.0)):
        _, lo = series(samples, "antigravity", group)
        deltas, resets = long_deltas(lo)
        assert resets == ()
        assert len(cycles(lo)) == 1
        assert cycles(lo)[0].points[-1][1] == total
        assert sum(p for _, p in deltas) == total - lo[0].percent


def test_early_reset_keeps_counting_actual_usage() -> None:
    end = NOW + timedelta(days=3)
    lo = [long(NOW - 3 * H, 55, end), long(NOW - 2 * H, 9, end), long(NOW - H, 94, end)]
    deltas, resets = long_deltas(lo)
    assert resets == (EarlyReset(NOW - 2 * H, 55, 9),)
    assert deltas == ((NOW - H, 85),)
    (cycle,) = cycles(lo)
    assert cycle.start == end - timedelta(days=7)
    assert cycle.points[-1][1] == 55 + (94 - 9)


def test_new_period_is_not_an_early_reset() -> None:
    first, second = NOW, NOW + timedelta(days=7)
    lo = [long(NOW - H, 80, first), long(NOW + H, 3, second + 20 * M), long(NOW + 2 * H, 5, second)]
    deltas, resets = long_deltas(lo)
    assert resets == ()
    assert deltas == ((NOW + H, 3), (NOW + 2 * H, 2))
    assert [c.end for c in cycles(lo)] == [first, second]


def test_long_samples_without_reset_time_are_skipped() -> None:
    end = NOW + timedelta(days=1)
    lo = [long(NOW - 2 * H, 10, end), Sample("claude", "long", "7d", NOW - H, 0, None)]
    lo.append(long(NOW, 12, end))
    assert long_deltas(lo) == (((NOW, 2),), ())
    assert cycles([Sample("claude", "long", "7d", NOW, 5, None)]) == ()


def test_sliding_reset_at_zero_percent_is_not_a_period() -> None:
    """Codex 還沒開始用時 resets_at＝現在＋30 天，每次輪詢往後移：不算一期，也不算視窗。"""
    lo = [
        Sample("codex", "long", "30d", NOW + i * H, 0, NOW + i * H + timedelta(days=30))
        for i in range(5)
    ]
    assert cycles(lo) == ()
    started = NOW + 5 * H + timedelta(days=30)
    lo += [Sample("codex", "long", "30d", NOW + 5 * H, 2, started)]
    lo += [Sample("codex", "long", "30d", NOW + 6 * H, 0, NOW + 6 * H + timedelta(days=30))]
    assert long_deltas(lo) == (((NOW + 5 * H, 2),), ())
    assert [c.end for c in cycles(lo)] == [started]
    sliding = [short(NOW + i * 5 * M, 0, NOW + i * 5 * M + 5 * H) for i in range(6)]
    assert window_blocks(sliding, ()) == ()


def test_early_reset_to_zero_is_kept() -> None:
    end = NOW + timedelta(days=3)
    lo = [long(NOW - H, 55, end), long(NOW, 0, end)]
    assert long_deltas(lo) == ((), (EarlyReset(NOW, 55, 0),))


def test_unknown_period_length_comes_from_key_gaps() -> None:
    first = NOW + timedelta(days=1)
    lo = [
        Sample("x", "long", "Gem", NOW, 5, first),
        Sample("x", "long", "Gem", NOW + 2 * H, 5, first + timedelta(days=30)),
    ]
    assert [c.start for c in cycles(lo)] == [first - timedelta(days=30), first]
    assert cycles(lo[:1])[0].start == first - timedelta(days=7)  # 只有一期：當 7 天


def test_short_windows_follow_the_previous_reset_time() -> None:
    """resets_at 差一分鐘是同一個視窗，跨過 xx:15 也一樣；差一小時或中間沒有視窗就分開。"""
    r = datetime(2026, 11, 4, 14, 14, 30, tzinfo=UTC)
    samples = [
        short(NOW - 4 * H, 10, r),
        short(NOW - 3 * H, 20, r + M),  # 14:15:30：四捨五入到 10 分鐘會被拆開
        short(NOW - 2 * H, 30, r + H),
        short(NOW - 90 * M, 0, None),
        short(NOW - H, 5, r + H),
    ]
    blocks = window_blocks(samples, ())
    assert [len(b.steps) for b in blocks] == [2, 1, 1]
    assert blocks[0].start == r + M - timedelta(hours=5)
    assert blocks[0].end == NOW - 3 * H + 5 * M
    assert window_blocks([short(NOW, 0, None)], ()) == ()


def test_window_block_blocked_minutes_and_long_used() -> None:
    reset = NOW + 3 * H
    samples = [
        short(NOW - 2 * H, 90, reset),
        short(NOW - 110 * M, 100, reset),
        short(NOW - 100 * M, 100, reset),  # +10 分
        short(NOW - 95 * M, 100, reset),  # +5 分
        short(NOW + 25 * M, 100, reset),  # 中間 2 小時沒資料：不算
        short(NOW + 30 * M, 99, reset),  # 已經降下來：不算
    ]
    deltas = ((NOW - 2 * H - 4 * M, 1.0), (NOW, 2.0), (NOW + 31 * M, 4.0), (NOW + H, 8.0))
    (block,) = window_blocks(samples, deltas)
    assert block.blocked_minutes == 15
    assert block.peak == 100
    assert block.long_used == 7
    assert block.end == NOW + 35 * M


def load_fixture() -> list[Sample]:
    """維護者 2026-11-06～11-17 的 Claude 紀錄（只有時間與百分比）。"""

    def at(value: str) -> datetime | None:
        return datetime.fromtimestamp(int(value), UTC) if value else None

    with FIXTURE.open(encoding="utf-8") as f:
        return [
            Sample("claude", r["window"], "5h" if r["window"] == "session" else "7d",
                   at(r["fetched_at"]) or NOW, float(r["percent"]), at(r["resets_at"]))
            for r in csv.DictReader(f)
        ]  # fmt: skip


def test_real_history_matches_hand_count() -> None:
    sh, lo = series(load_fixture(), "claude")
    deltas, resets = long_deltas(lo)
    assert resets == (EarlyReset(datetime(2026, 11, 14, 16, 7, 18, tzinfo=UTC), 55, 9),)
    current = cycles(lo)[-1]
    assert current.end == datetime(2026, 11, 20, 12, tzinfo=UTC)
    assert current.points[-1][1] == 140  # 55 + (94 − 9)
    end = datetime(2026, 11, 17, 14, 16, tzinfo=UTC)
    blocked = [
        b
        for b in window_blocks(sh, deltas)
        if b.blocked_minutes and b.end > end - timedelta(days=7)
    ]
    assert len(blocked) == 7
    assert sum(b.blocked_minutes for b in blocked) == 723
    assert all(11 <= b.long_used <= 15 for b in blocked)


# ── 階段 2：數字卡、本期配速 ─────────────────────────────────────────

FIXTURE_NOW = datetime(2026, 11, 17, 14, 16, tzinfo=UTC)  # 台北 22:16


def test_kpis_on_real_history_zh_and_en() -> None:
    sh, lo = series(load_fixture(), "claude")
    assert kpi_vm(sh, lo, FIXTURE_NOW, True, TPE) == (
        KpiVM("本期被擋", "6 次", "約 11時17分"),
        KpiVM("上週同期", "10%", "本期 140%"),
        KpiVM("1 個 5h ≈", "12%", "7 天額度"),
    )
    assert kpi_vm(sh, lo, FIXTURE_NOW, True, TPE, Lang.EN) == (
        KpiVM("Blocked this period", "6 times", "About 11h 17m"),
        KpiVM("Same time last week", "10%", "This period 140%"),
        KpiVM("One full 5h ≈", "12%", "of the 7-day limit"),
    )


def test_kpis_without_enough_history() -> None:
    end = NOW + timedelta(days=3)
    sh = [short(NOW - H, 100, NOW + H), short(NOW - 50 * M, 100, NOW + H)]
    lo = [long(NOW - H, 40, end), long(NOW, 41, end)]
    assert kpi_vm(sh, lo, NOW, True, TPE) == (
        KpiVM("本期被擋", "1 次", "約 10分"),
        KpiVM("上週同期", "—", "還沒有上一期紀錄"),
        KpiVM("1 個 5h ≈", "—", "用滿 2 個 5h 後才算得出來"),
    )
    assert kpi_vm([], [], NOW, True, TPE)[0] == KpiVM("本期被擋", "0 次", "—")


def test_kpis_for_long_only_services() -> None:
    """Codex Free 只有 30 天：本期已用、上期同期、最近 8 天。"""
    first_end = NOW - timedelta(days=15)
    end = NOW + timedelta(days=15)  # 本期過了一半
    lo = [
        Sample("codex", "long", "30d", NOW - timedelta(days=35), 10, first_end),
        Sample("codex", "long", "30d", NOW - timedelta(days=31), 30, first_end),
        Sample("codex", "long", "30d", NOW - timedelta(days=15), 4, end),
        Sample("codex", "long", "30d", NOW - timedelta(days=1), 20, end),
        Sample("codex", "long", "30d", NOW, 25, end),
    ]
    assert kpi_vm([], lo, NOW, False, TPE) == (
        KpiVM("本期已用", "25%", "時間過了 50%"),
        KpiVM("上期同期", "30%", "本期 25%"),
        KpiVM("最近 8 天", "21%", "30 天額度"),
    )
    assert kpi_vm([], [], NOW, False, TPE, Lang.EN) == (
        KpiVM("Used this period", "—", "—"),
        KpiVM("Same time last week", "—", "No earlier period yet"),
        KpiVM("Last 8 days", "0%", "of the 7-day limit"),
    )


def pace_series(*points: tuple[float, float]) -> list[Sample]:
    """(幾小時前, %)，同一期（3 天後重置）。"""
    end = NOW + timedelta(days=3)
    return [long(NOW - timedelta(hours=h), p, end) for h, p in points]


def test_pace_projects_run_out_time() -> None:
    vm = pace_vm(pace_series((24, 40), (12, 52), (0, 64)), NOW, TPE)
    assert vm is not None
    assert vm.start == NOW - timedelta(days=4)
    assert vm.time_progress == 4 / 7
    assert vm.now_percent == 64
    assert vm.projected_full == NOW + timedelta(hours=36)  # 24 小時用了 24% → 還要 36 小時
    assert vm.note == "≈ 11/06 08:00 用完"
    assert [label for _, label in vm.ticks][:2] == ["11/01", "11/02"]


def test_pace_lasts_until_reset_or_used_up() -> None:
    enough = pace_vm(pace_series((23, 10), (0, 12)), NOW, TPE, Lang.EN)
    assert enough is not None and enough.projected_full is None
    assert enough.note == "At this rate it lasts until the reset"
    used = pace_vm(pace_series((2, 99), (0, 100)), NOW, TPE)
    assert used is not None and used.note == "已用完"


def test_pace_needs_an_hour_of_recent_history() -> None:
    old = pace_vm(pace_series((48, 10), (30, 20), (0.5, 40), (0, 45)), NOW, TPE)
    assert old is not None and old.note is None and old.projected_full is None
    flat = pace_vm(pace_series((5, 30), (0, 30)), NOW, TPE)
    assert flat is not None and flat.note is None
    assert pace_vm([], NOW, TPE) is None


def test_pace_breaks_at_early_reset() -> None:
    vm = pace_vm(pace_series((5, 55), (4, 60), (3, 9), (0, 20)), NOW, TPE)
    assert vm is not None
    assert [len(seg) for seg in vm.segments] == [2, 2]
    assert vm.early_resets == (EarlyReset(NOW - 3 * H, 60, 9),)
    assert vm.now_percent == 20


def test_pace_ticks_every_five_days_for_30_day_periods() -> None:
    end = NOW + timedelta(days=10)
    vm = pace_vm([Sample("codex", "long", "30d", NOW, 5, end)], NOW, TPE)
    assert vm is not None
    labels = [label for _, label in vm.ticks]
    assert labels == ["10/16", "10/21", "10/26", "10/31", "11/05", "11/10"]


# ── 階段 3：熱力圖、5h 視窗日曆 ──────────────────────────────────────


def test_heat_puts_increases_in_local_hours() -> None:
    """NOW＝台北 11/04 20:00；增量算在本地的日期與小時。"""
    end = NOW + timedelta(days=3)
    lo = [
        long(NOW - timedelta(days=2, hours=1), 10, end),  # 11/02 19:00：換期，+10
        long(NOW - timedelta(days=2), 17, end),  # 11/02 20:00 +7
        long(NOW - 12 * H, 20, end),  # 11/04 08:00 +3
        long(NOW - timedelta(days=9), 1, NOW - timedelta(days=8)),  # 8 天以前：不在圖上
    ]
    lo.sort(key=lambda s: s.fetched_at)
    vm = heat_vm([], lo, NOW, TPE)
    assert vm.days == ("10/28", "10/29", "10/30", "10/31", "11/01", "11/02", "11/03", "11/04")
    assert vm.cells[5][19] == 10
    assert vm.cells[5][20] == 7
    assert vm.cells[7][8] == 3
    assert vm.day_totals == (0, 0, 0, 0, 0, 17, 0, 3)
    assert vm.daily_budget == 100 / 7
    assert vm.scale_max == 10
    assert not vm.empty
    quiet = heat_vm([], [], NOW, TPE)
    assert quiet.scale_max == 5 and quiet.empty


def test_heat_blocked_minutes_split_across_hours_and_days() -> None:
    """台北 11/03 23:40 到 11/04 00:20 停在上限：拆到兩天的兩個小時。"""
    start = datetime(2026, 11, 3, 15, 40, tzinfo=UTC)
    reset = start + 2 * H
    sh = [short(start + i * 10 * M, 100, reset) for i in range(5)]
    vm = heat_vm(sh, [], NOW, TPE)
    assert vm.blocked[6][23] == 20
    assert vm.blocked[7][0] == 20
    assert sum(map(sum, vm.blocked)) == 40
    assert not vm.empty


def test_heat_budget_follows_the_period_length() -> None:
    lo = [Sample("codex", "long", "30d", NOW, 5, NOW + timedelta(days=10))]
    assert heat_vm([], lo, NOW, TPE).daily_budget == 100 / 30


def test_calendar_splits_windows_at_midnight() -> None:
    """台北 11/03 22:00–11/04 03:00 的視窗：拆成兩段，總長度還是 5 小時。"""
    reset = datetime(2026, 11, 3, 19, tzinfo=UTC)  # 台北 11/04 03:00
    sh = [
        short(reset - timedelta(hours=4, minutes=50), 30, reset),  # 22:10
        short(reset - 3 * H, 100, reset),  # 00:00
        short(reset - 2 * H - 50 * M, 100, reset),  # 00:10
        short(reset - 2 * H, 60, reset),  # 01:00（提前結束前的最後一筆在 02:55）
        short(reset - 5 * M, 70, reset),
    ]
    vm = window_calendar_vm(sh, [], NOW, TPE)
    first, second = vm.bars
    assert (first.row, first.start, first.end) == (6, 22, 24)
    assert (second.row, second.start, second.end) == (7, 0, 3)
    assert first.steps == ((22 + 10 / 60, 30),)
    assert second.steps[0] == (0, 100)  # 剛好在午夜的那筆，前面不再墊一個舊值
    assert window_calendar_vm(sh[:1] + sh[2:], [], NOW, TPE).bars[1].steps[0] == (0, 30)
    assert first.blocked and second.blocked
    assert first.tip == "11/03 22:00–03:00 · 最高 100% · 用掉7 天額度 0% · 被擋 10 分"


def test_calendar_on_real_history() -> None:
    sh, lo = series(load_fixture(), "claude")
    vm = window_calendar_vm(sh, lo, FIXTURE_NOW, TPE, Lang.EN)
    tips = {b.tip for b in vm.bars}
    assert "11/14 18:20–23:20 · peak 100% · used 12% of the 7-day limit · blocked 226 min" in tips
    assert all(0 <= b.start < b.end <= 24 for b in vm.bars)


# ── 階段 4：週期疊圖、多欄版面、整張卡片 ────────────────────────────────


def test_overlay_keeps_counting_after_early_reset_and_limits_periods() -> None:
    _, lo = series(load_fixture(), "claude")
    vm = overlay_vm(lo, FIXTURE_NOW, TPE)
    assert vm is not None
    assert vm.length_hours == 168
    assert [line.label for line in vm.lines] == ["11/06–11/13", "本期"]
    assert vm.lines[-1].current and not vm.lines[0].current
    assert vm.lines[-1].points[-1][1] == 140
    assert vm.y_max == 150
    first = datetime(2026, 8, 1, 12, tzinfo=UTC)
    many = [long(first + timedelta(days=7 * i, hours=1), 99, first + timedelta(days=7 * (i + 1)))
            for i in range(6)]  # fmt: skip
    many.append(long(many[-1].fetched_at + H, 160, many[-1].resets_at or NOW))
    past = overlay_vm(many, NOW, TPE, Lang.EN)
    assert past is not None
    assert len(past.lines) == 4 and not any(line.current for line in past.lines)
    assert past.y_max == 200  # 99 → 160：往上取到 50 的倍數
    assert overlay_vm([], NOW, TPE) is None


def test_overlay_partial_first_period_and_30_day_limit() -> None:
    """紀錄不滿一期：從第一筆開始畫，起點是那一筆的 API 用量；30 天週期最多 3 期。"""
    end = NOW + timedelta(days=2)
    vm = overlay_vm([long(NOW - 2 * H, 40, end), long(NOW, 45, end)], NOW, TPE)
    assert vm is not None
    assert vm.lines == (OverlayLine("本期", ((118.0, 40.0), (120.0, 45.0)), True),)
    lo = [
        Sample(
            "codex",
            "long",
            "30d",
            NOW - timedelta(days=30 * i + 1),
            5,
            NOW - timedelta(days=30 * i - 1),
        )
        for i in range(5, -1, -1)
    ]
    vm30 = overlay_vm(lo, NOW, TPE)
    assert vm30 is not None and len(vm30.lines) == 3 and vm30.length_hours == 720


# ── 線圖滑鼠停留 ──────────────────────────────────────────────────


def test_pace_at_reads_the_last_sample_before_the_cursor() -> None:
    vm = pace_vm(pace_series((5, 55), (4, 60), (3, 9), (0, 20)), NOW, TPE)
    assert vm is not None
    span = vm.end - vm.start
    at = NOW - 3.5 * H  # 60% 那筆之後、提前重置之前
    tip = pace_at(vm, (at - vm.start) / span)
    assert tip is not None and tip.percent == 60 and tip.reset is None
    assert pace_tip_text(tip, TPE) == "11/04 16:30\n用量 60%\n平均配速 55%"
    after = pace_at(vm, (NOW - H - vm.start) / span)
    assert after is not None and after.percent == 9
    assert pace_tip_text(after, TPE, Lang.EN).splitlines()[1:] == [
        "Used 9%",
        "Even pace 57%",  # 95 / 168 小時
        "Early reset 60%→9%",
    ]
    before = pace_at(vm, 0.0)  # 這期第一筆之前：沒有資料
    assert before is not None and before.percent is None and before.even == 0
    assert "用量" not in pace_tip_text(before, TPE)
    future = pace_at(vm, 0.9)  # 「現在」之後只有平均配速
    assert future is not None and future.percent is None
    assert pace_tip_text(future, TPE).splitlines()[1:] == ["平均配速 90%"]
    assert pace_at(vm, -0.1) is None and pace_at(vm, 1.1) is None


def test_overlay_at_on_real_history() -> None:
    _, lo = series(load_fixture(), "claude")
    vm = overlay_vm(lo, FIXTURE_NOW, TPE)
    assert vm is not None
    tip = overlay_at(vm, 0.5)  # 第 4 天 12 時
    assert tip is not None and tip.hours == 84 and tip.even == 50
    past, current = tip.values
    assert past is not None and current is not None
    text = overlay_tip_text(vm, tip, selected=0).splitlines()
    assert text[0] == "第 4 天 12 時"
    assert text[1].startswith("本期 ") and text[2].startswith("▶ 11/06–11/13 ")
    assert text[-1] == "平均配速 50%"
    late = overlay_at(vm, 0.99)  # 本期還沒走到：沒有資料；上一期照樣有
    assert late is not None and late.values[1] is None and late.values[0] is not None
    assert "本期 —" in overlay_tip_text(vm, late, lang=Lang.ZH_TW)
    assert overlay_at(vm, 1.5) is None


def test_overlay_tip_lists_current_first_then_newest() -> None:
    lines = (
        OverlayLine("10/01–10/08", ((0.0, 5.0),), False),
        OverlayLine("10/08–10/15", ((0.0, 7.0), (30.0, 9.0)), False),
        OverlayLine("本期", ((10.0, 3.0),), True),
    )
    vm = OverlayVM(168, lines, 150)
    tip = overlay_at(vm, 0)  # 本期第一筆在第 10 小時：之前沒有資料
    assert tip is not None and tip.values == (5, 7, None)
    assert overlay_tip_text(vm, tip, lang=Lang.EN).splitlines() == [
        "Day 1, 0h",
        "本期 —",
        "10/08–10/15 7%",
        "10/01–10/08 5%",
        "Even pace 0%",
    ]


def test_nearest_line_within_tolerance_prefers_later_lines() -> None:
    assert nearest_line([100, 50, 30], 52, 8) == 1
    assert nearest_line([100, 50, 30], 70, 8) is None  # 都超過 8 px
    assert nearest_line([50, None, 50], 54, 8) == 2  # 平手：本期／較新的在後
    assert nearest_line([45, 50], 47.5, 8) == 1
    assert nearest_line([None, None], 0, 8) is None
    assert nearest_line([], 0, 8) is None


def test_column_count() -> None:
    assert column_count(500, 3, 12) == 1
    assert column_count(830, 3, 12) == 2
    assert column_count(1200, 3, 12) == 3
    assert column_count(1200, 1, 12) == 1
    assert column_count(100, 0, 12) == 1


def test_history_span_covers_four_periods_within_retention() -> None:
    def state(label: str) -> ProviderState:
        usage = Usage(Window(label="5h"), Window(True, 1, None, label), NOW)
        return ProviderState("x", usage, None, False, None)

    assert history_span(state("7d"), 90) == timedelta(days=28)
    assert history_span(state("30d"), 90) == timedelta(days=90)
    assert history_span(None, 90) == timedelta(days=28)
    assert history_span(state("5h"), 90) == timedelta(days=8)


def test_build_service_usage_for_long_only_service() -> None:
    reset = NOW + timedelta(days=20)
    usage = Usage(Window(label="5h"), Window(True, 6, reset, "30d"), fetched_at=NOW, plan="Free")
    state = ProviderState("codex", usage, None, False, "codex_cli")
    vm = build_service_usage(("codex", "Codex"), state, [long(NOW, 6, reset, "30d")], NOW, TPE)
    assert vm.title == "Codex" and vm.badge == "FREE"
    assert [line.percent for line in vm.lines] == ["0%", "6%"]
    assert vm.error is None
    assert vm.kpis is not None and vm.kpis[0].title == "本期已用"
    assert vm.calendar is None  # 沒有 5h：只有熱力圖
    assert vm.heat is not None
    assert vm.overlay is not None and vm.overlay.length_hours == 720
    assert vm.overlay_title == "跟前幾期比（實際累積用量）"
    assert vm.groups == ()


def test_build_service_usage_without_any_window_shows_status_only() -> None:
    vm = build_service_usage(("claude", "Claude"), None, [], NOW, TPE, Lang.EN)
    assert vm.kpis is None and vm.pace is None and vm.heat is None and vm.overlay is None


def test_build_service_usage_follows_the_chosen_group() -> None:
    gem_reset, cg_reset = NOW + timedelta(days=2), NOW + timedelta(days=5)
    samples = [
        scoped(NOW - H, "Gem", 30, gem_reset),
        scoped(NOW - H, "C/G", 50, cg_reset),
        scoped(NOW, "Gem", 35, gem_reset),
        scoped(NOW, "C/G", 60, cg_reset),
    ]
    default = build_service_usage(("antigravity", "Antigravity"), None, samples, NOW, TPE)
    assert default.groups == ("Gem", "C/G") and default.group == "C/G"
    assert default.pace is not None and default.pace.now_percent == 60
    gem = build_service_usage(("antigravity", "Antigravity"), None, samples, NOW, TPE, group="Gem")
    assert gem.group == "Gem" and gem.pace is not None and gem.pace.end == gem_reset
    stale = build_service_usage(("antigravity", "A"), None, samples, NOW, TPE, group="Argon")
    assert stale.group == "C/G"  # 已經沒有的分組：回到預設
    one = build_service_usage(("antigravity", "A"), None, samples[::2], NOW, TPE)
    assert one.groups == ()  # 只有一組不用切換


def test_effective_order_keeps_saved_then_appends_new() -> None:
    catalog = ("claude", "codex", "antigravity")
    assert effective_order((), catalog) == catalog
    assert effective_order(("codex",), catalog) == ("codex", "claude", "antigravity")
    # 不認得的代碼（例如之後拿掉的服務）略過
    assert effective_order(("gone", "antigravity", "claude"), catalog) == (
        "antigravity",
        "claude",
        "codex",
    )


def test_reorder_before_or_after_neighbor() -> None:
    order = ("a", "b", "c", "d")
    assert reorder(order, "d", "b", after=False) == ("a", "d", "b", "c")
    assert reorder(order, "a", "c", after=True) == ("b", "c", "a", "d")
    assert reorder(order, "b", "b", after=True) == order
    assert reorder(order, "x", "b", after=True) == order


def test_move_card_follows_shown_cards() -> None:
    order = ("a", "b", "c", "d")
    shown = ("a", "c", "d")  # b 沒開
    assert move_card(order, shown, "d", "prev") == ("a", "b", "d", "c")
    assert move_card(order, shown, "a", "next") == ("b", "c", "a", "d")
    assert move_card(order, shown, "d", "first") == ("d", "a", "b", "c")
    assert move_card(order, shown, "a", "last") == ("b", "c", "d", "a")
    # 已經在兩端、或卡片沒顯示：不動
    assert move_card(order, shown, "a", "prev") == order
    assert move_card(order, shown, "d", "next") == order
    assert move_card(order, shown, "b", "first") == order
