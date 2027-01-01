"""資料模型（CLAUDE.md §3.6）。全部 frozen：產生後不會被別的模組改掉。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from usage_monitor.core.errors import PollError


@dataclass(frozen=True)
class Window:
    """一個用量週期（例如 5 小時或 7 天）。"""

    available: bool = False
    """服務有回報這個視窗（0% 也算），與「沒資料」區分。"""
    percent: float = 0.0
    """0–100。"""
    resets_at: datetime | None = None
    """UTC aware。"""
    label: str | None = None
    """列標籤，如 "5h"、"7d"、"30d"；模型專屬限制是模型名稱（如 "Fable"）；None 時由 UI 用預設。"""
    share: float | None = None
    """模型專屬限制最多可用到每週總上限的幾 %（0–100）；其他週期為 None。"""


@dataclass(frozen=True)
class WeeklyPart:
    """每週額度用在哪裡的其中一項（Claude Code、聊天、Duet…）。"""

    key: str
    """API 的代碼，例如 "claude_code"、"chat"。"""
    name: str
    """API 的英文顯示名稱。"""
    percent: float
    """占每週上限的幾 %（0–100），全部加起來約等於長週期的百分比。"""


@dataclass(frozen=True)
class Usage:
    session: Window
    """短週期（5h）。"""
    long: Window
    """長週期（7d／30d）。"""
    fetched_at: datetime
    """UTC aware。"""
    scoped: tuple[Window, ...] = ()
    """模型專屬的每週限制（例如 Fable），依 API 順序；沒有時為空。"""
    plan: str | None = None
    """訂閱方案的顯示名稱，如 "Pro"、"Max 5x"、"Plus"；不知道時為 None。"""
    weekly_parts: tuple[WeeklyPart, ...] = ()
    """長週期的用量分別用在哪裡，依 API 順序；沒回報時為空。"""


@dataclass(frozen=True)
class ProviderState:
    """services 層維護，UI 只讀這個。"""

    provider_id: str
    usage: Usage | None
    """最後一次成功的資料。"""
    error: PollError | None
    """最後一次的錯誤；成功時為 None。"""
    stale: bool
    """usage 是舊的（最後一次輪詢失敗）。"""
    source_label: str | None
    """來源代碼 "desktop"／"cli"／"codex_cli"／"antigravity"／"grok_build"。

    畫面依語言翻譯；不含 token。
    """
