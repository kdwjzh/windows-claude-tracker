"""Grok Build 的 DashboardService Connect-RPC 呼叫與狀態碼分類（CLAUDE.md §3.11、§3.5）。

token 只送到 api2.cursor.sh（platform/http.py 強制）；狀態碼分類與 Codex 相同，
只有其他 4xx 算 TRANSIENT；各服務互不 import，所以這裡有自己的一份。
"""

from __future__ import annotations

from usage_monitor.core.errors import ErrKind, ErrReason, PollError
from usage_monitor.core.interfaces import Response, Transport

BASE_URL = "https://api2.cursor.sh/aiserver.v1.DashboardService"
CURRENT_PERIOD = "GetCurrentPeriodUsage"
SAND_STATUS = "GetSandUsageStatus"
TIMEOUT = 30.0


def retry_after(resp: Response) -> float | None:
    value = (resp.header("Retry-After") or "").strip()
    try:
        secs = float(value)
    except ValueError:
        return None
    return secs if secs >= 0 else None


def raise_for_status(resp: Response) -> None:
    status = resp.status
    if 200 <= status < 300:
        return
    if status in (401, 403):
        raise PollError(
            ErrKind.AUTH,
            f"Grok Build 登入被拒絕（HTTP {status}）",
            reason=ErrReason.REJECTED,
            status=status,
        )
    if status == 429 or status >= 500:
        raise PollError(
            ErrKind.TRANSIENT,
            f"Grok Build 伺服器暫時無法回應（HTTP {status}）",
            reason=ErrReason.RATE_LIMITED if status == 429 else ErrReason.SERVER,
            status=status,
            retry_after=retry_after(resp),
        )
    raise PollError(
        ErrKind.TRANSIENT,
        f"Grok Build 非預期的回應（HTTP {status}）",
        reason=ErrReason.BAD_RESPONSE,
        status=status,
    )


def call(transport: Transport, token: str, method: str) -> Response:
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Connect-Protocol-Version": "1",
    }
    resp = transport.post(f"{BASE_URL}/{method}", headers, {}, timeout=TIMEOUT)
    raise_for_status(resp)
    return resp
