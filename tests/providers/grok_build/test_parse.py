from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from usage_monitor.core.errors import ErrReason, PollError
from usage_monitor.providers.grok_build.parse import parse_sand, parse_usage, period_label

NOW = datetime(2026, 12, 18, 3, tzinfo=UTC)
FIXTURES = Path(__file__).parents[2] / "fixtures" / "grok_build"


def load(name: str) -> object:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_real_response_matches_the_grok_build_panel() -> None:
    """2026-12-18 實測：Grok Build 面板顯示 50%、2027-01-04 重置。"""
    usage = parse_usage(load("current_period.json"), NOW)
    end = datetime(2027, 1, 4, 18, 10, 20, 740000, tzinfo=UTC)
    assert (usage.long.available, usage.long.percent, usage.long.resets_at) == (True, 50, end)
    assert usage.long.label == "30d"  # 31 天的週期
    assert (usage.session.available, usage.session.label) == (False, "5h")
    assert [(w.label, w.percent, w.resets_at) for w in usage.scoped] == [
        ("Auto", 100, end),
        ("API", 0, end),
    ]
    assert usage.plan is None


@pytest.mark.parametrize(
    ("days", "label"), [(28, "30d"), (30, "30d"), (31, "30d"), (7, "7d"), (0.5, "12h")]
)
def test_period_label(days: float, label: str) -> None:
    start = datetime(2027, 2, 1, tzinfo=UTC)
    assert period_label(start, start + timedelta(days=days)) == label


def test_period_label_needs_both_bounds() -> None:
    assert period_label(None, NOW) is None
    assert period_label(NOW, NOW) is None


def test_numeric_millis_and_missing_percent_counts_as_zero() -> None:
    body = {
        "billingCycleStart": 1796407820740,
        "billingCycleEnd": 1797012620740,  # 7 天
        "planUsage": {"autoPercentUsed": 12.5},
    }
    usage = parse_usage(body, NOW)
    assert (usage.long.percent, usage.long.label) == (0, "7d")
    assert [w.percent for w in usage.scoped] == [12.5, 0]


def test_missing_cycle_defaults_to_monthly_label() -> None:
    usage = parse_usage({"planUsage": {"totalPercentUsed": "7.5"}}, NOW)
    assert (usage.long.percent, usage.long.resets_at, usage.long.label) == (7.5, None, "30d")


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"enabled": False, "planUsage": {"totalPercentUsed": 5}},
        {"planUsage": {"totalPercentUsed": None}},
        {"planUsage": {"totalPercentUsed": "abc"}},
        [],
    ],
)
def test_no_percent_is_a_format_error(body: object) -> None:
    with pytest.raises(PollError) as e:
        parse_usage(body, NOW)
    assert e.value.reason is ErrReason.BAD_RESPONSE


def test_unknown_fields_are_logged_by_name(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level("DEBUG", logger="usage_monitor.providers.grok_build.parse")
    parse_usage({"planUsage": {"totalPercentUsed": 1, "newPool": 3}, "extra": 1}, NOW)
    assert "extra, planUsage.newPool" in caplog.text


def test_sand_on_a_legacy_plan_has_only_the_plan() -> None:
    status = parse_sand(load("sand_free.json"))
    assert (status.plan, status.window) == ("Free", None)


def test_sand_on_a_unified_plan_has_a_window() -> None:
    status = parse_sand(
        {
            "cursorPlanName": " Pro ",
            "usagePercent": 42.5,
            "currentPeriodStart": "2027-01-01T00:00:00Z",
            "nextResetTimestampUtc": "1799366400",  # 2027-01-08 00:00 UTC（秒）
        }
    )
    assert status.plan == "Pro"
    assert status.window is not None
    assert (status.window.percent, status.window.label) == (42.5, "7d")
    assert status.window.resets_at == datetime(2027, 1, 8, tzinfo=UTC)


def test_sand_zero_percent_is_omitted_by_connect() -> None:
    status = parse_sand({"nextResetTimestampUtc": "2027-01-08T00:00:00Z"})
    assert status.window is not None
    assert (status.plan, status.window.percent, status.window.label) == (None, 0, None)


def test_sand_with_a_zero_limit_or_no_reset_is_legacy() -> None:
    assert parse_sand({"includedLimitZero": True, "nextResetTimestampUtc": "1"}).window is None
    assert parse_sand({"usagePercent": 5, "nextResetTimestampUtc": "soon"}).window is None
    assert parse_sand(None) == parse_sand({})
