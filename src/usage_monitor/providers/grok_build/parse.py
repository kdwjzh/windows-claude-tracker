"""Grok Build 回應 → Usage（純函式，CLAUDE.md §3.11）。

GetCurrentPeriodUsage：`planUsage.totalPercentUsed` 是 Grok Build 面板上的數字（長週期），
Auto／API 兩個用量放 scoped。GetSandUsageStatus：方案名稱，以及整合方案的額度。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta

from usage_monitor.core.errors import ErrKind, ErrReason, PollError
from usage_monitor.core.json_access import (
    as_dict,
    as_float,
    as_str,
    parse_iso,
    parse_unix,
    parse_unix_ms,
    unknown_keys,
)
from usage_monitor.core.models import Usage, Window
from usage_monitor.core.windows import label_for_seconds

log = logging.getLogger(__name__)

MONTHLY = timedelta(days=28)
"""帳單週期是每月一次（28–31 天）：28 天以上一律標 30d，標籤才不會每個月變（維護者決定）。"""
MONTHLY_LABEL = "30d"
SHORT_LABEL = "5h"
SCOPED = (("autoPercentUsed", "Auto"), ("apiPercentUsed", "API"))

# 已知的欄位（2026-12 的實際回應）：不認得、值又不是 null 的欄位記一行 debug log（只記名稱）
KNOWN_KEYS = frozenset({
    "billingCycleStart", "billingCycleEnd", "planUsage", "spendLimitUsage", "displayThreshold",
    "enabled", "displayMessage", "freeBestOfNPromotion", "autoModelSelectedDisplayMessage",
    "namedModelSelectedDisplayMessage", "autoBucketModels",
})  # fmt: skip
KNOWN_PLAN_KEYS = frozenset({
    "totalSpend", "includedSpend", "bonusSpend", "remainingBonus", "bonusTooltip", "limit",
    "remaining", "autoPercentUsed", "apiPercentUsed", "totalPercentUsed",
})  # fmt: skip


def period_label(start: datetime | None, end: datetime | None) -> str | None:
    if start is None or end is None or end <= start:
        return None
    if end - start >= MONTHLY:
        return MONTHLY_LABEL
    return label_for_seconds((end - start).total_seconds())


def _moment(value: object) -> datetime | None:
    """ISO 8601 字串，或 Unix 秒／毫秒（數字或數字字串）。"""
    parsed = parse_iso(value)
    if parsed is not None:
        return parsed
    number = as_float(value)
    if number is None:
        return None
    return parse_unix_ms(number) if number > 1e11 else parse_unix(number)


def parse_usage(body: object, fetched_at: datetime) -> Usage:
    data = as_dict(body) or {}
    plan = as_dict(data.get("planUsage"))
    found = unknown_keys(data, KNOWN_KEYS)
    found += [f"planUsage.{k}" for k in unknown_keys(plan, KNOWN_PLAN_KEYS)]
    if found:
        log.debug("Grok Build 用量 API 回應有不認得的欄位：%s", ", ".join(found))

    percents = {k: as_float((plan or {}).get(k)) for k in ("totalPercentUsed", *dict(SCOPED))}
    if data.get("enabled") is False or plan is None or all(v is None for v in percents.values()):
        raise PollError(
            ErrKind.TRANSIENT,
            "Grok Build 用量 API 回應中沒有用量百分比",
            reason=ErrReason.BAD_RESPONSE,
        )
    start = _moment(data.get("billingCycleStart"))
    end = _moment(data.get("billingCycleEnd"))
    label = period_label(start, end) or MONTHLY_LABEL
    # 有其他百分比、缺的那個當 0（Connect 的 JSON 可能省略 0）
    scoped = tuple(Window(True, percents[k] or 0.0, end, name) for k, name in SCOPED)
    return Usage(
        session=Window(label=SHORT_LABEL),
        long=Window(True, percents["totalPercentUsed"] or 0.0, end, label),
        fetched_at=fetched_at,
        scoped=scoped,
    )


@dataclass(frozen=True)
class SandStatus:
    plan: str | None
    window: Window | None
    """整合方案的額度；舊方案（額度是 0）時 None。"""


def parse_sand(body: object) -> SandStatus:
    data = as_dict(body) or {}
    plan = (as_str(data.get("cursorPlanName")) or "").strip() or None
    resets_at = _moment(data.get("nextResetTimestampUtc"))
    if data.get("includedLimitZero") is True or resets_at is None:
        return SandStatus(plan, None)
    percent = as_float(data.get("usagePercent")) or 0.0  # 0% 時欄位被省略
    label = period_label(_moment(data.get("currentPeriodStart")), resets_at)
    return SandStatus(plan, Window(True, percent, resets_at, label))
